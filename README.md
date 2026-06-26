# Stretch Thu: Multi-Service Coordinator

This project decomposes a monolithic answering backend into a five-service
Docker Compose stack. A coordinator receives one question, asks a classifier
which backend services should answer, fans out to those services concurrently,
and returns the aggregated result.

## Architecture

Request flow:

```text
client -> coordinator -> classifier_svc -> selected routes
client <- coordinator <- nlp_svc / kg_svc / rag_svc
```

The coordinator follows this sequence on every `POST /answer` request:

```text
classify -> fan out -> aggregate -> respond
```

If every selected upstream succeeds, the response has `partial: false`. If at
least one selected upstream succeeds and at least one fails, the coordinator
still returns HTTP 200 with `partial: true`, includes only successful results,
and lists successful services in `responded`. If all selected upstreams fail,
the coordinator returns HTTP 503 with structured failure detail.

## Services

| Service | Endpoint | Port | Purpose |
| --- | --- | --- | --- |
| `coordinator` | `POST /answer` | `8000` host/container | Classifies, fans out, aggregates |
| `classifier_svc` | `POST /classify` | `8001` internal | Rules-based route selection |
| `nlp_svc` | `POST /extract` | `8002` internal | Simple entity/keyword extraction |
| `kg_svc` | `POST /kg/query` | `8003` internal | Simple graph-shaped response |
| `rag_svc` | `POST /rag/answer` | `8004` internal | Simple grounded answer response |

All services also expose `GET /healthz`.

## Run

```bash
docker compose up -d --build
```

Check health:

```bash
docker compose ps
curl http://localhost:8000/healthz
```

Run tests:

```bash
pytest
```

## Example Requests

KG-only route:

```bash
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"Find recipes that use ginger"}'
```

RAG-only route:

```bash
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"How do I prep ginger for dinner?"}'
```

NLP-only route:

```bash
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"Extract entities from Alice visited Paris"}'
```

Hybrid route:

```bash
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"Use RAG and KG to answer this recipe question"}'
```

## Partial Failure Demo

Stop the RAG service:

```bash
docker compose stop rag_svc
```

Send a hybrid request that selects both RAG and KG:

```bash
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"Use RAG and KG to answer this question"}'
```

Expected behavior: HTTP 200 with `partial: true`. The `results` object includes
the successful service responses, and `rag_svc` is missing from `responded`.

Example shape:

```json
{
  "results": {
    "kg_svc": {
      "service": "kg_svc",
      "cypher": "MATCH (r:Recipe)-[:USES_INGREDIENT]->(i) RETURN r, i LIMIT 5",
      "rows": [],
      "count": 0
    }
  },
  "partial": true,
  "responded": ["kg_svc"]
}
```

Restart RAG:

```bash
docker compose start rag_svc
```

To see the all-failure path, stop every backend selected by the classifier and
send a matching request. For example:

```bash
docker compose stop kg_svc rag_svc
curl -X POST http://localhost:8000/answer \
  -H "Content-Type: application/json" \
  -d '{"question":"Use RAG and KG to answer this question"}'
docker compose start kg_svc rag_svc
```

Expected behavior: HTTP 503 with a structured `detail` object showing selected
services and per-service failures.

## Cost and Benefit

The microservice split makes each backend easier to reason about, scale, and
replace independently. The coordinator can keep useful partial answers flowing
when one backend is down. The tradeoff is operational complexity: there are more
containers, healthchecks, network calls, timeout decisions, logs, and failure
states to manage.
