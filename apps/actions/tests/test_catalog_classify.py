import json

import httpx

from backend.cards.rarity.catalog_classify import classify_one, rule_floor


def test_native_classification_disables_thinking_and_preserves_debut():
    source = {"task_id": "arc002_1", "title": "A", "statement": "## 問題文\n本文",
              "statement_sha256": "abc"}

    def respond(request):
        assert request.url.path == "/api/v1/chat"
        payload = json.loads(request.content)
        assert payload["reasoning"] == "off"
        assert payload["store"] is False
        return httpx.Response(200, json={"output": [{"type": "message", "content": "normal"}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = classify_one(client, "http://127.0.0.1:1234/v1", "model", source)
    assert result["suggested_rarity"] == "normal"
    assert result["rarity"] == "ssr"
    assert "review_status" not in result


def test_rule_floor_catches_explicit_higher_rarity_evidence():
    assert rule_floor("青木くんと高橋くん") == ("rare", ["青木くん"])
    assert rule_floor("王様と青木くん") == ("sr", ["王様"])
    assert rule_floor("高橋くんが魔法を使う") == ("ssr", ["魔法"])


def test_retries_long_statement_with_larger_context():
    lengths = []

    def respond(request):
        payload = json.loads(request.content)
        lengths.append(payload.get("context_length"))
        if len(lengths) == 1:
            return httpx.Response(500, text="exceed_context_size_error")
        return httpx.Response(200, json={"output": [{"type": "message", "content": "normal"}]})

    source = {"task_id": "abc001_a", "title": "A", "statement": "長文", "statement_sha256": "x"}
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        classify_one(client, "http://127.0.0.1:1234/v1", "model", source)
    assert lengths == [None, 65536]
