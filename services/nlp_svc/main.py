"""Small downstream NLP extraction service."""
from contextlib import asynccontextmanager
import logging
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start service=nlp_svc")
    yield
    logger.info("service_stop service=nlp_svc")


app = FastAPI(title="nlp_svc", lifespan=lifespan)


class ExtractRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error service=nlp_svc path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": "internal_server_error", "service": "nlp_svc"}},
    )


@app.post("/extract")
async def extract(payload: ExtractRequest):
    words = re.findall(r"\b[A-Z][a-zA-Z]+\b", payload.question)
    keyword_candidates = re.findall(r"[a-zA-Z]{4,}", payload.question.lower())
    keywords = sorted(set(keyword_candidates))[:8]
    entities = [{"text": word, "type": "PROPER_NOUN"} for word in words]
    return {"service": "nlp_svc", "entities": entities, "keywords": keywords}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
