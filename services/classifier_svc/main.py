"""Rules-based query classifier."""
from contextlib import asynccontextmanager
import logging
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start service=classifier_svc")
    yield
    logger.info("service_stop service=classifier_svc")


app = FastAPI(title="classifier_svc", lifespan=lifespan)


class ClassifyRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


KEYWORDS = {
    "kg_svc": {
        "recipe",
        "recipes",
        "cuisine",
        "ingredient",
        "ingredients",
        "chef",
        "find",
        "graph",
        "relationship",
        "related",
        "kg",
        "knowledge",
    },
    "rag_svc": {
        "answer",
        "cite",
        "citation",
        "context",
        "cook",
        "docs",
        "document",
        "explain",
        "grounded",
        "how",
        "make",
        "prep",
        "rag",
        "summarize",
        "what",
        "why",
    },
    "nlp_svc": {
        "entities",
        "entity",
        "extract",
        "extraction",
        "keywords",
        "names",
        "nlp",
        "parse",
        "sentiment",
    },
}


def _tokens(question: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", question.lower()))


def _confidence(hit_count: int) -> float:
    return round(min(0.95, 0.5 + (hit_count * 0.15)), 2)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error service=classifier_svc path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "detail": {
                "error": "internal_server_error",
                "service": "classifier_svc",
            }
        },
    )


@app.post("/classify")
async def classify(payload: dict):
    try:
        req = ClassifyRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    tokens = _tokens(req.question)
    routes = []
    for service, keywords in KEYWORDS.items():
        hits = len(tokens & keywords)
        if hits:
            routes.append({"service": service, "confidence": _confidence(hits)})

    if not routes:
        routes.append({"service": "rag_svc", "confidence": 0.35})

    return {"routes": routes}
