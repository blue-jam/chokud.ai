import hashlib
import json

import pytest

from backend.catalog_publish import publish, publish_classifications


def test_production_catalog_uses_first_pass_and_short_summary(tmp_path):
    classifications = tmp_path / "classifications"
    classifications.mkdir()
    sources = []
    for index, rarity in enumerate(("normal", "rare", "sr", "ssr"), 1):
        task_id = f"abc{index:03d}_a"
        source = {"task_id": task_id, "title": f"A{index}",
                  "short_summary": f"短い説明{index}", "statement": "青木くんと魔法",
                  "url": f"https://atcoder.jp/contests/abc{index:03d}/tasks/{task_id}?lang=ja",
                  "statement_sha256": f"hash-{index}"}
        sources.append(source)
        (classifications / f"{task_id}.json").write_text(json.dumps({
            "task_id": task_id, "statement_sha256": source["statement_sha256"],
            "suggested_rarity": rarity, "model_id": "12b", "rule_evidence": []}))
    decisions = tmp_path / "decisions.json"
    decisions.write_text("[]")
    catalog = publish_classifications(sources, classifications, "v1", decisions)
    assert catalog["counts"] == {"normal": 1, "rare": 1, "sr": 1, "ssr": 1}
    assert catalog["cards"][0]["description"] == "短い説明1"
    assert catalog["cards"][0]["rarity"] == "normal"
    assert catalog["cards"][0]["model_id"] == "12b"
    assert catalog["cards"][0]["character_tags"] == ["aoki"]
    assert catalog["cards"][0]["theme_tags"] == ["magic"]


def test_production_catalog_preserves_reviewed_historical_card(tmp_path):
    classifications = tmp_path / "classifications"
    classifications.mkdir()
    decisions = tmp_path / "decisions.json"
    decisions.write_text("[]")
    sources = []
    for index, rarity in enumerate(("normal", "rare", "sr", "ssr"), 1):
        task_id = f"abc{index:03d}_a"
        source = {"task_id": task_id, "title": f"A{index}", "short_summary": f"説明{index}",
                  "statement": "高橋君が歩く", "statement_sha256": f"hash-{index}",
                  "url": f"https://atcoder.jp/contests/abc{index:03d}/tasks/{task_id}?lang=ja"}
        sources.append(source)
        if index > 1:
            (classifications / f"{task_id}.json").write_text(json.dumps({
                "task_id": task_id, "statement_sha256": source["statement_sha256"],
                "suggested_rarity": rarity, "model_id": "12b"}))
    manual = {"abc001_a": {"task_id": "abc001_a", "title": "A1", "description": "説明1",
                           "source_url": sources[0]["url"], "statement_sha256": "hash-1",
                           "rarity": "normal", "model_id": "manual-review",
                           "debut_category": None, "debut_contest_id": None}}
    catalog = publish_classifications(sources, classifications, "v2", decisions, manual)
    assert catalog["cards"][0] == manual["abc001_a"]
    manual["abc001_a"]["statement_sha256"] = "stale"
    with pytest.raises(ValueError, match="Invalid manual catalog card"):
        publish_classifications(sources, classifications, "v2", decisions, manual)




def test_publish_requires_complete_consistent_cards(tmp_path):
    decisions = tmp_path / "decisions.json"
    decisions.write_text("[]")
    candidates = tmp_path / "candidates"
    candidates.mkdir()
    source = {"task_id": "abc001_a", "title": "A", "url": "https://atcoder.jp/contests/abc001/tasks/abc001_a?lang=ja",
              "statement_sha256": hashlib.sha256(b"statement").hexdigest()}
    with pytest.raises(ValueError, match="missing"):
        publish([source], candidates, "v1", decisions)
    card = {"task_id": source["task_id"], "title": "A", "description": "desc", "source_url": source["url"],
            "rarity": "normal", "rarity_reason": "normal", "character_tags": [], "theme_tags": [],
            "debut_category": None, "debut_contest_id": None,
            "statement_sha256": source["statement_sha256"], "prompt_version": "v1",
            "prompt_sha256": "x", "model_id": "model"}
    path = candidates / "abc001_a.json"
    path.write_text(json.dumps(card))
    with pytest.raises(ValueError, match="Each rarity"):
        publish([source], candidates, "v1", decisions)


def test_publish_catalog_without_per_card_approval(tmp_path):
    decisions = tmp_path / "decisions.json"
    decisions.write_text("[]")
    candidates = tmp_path / "candidates"
    candidates.mkdir()
    sources = []
    for index, rarity in enumerate(("normal", "rare", "sr", "ssr"), 1):
        task_id = f"abc{index:03d}_a"
        source = {"task_id": task_id, "title": f"A{index}",
                  "url": f"https://atcoder.jp/contests/abc{index:03d}/tasks/{task_id}?lang=ja",
                  "statement_sha256": f"hash-{index}"}
        sources.append(source)
        (candidates / f"{task_id}.json").write_text(json.dumps({
            "task_id": task_id, "title": source["title"], "description": "説明",
            "source_url": source["url"], "rarity": rarity, "rarity_reason": "根拠",
            "character_tags": [], "theme_tags": [], "debut_category": None,
            "debut_contest_id": None, "statement_sha256": source["statement_sha256"],
            "prompt_version": "v1", "prompt_sha256": "prompt", "model_id": "model"}))
    catalog = publish(sources, candidates, "v1", decisions)
    assert len(catalog["cards"]) == 4
    assert all("review_status" not in card for card in catalog["cards"])
