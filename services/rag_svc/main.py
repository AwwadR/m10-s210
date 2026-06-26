"""Small downstream RAG answer service."""
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start service=rag_svc")
    yield
    logger.info("service_stop service=rag_svc")


app = FastAPI(title="rag_svc", lifespan=lifespan)


class RAGRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error service=rag_svc path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": "internal_server_error", "service": "rag_svc"}},
    )


@app.post("/rag/answer")
async def rag_answer(payload: RAGRequest):
    return {
        "service": "rag_svc",
        "answer": f"A grounded sample answer for: {payload.question}",
        "citations": [{"chunk_id": "sample-1", "score": 0.9}],
        "confidence": 0.9,
    }


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
