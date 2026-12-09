import json

import numpy as np

from backend.search import SearchIndex


def test_keyword_semantic_and_unchanged_data(tmp_path):
    index = SearchIndex(tmp_path / "actions.db")
    index.embed = lambda text, kind: np.array([1, 0] if "ウナギ" in text else [0, 1], dtype=np.float32).tobytes()
    data = json.dumps([
        {"task_id": "a", "title": "買い物", "summary": "高橋君はウナギを買いに行く。",
         "url": "https://atcoder.jp/contests/abc400/tasks/abc400_d", "contest_date": "2025-04-05"},
        {"task_id": "b", "title": "散歩", "summary": "高橋君は公園を歩く。",
         "url": "https://atcoder.jp/contests/abc401/tasks/abc401_a", "contest_date": "2025-04-12"},
    ], ensure_ascii=False).encode()
    assert index.build(data)
    assert not index.build(data)
    reopened = SearchIndex(index.path)
    assert reopened.source_sha == index.source_sha
    assert [x["task_id"] for x in index.search("ウナギ", "keyword", 1)["items"]] == ["a"]
    assert index.search("ウナギ", "semantic", 1)["items"][0]["task_id"] == "a"
    assert index.search("", "hybrid", 1)["total"] == 2
    assert index.search("ウナギ", "keyword", 2)["items"] == []
    assert [x["task_id"] for x in index.search("a", "keyword", 1, allowed_ids={"a"})["items"]] == ["a"]
    assert index.search("", "hybrid", 1, allowed_ids={"b"})["total"] == 1
