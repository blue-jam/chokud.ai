import json

import numpy as np

from backend.api.search import SearchIndex
from backend.catalog import image_url


def test_keyword_semantic_and_unchanged_data(tmp_path):
    index = SearchIndex(tmp_path / "actions.db")
    index.embed = lambda text, kind: np.array([1, 0] if "ウナギ" in text else [0, 1], dtype=np.float32).tobytes()
    rows = [
        {"task_id": "a", "title": "買い物", "summary": "高橋君はウナギを買いに行く。",
         "url": "https://atcoder.jp/contests/abc400/tasks/abc400_d", "contest_date": "2025-04-05"},
        {"task_id": "b", "title": "散歩", "summary": "高橋君は公園を歩く。",
         "url": "https://atcoder.jp/contests/abc401/tasks/abc401_a", "contest_date": "2025-04-12"},
    ]
    rows.extend(dict(rows[1], task_id=task_id) for task_id in ["c", "d"])
    for row, rarity in zip(rows, ["normal", "rare", "sr", "ssr"]):
        row.update(contest="ABC", short_summary=row["summary"], rarity=rarity, image_url=image_url(row["task_id"], "v2"))
    data = json.dumps(rows, ensure_ascii=False).encode()
    assert index.build(data)
    assert not index.build(data)
    reopened = SearchIndex(index.path)
    assert reopened.source_sha == index.source_sha
    assert [x["task_id"] for x in index.search("ウナギ", "keyword", 1)["items"]] == ["a"]
    assert index.search("ウナギ", "semantic", 1)["items"][0]["task_id"] == "a"
    assert index.search("", "hybrid", 1)["total"] == 4
    assert index.search("ウナギ", "keyword", 2)["items"] == []
    assert [x["task_id"] for x in index.search("a", "keyword", 1, rarity="normal")["items"]] == ["a"]
    assert index.search("", "hybrid", 1, rarity="rare")["total"] == 1
