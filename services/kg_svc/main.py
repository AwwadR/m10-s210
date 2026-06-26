"""Small downstream knowledge-graph query service."""
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("service_start service=kg_svc")
    yield
    logger.info("service_stop service=kg_svc")


app = FastAPI(title="kg_svc", lifespan=lifespan)


class KGQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled_error service=kg_svc path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": "internal_server_error", "service": "kg_svc"}},
    )


@app.post("/kg/query")
async def kg_query(payload: KGQueryRequest):
    rows = [
        {
            "question": payload.question,
            "node": "Recipe",
            "relationship": "USES_INGREDIENT",
            "match": "example graph result",
        }
    ]
    return {
        "service": "kg_svc",
        "cypher": "MATCH (r:Recipe)-[:USES_INGREDIENT]->(i) RETURN r, i LIMIT 5",
        "rows": rows,
        "count": len(rows),
    }


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}
