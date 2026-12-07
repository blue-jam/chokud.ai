import asyncio
import json

import numpy as np

from backend import app as app_module
from backend.search import SearchIndex


def test_local_source_refreshes_file_without_requesting_remote_data(monkeypatch, tmp_path):
    data_file = tmp_path / "actions.json"
    index = SearchIndex(tmp_path / "actions.db")
    index.embed = lambda *_: np.array([1, 0], dtype=np.float32).tobytes()

    class NoRemoteClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("remote data was requested")

    monkeypatch.setattr(app_module, "DATA_SOURCE", "local")
    monkeypatch.setattr(app_module, "LOCAL_DATA", data_file)
    monkeypatch.setattr(app_module, "index", index)
    monkeypatch.setattr(app_module.httpx, "AsyncClient", NoRemoteClient)

    row = {"task_id": "abc400_a", "title": "買い物", "summary": "高橋君は買い物をする。",
           "url": "https://atcoder.jp/contests/abc400/tasks/abc400_a", "contest_date": "2025-04-05"}
    data_file.write_text(json.dumps([row]), encoding="utf-8")
    asyncio.run(app_module.refresh_once())
    assert index.search("", "keyword", 1)["total"] == 1

    data_file.write_text("[]", encoding="utf-8")
    asyncio.run(app_module.refresh_once())
    assert index.search("", "keyword", 1)["total"] == 0
