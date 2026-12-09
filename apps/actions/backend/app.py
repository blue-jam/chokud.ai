"""Public read-only API, refreshed from a remote or local data file."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend.search import SearchIndex

DATA_URL = os.getenv("DATA_URL", "https://raw.githubusercontent.com/blue-jam/chokud.ai/main/apps/actions/data/actions.json")
DATA_SOURCE = os.getenv("DATA_SOURCE", "remote")
if DATA_SOURCE not in ("remote", "local"):
    raise ValueError("DATA_SOURCE must be remote or local")
LOCAL_DATA = Path(os.getenv("LOCAL_DATA", "/app/data/actions.json"))
INDEX_PATH = Path(os.getenv("INDEX_PATH", "/state/actions.db"))
POLL_SECONDS = max(60, int(os.getenv("POLL_SECONDS", "300")))
index = SearchIndex(INDEX_PATH)
CATALOG_PATH = Path(__file__).resolve().parent.parent / "data/gacha-catalog.json"
catalog_cards = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["cards"]
rarity_ids = {rarity: {card["task_id"] for card in catalog_cards if card["rarity"] == rarity}
              for rarity in ("normal", "rare", "sr", "ssr")}


async def refresh_once():
    if DATA_SOURCE == "local":
        await asyncio.to_thread(index.build, LOCAL_DATA.read_bytes())
    else:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(DATA_URL)
            response.raise_for_status()
            await asyncio.to_thread(index.build, response.content)


async def refresh_loop():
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
    elif not INDEX_PATH.exists() and LOCAL_DATA.exists():
        try:
            await asyncio.to_thread(index.build, LOCAL_DATA.read_bytes())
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
    return {"ok": True, "source_sha256": index.source_sha}


@app.get("/api/actions")
def actions(q: str = Query("", max_length=200), mode: str = "hybrid", page: int = Query(1, ge=1, le=10000),
            rarity: str = "all"):
    if mode not in ("keyword", "semantic", "hybrid"):
        raise HTTPException(422, "mode must be keyword, semantic, or hybrid")
    if rarity not in ("all", *rarity_ids):
        raise HTTPException(422, "invalid rarity")
    return index.search(q.strip(), mode, page, allowed_ids=rarity_ids.get(rarity))
