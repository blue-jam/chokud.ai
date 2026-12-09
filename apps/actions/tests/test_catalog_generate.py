import hashlib
import json

import httpx
import pytest

from backend.catalog_generate import ensure_thinking_on, generate_one, validate_answer
from backend.catalog_publish import publish


def test_lm_studio_structured_rarity_and_debut_override():
    source = {"task_id": "abc034_a", "title": "A", "url": "https://atcoder.jp/contests/abc034/tasks/abc034_a?lang=ja",
              "summary_hint": "hint", "statement": "## 問題文\n本文", "statement_sha256": "abc"}
    answer = {"description": "高橋くんの話", "rarity": "normal", "rarity_reason": "普通の設定",
              "character_tags": [], "theme_tags": [], "needs_review": False}

    def respond(request):
        payload = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert payload["response_format"]["type"] == "json_schema"
        assert "## 問題文" in payload["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        candidate = generate_one(client, "http://127.0.0.1:1234/v1", "model", source)
    assert candidate["rarity"] == "ssr"
    assert candidate["debut_category"] == "abc"
    assert candidate["review_status"] == "needs_review"
    with pytest.raises(ValueError, match="Invalid rarity"):
        validate_answer({**answer, "rarity": "mythic"})


def test_verifier_requires_model_default_thinking_on():
    def respond(_request):
        return httpx.Response(200, json={"models": [{"key": "model", "capabilities": {"reasoning": {"default": "on"}}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        ensure_thinking_on(client, "http://127.0.0.1:1234/v1", "model")
        with pytest.raises(ValueError, match="thinking on"):
            ensure_thinking_on(client, "http://127.0.0.1:1234/v1", "other")


def test_publish_requires_approved_and_complete(tmp_path):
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
            "debut_category": None, "debut_contest_id": None, "review_status": "needs_review",
            "statement_sha256": source["statement_sha256"], "prompt_version": "v1",
            "prompt_sha256": "x", "model_id": "model"}
    path = candidates / "abc001_a.json"
    path.write_text(json.dumps(card))
    with pytest.raises(ValueError, match="Unapproved"):
        publish([source], candidates, "v1", decisions)
