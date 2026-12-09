import base64
import hashlib
import json
import sys

import httpx
import pytest

from backend.card_images import generate, load_cards, seed_for
from backend import card_images, collector
from backend.localai_client import LocalAIClient, LocalAIError

PNG = b"\x89PNG\r\n\x1a\n" + b"fake png for transport test"
CARDS = [{"task_id": "abc001_a", "prompt": "高橋くんが歩く"}]


def test_generation_and_resume(tmp_path):
    requests = []

    def respond(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer secret"
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": []})
        assert request.url.path == "/v1/images/generations"
        body = json.loads(request.content)
        assert body == {"model": "model-v1", "prompt": "高橋くんが歩く",
                        "seed": seed_for("v1", "abc001_a"), "size": "512x512",
                        "n": 1, "response_format": "b64_json", "step": 30,
                        "negative_prompt": "text"}
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})

    with LocalAIClient("https://localai.example", "secret", transport=httpx.MockTransport(respond)) as client:
        client.check()
        kwargs = dict(version="v1", model_id="model-v1", size="512x512", step=30,
                      negative_prompt="text", output_dir=tmp_path)
        first = generate(CARDS, client, **kwargs)
        assert first[0]["sha256"] == hashlib.sha256(PNG).hexdigest()
        assert "review_status" not in first[0]
        assert (tmp_path / "abc001_a.png").read_bytes() == PNG
        assert generate(CARDS, client, **kwargs) == first
        with pytest.raises(ValueError, match="differs"):
            generate(CARDS, client, **(kwargs | {"size": "1024x1024"}))
    assert [r.url.path for r in requests].count("/v1/images/generations") == 1


def test_accepts_drafts_and_rejects_invalid_or_duplicate_cards(tmp_path):
    path = tmp_path / "cards.json"
    with pytest.raises(FileNotFoundError, match="Image prompt file not found"):
        load_cards(path)
    path.write_text("[]")
    with pytest.raises(ValueError, match="at least one"):
        load_cards(path)
    path.write_text(json.dumps(CARDS))
    assert load_cards(path) == CARDS
    path.write_text(json.dumps(CARDS * 2))
    with pytest.raises(ValueError, match="duplicate"):
        load_cards(path)


def test_remote_errors_and_unsafe_url():
    with pytest.raises(ValueError, match="path"):
        LocalAIClient("https://example.com/api")

    def reject(request):
        return httpx.Response(400, json={"error": "unknown model"})

    with LocalAIClient("https://localai.example", transport=httpx.MockTransport(reject)) as client:
        with pytest.raises(LocalAIError, match="failed"):
            client.generate(model="bad", prompt="test", seed=1, size="512x512")

    def unsafe(request):
        return httpx.Response(200, json={"data": [{"url": "https://other.example/image.png"}]})

    with LocalAIClient("https://localai.example", transport=httpx.MockTransport(unsafe)) as client:
        with pytest.raises(LocalAIError, match="unsafe"):
            client.generate(model="model", prompt="test", seed=1, size="512x512")


def test_url_response_and_retry(tmp_path):
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/v1/images/generations":
            if calls.count("/v1/images/generations") == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"data": [{"url": "https://localai.example/generated-images/card.png"}]})
        if request.url.path == "/generated-images/card.png":
            return httpx.Response(200, content=PNG)
        raise AssertionError(request.url)

    with LocalAIClient("https://localai.example", transport=httpx.MockTransport(respond)) as client:
        kwargs = dict(version="v1", model_id="model", size="512x512", output_dir=tmp_path)
        with pytest.raises(LocalAIError):
            generate(CARDS, client, **kwargs)
        assert not list(tmp_path.iterdir())
        generate(CARDS, client, **kwargs)
        assert (tmp_path / "abc001_a.png").read_bytes() == PNG


def test_main_reads_env_file_and_prefers_cli_and_environment(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text('LOCALAI_URL="http://file:8080"\nLOCALAI_MODEL=file-model\nLOCALAI_TOKEN=file-token\n')
    monkeypatch.setattr(collector, "ENV_FILE", env_file)
    for key in ("LOCALAI_URL", "LOCALAI_MODEL", "LOCALAI_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps(CARDS))
    calls = []

    class FakeClient:
        def __init__(self, url, token, *, timeout):
            calls.append((url, token, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check(self):
            pass

    monkeypatch.setattr(card_images, "LocalAIClient", FakeClient)
    monkeypatch.setattr(card_images, "generate", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["card_images", "--cards", str(cards), "--image-version", "v1"])
    card_images.main()
    assert calls[0] == ("http://file:8080", "file-token", 1800)
    assert calls[1]["model_id"] == "file-model"

    monkeypatch.setenv("LOCALAI_URL", "http://environment:8080")
    monkeypatch.setenv("LOCALAI_MODEL", "environment-model")
    monkeypatch.setenv("LOCALAI_TOKEN", "environment-token")
    monkeypatch.setattr(sys, "argv", ["card_images", "--cards", str(cards), "--image-version", "v1",
                                       "--localai-url", "http://cli:8080", "--model-id", "cli-model"])
    card_images.main()
    assert calls[2] == ("http://cli:8080", "environment-token", 1800)
    assert calls[3]["model_id"] == "cli-model"
