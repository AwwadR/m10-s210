"""httpx.AsyncClient helpers for per-call upstream requests."""
import json
import logging
import time

import httpx

logger = logging.getLogger(__name__)


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def _response_json(response: object) -> dict:
    try:
        data = response.json()
    except Exception:
        data = {}
    return data if isinstance(data, dict) else {"data": data}


def _log_result(result: dict) -> None:
    logger.info("upstream_call %s", json.dumps(result, sort_keys=True))


async def call_upstream(service: str, url: str, payload: dict, timeout_s: float = 5.0):
    """Call one upstream service and return an UpstreamResult-shaped dict."""
    start = time.perf_counter()

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_s)) as client:
            response = await client.post(url, json=payload)

        status_code = getattr(response, "status_code", 200)
        if status_code >= 400:
            result = {
                "service": service,
                "status": "error",
                "latency_ms": _elapsed_ms(start),
                "payload": _response_json(response),
                "error": f"upstream_http_{status_code}",
            }
        else:
            result = {
                "service": service,
                "status": "ok",
                "latency_ms": _elapsed_ms(start),
                "payload": _response_json(response),
            }
    except httpx.TimeoutException as exc:
        result = {
            "service": service,
            "status": "timeout",
            "latency_ms": _elapsed_ms(start),
            "error": str(exc) or "upstream request timed out",
        }
    except httpx.RequestError as exc:
        result = {
            "service": service,
            "status": "error",
            "latency_ms": _elapsed_ms(start),
            "error": str(exc) or "upstream request failed",
        }
    except Exception as exc:
        result = {
            "service": service,
            "status": "error",
            "latency_ms": _elapsed_ms(start),
            "error": str(exc) or exc.__class__.__name__,
        }

    _log_result(result)
    return result
