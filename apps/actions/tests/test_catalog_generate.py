import hashlib
import json

import httpx
import pytest

from backend.catalog_generate import ensure_thinking_on, generate_one, validate_answer, run
from backend.catalog_publish import publish


def test_summary_verification_uses_no_full_statement_when_agreed():
    source = {"task_id": "abc034_a", "title": "A", "url": "https://atcoder.jp/contests/abc034/tasks/abc034_a?lang=ja",
              "summary_hint": "高橋くんが二回のテストを受ける。", "statement": "## 問題文\n本文", "statement_sha256": "abc",
              "first_pass_rarity": "normal", "classification_sha256": "first-pass-hash",
              "classification_model_id": "classifier"}
    answer = {"description": "高橋くんの話", "rarity": "normal", "rarity_reason": "普通の設定",
              "character_tags": [], "theme_tags": [], "uncertain": False}
    calls = []

    def respond(request):
        payload = json.loads(request.content)
        calls.append(payload)
        assert request.url.path == "/v1/chat/completions"
        assert payload["response_format"]["type"] == "json_schema"
        assert "## 問題文" not in payload["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
            answer | {"needs_full_statement": False})}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        candidate = generate_one(client, "http://127.0.0.1:1234/v1", "model", source)
    assert candidate["rarity"] == "ssr"
    assert candidate["debut_category"] == "abc"
    assert "review_status" not in candidate
    assert candidate["verification_input"] == "summary"
    assert candidate["classification_model_id"] == "classifier"
    assert len(calls) == 1
    with pytest.raises(ValueError, match="Invalid rarity"):
        validate_answer({**answer, "rarity": "mythic"})


@pytest.mark.parametrize("summary_answer,expected_reason", [
    ({"rarity": "rare", "needs_full_statement": False, "uncertain": False}, "classification_disagreed"),
    ({"rarity": "normal", "needs_full_statement": True, "uncertain": False}, "summary_uncertain"),
])
def test_suspicious_summary_triggers_full_statement(summary_answer, expected_reason):
    source = {"task_id": "abc001_a", "title": "A", "url": "https://atcoder.jp/example",
              "summary_hint": "高橋くんが歩く", "statement": "## 問題文\n高橋くんが歩く。",
              "statement_sha256": "abc", "first_pass_rarity": "normal",
              "classification_sha256": "first-pass-hash", "classification_model_id": "classifier"}
    answer = {"description": "高橋くんが歩く", "rarity": "normal", "rarity_reason": "普通の設定",
              "character_tags": [], "theme_tags": [], "uncertain": False}
    calls = []

    def respond(request):
        payload = json.loads(request.content)
        calls.append(payload)
        result = answer | summary_answer if len(calls) == 1 else answer
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        candidate = generate_one(client, "http://127.0.0.1:1234/v1", "verifier", source)
    assert len(calls) == 2
    assert "## 問題文" not in calls[0]["messages"][1]["content"]
    assert "## 問題文" in calls[1]["messages"][1]["content"]
    assert candidate["verification_input"] == "full_statement"
    assert expected_reason in candidate["full_statement_reasons"]
    assert candidate["llm_flagged"]


def test_invalid_summary_response_falls_back_to_full_statement():
    source = {"task_id": "abc001_a", "title": "A", "url": "https://atcoder.jp/example",
              "summary_hint": "高橋くんが歩く", "statement": "## 問題文\n高橋くんが歩く。",
              "statement_sha256": "abc", "first_pass_rarity": "normal",
              "classification_sha256": "first-pass-hash", "classification_model_id": "classifier"}
    full = {"description": "高橋くんが歩く", "rarity": "normal", "rarity_reason": "普通の設定",
            "character_tags": [], "theme_tags": [], "uncertain": False}
    calls = []

    def respond(request):
        calls.append(json.loads(request.content))
        content = "broken JSON" if len(calls) == 1 else json.dumps(full)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        candidate = generate_one(client, "http://127.0.0.1:1234/v1", "verifier", source)
    assert len(calls) == 2
    assert "## 問題文" in calls[1]["messages"][1]["content"]
    assert candidate["full_statement_reasons"] == ["invalid_summary_response"]


def test_run_allows_separate_classification_and_verification_models(tmp_path, monkeypatch):
    from backend import catalog_generate
    source = {"task_id": "abc001_a", "title": "A", "url": "https://atcoder.jp/example",
              "summary_hint": "高橋くんが歩く", "statement": "## 問題文\n高橋くんが歩く。",
              "statement_sha256": "abc"}
    classifications = tmp_path / "classifications"
    classifications.mkdir()
    (classifications / "abc001_a.json").write_text(json.dumps({
        "statement_sha256": "abc", "model_id": "classifier", "suggested_rarity": "normal",
        "model_suggested_rarity": "normal", "rule_evidence": []}))
    monkeypatch.setattr(catalog_generate, "load_decisions", lambda *args, **kwargs: {})
    monkeypatch.setattr(catalog_generate, "ensure_thinking_on", lambda *args: None)
    seen = []

    def fake_generate(client, url, model, prepared):
        seen.append((model, prepared["classification_model_id"]))
        return {"task_id": "abc001_a", "rarity": "normal", "statement_sha256": "abc",
                "summary_sha256": hashlib.sha256(source["summary_hint"].encode()).hexdigest(),
                "classification_sha256": prepared["classification_sha256"],
                "prompt_version": catalog_generate.PROMPT_VERSION, "model_id": model}

    monkeypatch.setattr(catalog_generate, "generate_one", fake_generate)
    catalog_generate.run([source], tmp_path / "out", url="http://localhost:1234/v1",
                         model="verifier", classification_model="classifier",
                         classifications_dir=classifications)
    assert seen == [("verifier", "classifier")]


def test_old_unreviewed_candidate_is_archived_then_regenerated(tmp_path, monkeypatch):
    from backend import catalog_generate
    source = {"task_id": "abc001_a", "title": "A", "url": "https://atcoder.jp/example",
              "summary_hint": "高橋くんが歩く", "statement": "## 問題文\n高橋くんが歩く。",
              "statement_sha256": "abc"}
    classifications = tmp_path / "classifications"
    classifications.mkdir()
    (classifications / "abc001_a.json").write_text(json.dumps({
        "statement_sha256": "abc", "model_id": "model", "suggested_rarity": "normal",
        "model_suggested_rarity": "normal", "rule_evidence": []}))
    output = tmp_path / "out"
    output.mkdir()
    legacy = {"task_id": "abc001_a", "review_status": "needs_review",
              "prompt_version": "rarity-verify-v4", "statement_sha256": "abc", "model_id": "old-model",
              "description": "old"}
    path = output / "abc001_a.json"
    path.write_text(json.dumps(legacy))
    monkeypatch.setattr(catalog_generate, "load_decisions", lambda *args, **kwargs: {})
    monkeypatch.setattr(catalog_generate, "ensure_thinking_on", lambda *args: None)
    monkeypatch.setattr(catalog_generate, "generate_one", lambda client, url, model, prepared: {
        "task_id": "abc001_a", "description": "new", "rarity": "normal",
        "prompt_version": catalog_generate.PROMPT_VERSION})
    catalog_generate.run([source], output, url="http://localhost:1234/v1", model="model",
                         classifications_dir=classifications)
    assert json.loads(path.read_text())["description"] == "new"
    archives = list((output / ".history").glob("abc001_a.*.json"))
    assert len(archives) == 1
    assert json.loads(archives[0].read_text()) == legacy

    path.write_text(json.dumps(legacy | {"review_status": "approved"}))
    catalog_generate.run([source], output, url="http://localhost:1234/v1", model="model",
                         classifications_dir=classifications)
    assert json.loads(path.read_text())["description"] == "new"
    assert len(list((output / ".history").glob("abc001_a.*.json"))) == 2


def test_verifier_requires_model_default_thinking_on():
    def respond(_request):
        return httpx.Response(200, json={"models": [{"key": "model", "capabilities": {"reasoning": {"default": "on"}}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        ensure_thinking_on(client, "http://127.0.0.1:1234/v1", "model")
        with pytest.raises(ValueError, match="thinking on"):
            ensure_thinking_on(client, "http://127.0.0.1:1234/v1", "other")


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
