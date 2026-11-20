# Track C: API + UI

Read [README.md](README.md) (rules and contract) first.

## Goal

Serve the pipeline over HTTP and give it a chat front end, each in its own container (`api` and `ui` services, already defined in `docker-compose.yml`). This was originally Phase 14; it moved up for the POC (DevRoadmap).

## Build

- `src/erp_rag/api/main.py`: a FastAPI `app` (the compose `api` service runs `uvicorn erp_rag.api.main:app`).
  - `GET /health`: liveness.
  - `POST /query`: body `{question, history}`, response `Answer`. It calls `erp_rag.agent.pipeline.answer_query`, and only that, so the agent can be swapped in later without touching the API. Reuse the contract's `Turn` and `Answer` types in the request and response schemas.
  - Sensible validation (empty question, oversized history) and errors (a pipeline exception becomes a clean 500 with no stack trace to the client).
  - FastAPI's `/docs` must be usable on its own: a reviewer can try `/query` there.
- `ui/app.py`: a Streamlit chat. It keeps the conversation in session state, sends `{question, history}` to `API_URL` (environment variable, `http://api:8000` in compose) with `httpx`, and shows the answer, its cited record IDs, and a visible marker when the answer is a clarifying question. Keep the HTTP call and history-building in small functions, separate from the Streamlit layout.
- Run it: `docker compose build ui`, then `docker compose up api ui`. The UI is at `http://localhost:8501`, the API docs at `http://localhost:8080/docs`.

## Tests (`tests/api/`)

- FastAPI `TestClient` (httpx is installed):
  - `/health`;
  - `/query` with a mocked `answer_query` (monkeypatch): the request is passed through, the response is well-formed, history is forwarded;
  - validation errors;
  - a pipeline exception gives a clean 500.
- The UI isn't importable in the backend image (Streamlit lives only in the `ui` image), so test the UI's request-building helpers only if they import without Streamlit. Otherwise describe in the PR how you checked the UI by hand.

## Done when

All tests pass in Docker, ruff is clean, and `docker compose up api ui` gives a working chat that returns the placeholder answer end to end. The integration step (track D) then makes the answers real. Describe in the PR how you verified it in the browser.
