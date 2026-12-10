import asyncio
import json

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.api import app as app_module
from backend.api.search import SearchIndex
from backend.catalog import DATA, WEIGHTS, read_catalog


@pytest.fixture
def catalog():
    rows = read_catalog(DATA.read_bytes())
    return [next(row for row in rows if row["rarity"] == rarity) for rarity in WEIGHTS]


@pytest.fixture
def index(monkeypatch, tmp_path):
    path = tmp_path / "actions.db"
    index = SearchIndex(path)
    index.embed = lambda *_: np.array([1, 0], dtype=np.float32).tobytes()
    monkeypatch.setattr(app_module, "INDEX_PATH", path)
    monkeypatch.setattr(app_module, "index", index)
    return index


def test_local_source_refreshes_file_without_requesting_remote_data(monkeypatch, tmp_path, index, catalog):
    data_file = tmp_path / "actions.json"

    class NoRemoteClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("remote data was requested")

    monkeypatch.setattr(app_module, "DATA_SOURCE", "local")
    monkeypatch.setattr(app_module, "LOCAL_DATA", data_file)
    monkeypatch.setattr(app_module.httpx, "AsyncClient", NoRemoteClient)
    data_file.write_text(json.dumps(catalog), encoding="utf-8")
    asyncio.run(app_module.refresh_once())
    assert index.search("", "keyword", 1)["total"] == 4

    data_file.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="rarity"):
        asyncio.run(app_module.refresh_once())
    assert index.search("", "keyword", 1)["total"] == 4


def test_remote_refresh_updates_gacha_and_search_from_the_same_rows(monkeypatch, index, catalog):
    updated = dict(catalog[0], short_summary="新しい短文", rarity="rare")
    new_normal = dict(catalog[0], task_id="test_new", image_url="https://images.chokud.ai/card-images-webp-v2/test_new.webp")
    snapshots = iter([catalog, [updated, *catalog[1:], new_normal], [{"task_id": "incomplete"}]])
    real_client = httpx.AsyncClient

    def respond(request):
        assert str(request.url) == app_module.DATA_URL
        return httpx.Response(200, json=next(snapshots))

    monkeypatch.setattr(app_module, "DATA_SOURCE", "remote")
    monkeypatch.setattr(app_module.httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(respond), **kwargs))
    client = TestClient(app_module.app)
    asyncio.run(app_module.refresh_once())
    first_sha = client.get("/health").json()["source_sha256"]

    asyncio.run(app_module.refresh_once())
    assert client.get("/health").json()["source_sha256"] != first_sha
    card_url = f"/api/cards/{updated['task_id']}"
    assert client.get(card_url).json()["short_summary"] == "新しい短文"
    assert client.get("/api/cards").json()["weights"] == WEIGHTS
    assert len(client.get("/api/cards").json()["cards"]) == 5
    rare_ids = {row["task_id"] for row in client.get("/api/actions?rarity=rare").json()["items"]}
    assert rare_ids == {updated["task_id"], catalog[1]["task_id"]}
    assert client.get("/api/actions?rarity=normal").json()["items"][0]["task_id"] == "test_new"

    with pytest.raises(ValueError, match="Incomplete"):
        asyncio.run(app_module.refresh_once())
    assert client.get(card_url).json()["short_summary"] == "新しい短文"
