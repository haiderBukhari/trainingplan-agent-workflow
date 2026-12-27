import asyncio
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .models import RunRequest
from .pipeline import RunInProgress, run
from .providers import AnthropicProvider, FixtureProvider, ProviderFailure
from .store import RunStore


app = FastAPI(title="Training Plan Agent Workflow", version="1.0.0")
WEB = Path(__file__).resolve().parent.parent / "web"
store = RunStore(os.environ.get("TRAININGPLAN_DB", "runs.sqlite3"))
live_limit = asyncio.Semaphore(1)


@app.middleware("http")
async def local_only(request: Request, call_next):
    # Local prototype: no accounts, no real athlete data, no public model proxy.
    host = request.headers.get("host", "").split(":")[0]
    if host not in {"127.0.0.1", "localhost", "testserver"}:
        return JSONResponse({"detail": "Local demo only. Add authentication and quotas before public hosting."}, status_code=403)
    if request.method == "POST":
        origin = request.headers.get("origin")
        if origin and origin not in {"http://127.0.0.1:8000", "http://localhost:8000", "http://testserver"}:
            return JSONResponse({"detail": "Untrusted origin"}, status_code=403)
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid content length"}, status_code=400)
        if length > 12000:
            return JSONResponse({"detail": "Request too large"}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/capabilities")
def capabilities():
    return {"live_available": bool(os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("ANTHROPIC_MODEL")),
            "fixture_notice": "Scripted role outputs; no live model calls. Engineering demo, not a training prescription."}


@app.post("/api/run")
async def start(request: RunRequest):
    try:
        provider = AnthropicProvider() if request.mode == "live" else FixtureProvider(request.scenario)
        # A local bound protects model calls; durable scheduling is a production follow-up.
        if live_limit.locked():
            raise HTTPException(409, "A run is already active. Please retry shortly.")
        async with live_limit:
            return await run(request, provider, store)
    except RunInProgress as exc:
        raise HTTPException(409, str(exc))
    except ProviderFailure as exc:
        raise HTTPException(503, str(exc))
