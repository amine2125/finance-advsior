"""Local development server (FastAPI). Same routes and handlers as the Lambda function URL.
Run: uvicorn ulysse.api.server:app --port 8000   (or `make api`)"""
from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from ulysse.api.routes import handle
from ulysse.config import ROOT
from ulysse.data import refresh


@asynccontextmanager
async def _lifespan(_: FastAPI):
    refresh.start()         # in the background: the app answers at once from the last saved data
    yield


app = FastAPI(title="ULYSSE (local)", lifespan=_lifespan, docs_url=None, redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)   # CloudFront compresses in production (Compress: true)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["GET", "POST"], allow_headers=["content-type", "x-ulysse-jeton", "x-amz-content-sha256"])
DIST = ROOT / "frontend" / "dist"

# Requests run in threads, so a slow one does not stop the server. Those that change something still take turns, because
# they read then rewrite the same record; the assistant may wait for the AI and only appends to the journal: no turn.
_TOUR = threading.Lock()


def _repondre(method: str, path: str, *args) -> tuple[int, object]:
    if method == "GET" or path.endswith("/assistant"):
        return handle(method, path, *args)
    with _TOUR:
        return handle(method, path, *args)


@app.api_route("/api/{path:path}", methods=["GET", "POST"])
async def api(path: str, request: Request):
    body = None
    if request.method == "POST":
        raw = await request.body()
        body = (await request.json()) if raw else {}
    hdrs = dict(request.headers)
    if request.client and request.client.host and "x-real-ip" not in hdrs:
        hdrs["x-real-ip"] = request.client.host
    status, payload = await run_in_threadpool(_repondre, request.method, "/api/" + path, dict(request.query_params), body, hdrs)
    resp_headers = {"retry-after": str(payload["reessayer_apres_s"])} if status == 429 and isinstance(payload, dict) and "reessayer_apres_s" in payload else None
    return JSONResponse(payload, status_code=status, headers=resp_headers)


@app.get("/{path:path}")
async def spa(path: str):
    f = DIST / path
    if path and f.is_file():
        return FileResponse(f)
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return JSONResponse({"message": "Interface non construite : lancez `make web` (développement) ou `make web-build`."}, status_code=404)
