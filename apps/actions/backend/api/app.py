"""Public read-only API, refreshed from a remote or local data file."""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend.api.search import SearchIndex
from backend.catalog import WEIGHTS

DATA_URL = os.getenv("DATA_URL", "https://raw.githubusercontent.com/blue-jam/chokud.ai/main/apps/actions/data/actions.json")
DATA_SOURCE = os.getenv("DATA_SOURCE", "remote")
if DATA_SOURCE not in ("remote", "local"):
    raise ValueError("DATA_SOURCE must be remote or local")
LOCAL_DATA = Path(os.getenv("LOCAL_DATA", "/app/data/actions.json"))
INDEX_PATH = Path(os.getenv("INDEX_PATH", "/state/actions.db"))
POLL_SECONDS = max(60, int(os.getenv("POLL_SECONDS", "300")))
index = SearchIndex(INDEX_PATH)


def build_local():
    index.build(LOCAL_DATA.read_bytes())


async def refresh_once():
    if DATA_SOURCE == "local":
        await asyncio.to_thread(build_local)
    else:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(DATA_URL)
            response.raise_for_status()
            await asyncio.to_thread(index.build, response.content)


async def refresh_loop():
    if DATA_SOURCE == "local":
        await asyncio.sleep(POLL_SECONDS)
    while True:
        try:
            await refresh_once()
        except Exception as exc:
            print(f"Data refresh failed; serving previous index: {exc}", flush=True)
        await asyncio.sleep(POLL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DATA_SOURCE == "local":
        await refresh_once()
    elif index.source_sha is None and LOCAL_DATA.exists():
        try:
            await asyncio.to_thread(build_local)
        except Exception as exc:
            print(f"Initial index build failed: {exc}", flush=True)
    task = asyncio.create_task(refresh_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Takahashi Actions API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[os.getenv("FRONTEND_ORIGIN", "https://chokud.ai")],
                   allow_methods=["GET"], allow_headers=["*"], allow_credentials=False)


@app.get("/health")
def health():
    if index.source_sha is None:
        raise HTTPException(503, "Catalog is not ready")
    return {"ok": True, "source_sha256": index.source_sha}


@app.get("/api/actions")
def actions(q: str = Query("", max_length=200), mode: str = "hybrid", page: int = Query(1, ge=1, le=10000),
            rarity: str = "all"):
    if mode not in ("keyword", "semantic", "hybrid"):
        raise HTTPException(422, "mode must be keyword, semantic, or hybrid")
    if rarity not in ("all", *WEIGHTS):
        raise HTTPException(422, "invalid rarity")
    return index.search(q.strip(), mode, page, rarity=rarity)


@app.get("/api/cards")
def cards():
    rows = index.cards()
    if not rows:
        raise HTTPException(503, "Catalog is not ready")
    return {"weights": WEIGHTS, "cards": rows}


@app.get("/api/cards/{task_id}")
def card(task_id: str):
    rows = index.cards(task_id)
    if not rows:
        raise HTTPException(404, "Card not found")
    return rows[0]
