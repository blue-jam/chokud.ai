import hashlib
import json

import httpx
import pytest

from backend.card_images import configured_workflow, generate, load_cards, seed_for
from backend.comfy_client import ComfyClient, ComfyError


WORKFLOW = {"6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            "3": {"class_type": "KSampler", "inputs": {"seed": 0}},
            "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "card"}}}
PNG = b"\x89PNG\r\n\x1a\n" + b"fake png for transport test"


def test_remote_generation_and_resume(tmp_path):
    requests = []

    def respond(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer secret"
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"system": {}})
        if request.url.path == "/prompt":
            submitted = json.loads(request.content)
            assert submitted["prompt"]["6"]["inputs"]["text"] == "高橋くんが歩く"
            assert submitted["prompt"]["3"]["inputs"]["seed"] == seed_for("v1", "abc001_a")
            return httpx.Response(200, json={"prompt_id": "prompt-1", "number": 1})
        if request.url.path == "/history/prompt-1":
            return httpx.Response(200, json={"prompt-1": {"status": {"completed": True},
                "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}})
        if request.url.path == "/view":
            assert request.url.params["filename"] == "a.png"
            return httpx.Response(200, content=PNG)
        raise AssertionError(request.url)

    cards = [{"task_id": "abc001_a", "prompt": "高橋くんが歩く", "review_status": "approved"}]
    with ComfyClient("https://comfy.example", "secret", transport=httpx.MockTransport(respond)) as client:
        client.check()
        first = generate(cards, WORKFLOW, client, version="v1", model_id="model-v1",
                         positive_node="6", seed_node="3", output_node="9", output_dir=tmp_path)
        assert first[0]["sha256"] == hashlib.sha256(PNG).hexdigest()
        assert (tmp_path / "abc001_a.png").read_bytes() == PNG
        assert generate(cards, WORKFLOW, client, version="v1", model_id="model-v1",
                        positive_node="6", seed_node="3", output_node="9", output_dir=tmp_path) == first
    assert [r.url.path for r in requests].count("/prompt") == 1
    assert WORKFLOW["6"]["inputs"]["text"] == ""


def test_rejects_unapproved_or_duplicate_cards(tmp_path):
    path = tmp_path / "cards.json"
    path.write_text(json.dumps([{"task_id": "abc001_a", "prompt": "test", "review_status": "needs_review"}]))
    with pytest.raises(ValueError, match="approval"):
        load_cards(path)
    path.write_text(json.dumps([{"task_id": "abc001_a", "prompt": "test", "review_status": "approved"}] * 2))
    with pytest.raises(ValueError, match="duplicate"):
        load_cards(path)


def test_workflow_and_remote_errors():
    with pytest.raises(ValueError, match="inputs.text"):
        configured_workflow(WORKFLOW, "9", "3", "prompt", 1)
    with pytest.raises(ValueError, match="path"):
        ComfyClient("https://example.com/api")

    def reject(request):
        return httpx.Response(400, json={"error": "missing node"})

    with ComfyClient("https://comfy.example", transport=httpx.MockTransport(reject)) as client:
        with pytest.raises(ComfyError, match="failed"):
            client.submit(WORKFLOW)


def test_rejects_failed_history_and_invalid_image():
    def respond(request):
        if request.url.path.startswith("/history/"):
            return httpx.Response(200, json={"bad": {"status": {"completed": False, "status_str": "error"}}})
        return httpx.Response(200, content=b"")

    with ComfyClient("http://127.0.0.1:8188", transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ComfyError, match="execution failed"):
            client.result("bad")
        with pytest.raises(ComfyError, match="invalid output"):
            client.download({"filename": "a.png", "subfolder": "", "type": "input"})


def test_retry_reuses_pending_comfy_prompt(tmp_path):
    calls = []

    class FakeClient:
        def submit(self, _workflow):
            calls.append("submit")
            return "prompt-1"

        def result(self, _prompt_id, *, timeout):
            calls.append("result")
            if calls.count("result") == 1:
                raise ComfyError("temporary failure")
            return {"outputs": {"9": {"images": [{"filename": "a.png"}]}}}

        def download(self, _image):
            return PNG

    cards = [{"task_id": "abc001_a", "prompt": "prompt", "review_status": "approved"}]
    kwargs = dict(version="v1", model_id="model-v1", positive_node="6", seed_node="3",
                  output_node="9", output_dir=tmp_path)
    with pytest.raises(ComfyError):
        generate(cards, WORKFLOW, FakeClient(), **kwargs)
    assert json.loads((tmp_path / "abc001_a.json").read_text())["status"] == "pending"
    generate(cards, WORKFLOW, FakeClient(), **kwargs)
    assert calls.count("submit") == 1
