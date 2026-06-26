"""Multi-service coordinator for the Stretch Thu honors track."""
import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import time

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .models import AnswerRequest, AnswerResponse
from .upstream import call_upstream

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = float(os.getenv("DEFAULT_UPSTREAM_TIMEOUT_S", "5"))
RAG_TIMEOUT_S = float(os.getenv("RAG_UPSTREAM_TIMEOUT_S", "10"))
CLASSIFIER_URL = os.getenv(
    "CLASSIFIER_URL",
    "http://classifier_svc:8001/classify",
)
SERVICE_URLS = {
    "nlp_svc": os.getenv("NLP_SVC_URL", "http://nlp_svc:8002/extract"),
    "kg_svc": os.getenv("KG_SVC_URL", "http://kg_svc:8003/kg/query"),
    "rag_svc": os.getenv("RAG_SVC_URL", "http://rag_svc:8004/rag/answer"),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start service=coordinator")
    yield
    logger.info("service_stop service=coordinator")


app = FastAPI(title="Stretch Thu Multi-Service Coordinator", lifespan=lifespan)


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def _selected_services(routes: list[dict]) -> list[str]:
    selected = []
    for route in routes:
        service = route.get("service") if isinstance(route, dict) else None
        if service in SERVICE_URLS and service not in selected:
            selected.append(service)
    return selected


def _timeout_for(service: str) -> float:
    return RAG_TIMEOUT_S if service == "rag_svc" else DEFAULT_TIMEOUT_S


def _result_dict(result: object) -> dict:
    if hasattr(result, "model_dump"):
        return result.model_dump()
    return result if isinstance(result, dict) else {}


def _success_payload(result: dict) -> dict:
    payload = result.get("payload")
    if payload is None:
        payload = result.get("result")
    return payload if isinstance(payload, dict) else {"data": payload}


def _log_request(
    question: str,
    selected: list[str],
    responded: list[str],
    partial: bool,
    start: float,
) -> None:
    payload = {
        "question": question,
        "selected_upstreams": selected,
        "responded": responded,
        "partial": partial,
        "latency_ms": _elapsed_ms(start),
    }
    logger.info("answer_request %s", json.dumps(payload, sort_keys=True))


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error service=coordinator path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "error": "internal_server_error",
                "service": "coordinator",
            }
        },
    )


async def _classify(question: str) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(DEFAULT_TIMEOUT_S)) as client:
            response = await client.post(CLASSIFIER_URL, json={"question": question})
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=503,
            detail={"error": "classifier_timeout", "message": str(exc)},
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=503,
            detail={"error": "classifier_unavailable", "message": str(exc)},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"error": "classifier_error", "message": str(exc)},
        ) from exc

    status_code = getattr(response, "status_code", 200)
    if status_code >= 400:
        raise HTTPException(
            status_code=503,
            detail={"error": "classifier_http_error", "status_code": status_code},
        )

    data = response.json()
    routes = data.get("routes", []) if isinstance(data, dict) else []
    return routes if isinstance(routes, list) else []


@app.post("/answer", response_model=AnswerResponse)
async def answer(req: AnswerRequest):
    """Classify, fan out to selected services, aggregate, and respond."""
    start = time.perf_counter()
    selected: list[str] = []
    responded: list[str] = []
    logged = False

    try:
        routes = await _classify(req.question)
        selected = _selected_services(routes)
        if not selected:
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "no_valid_routes",
                    "message": "Classifier did not return any known service routes.",
                    "routes": routes,
                },
            )

        tasks = [
            call_upstream(
                service,
                SERVICE_URLS[service],
                {"question": req.question},
                timeout_s=_timeout_for(service),
            )
            for service in selected
        ]
        upstream_results = await asyncio.gather(*tasks)

        results = {}
        failures = {}
        for raw_result in upstream_results:
            result = _result_dict(raw_result)
            service = result.get("service")
            if not service:
                continue

            if result.get("status") == "ok":
                responded.append(service)
                results[service] = _success_payload(result)
            else:
                failures[service] = {
                    "status": result.get("status", "error"),
                    "error": result.get("error", "upstream failed"),
                    "latency_ms": result.get("latency_ms"),
                }

        partial = len(responded) < len(selected)
        if not responded:
            _log_request(req.question, selected, responded, True, start)
            logged = True
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "all_upstreams_failed",
                    "selected": selected,
                    "responded": responded,
                    "failures": failures,
                },
            )

        _log_request(req.question, selected, responded, partial, start)
        logged = True
        return AnswerResponse(results=results, partial=partial, responded=responded)
    except HTTPException:
        if not logged:
            _log_request(req.question, selected, responded, True, start)
        raise


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
