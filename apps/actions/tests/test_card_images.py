import hashlib
from io import BytesIO
import json
import sys

import httpx
import pytest
from PIL import Image

from backend.cards import collector
from backend.cards.images import card_images
from backend.cards.images.card_images import configured_workflow, generate, load_cards, load_workflow, seed_for
from backend.cards.images.comfy_client import ComfyClient, ComfyError

with BytesIO() as buffer:
    Image.new("RGB", (2, 2)).save(buffer, format="PNG")
    PNG = buffer.getvalue()
CARDS = [{"task_id": "abc001_a", "prompt": "1boy, walking", "negative_prompt": "text, lowres"}]
WORKFLOW = {"3": {"class_type": "KSampler", "inputs": {"seed": 0, "steps": 20}},
            "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
            "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "card"}}}
OPTIONS = dict(positive_node="6", negative_node="7", seed_node="3",
               output_node="9", size_node="5", step_node="3")


def test_generation_and_resume(tmp_path):
    requests = []

    def respond(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer secret"
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"system": {}})
        if request.url.path == "/prompt":
            workflow = json.loads(request.content)["prompt"]
            assert workflow["3"]["inputs"] == {"seed": seed_for("v1", "abc001_a"), "steps": 30}
            assert workflow["5"]["inputs"] == {"width": 1024, "height": 1024}
            assert workflow["6"]["inputs"]["text"] == CARDS[0]["prompt"]
            assert workflow["7"]["inputs"]["text"] == CARDS[0]["negative_prompt"]
            return httpx.Response(200, json={"prompt_id": "prompt-1"})
        if request.url.path == "/history/prompt-1":
            return httpx.Response(200, json={"prompt-1": {"status": {"completed": True},
                "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}})
        if request.url.path == "/view":
            assert request.url.params["filename"] == "a.png"
            return httpx.Response(200, content=PNG)
        raise AssertionError(request.url)

    kwargs = dict(template=WORKFLOW, version="v1", model_id="model-v1", size="1024x1024",
                  step=30, output_dir=tmp_path, **OPTIONS)
    with ComfyClient("https://comfy.example", "secret", transport=httpx.MockTransport(respond)) as client:
        client.check()
        first = generate(CARDS, client, **kwargs)
        assert first[0]["sha256"] == hashlib.sha256(PNG).hexdigest()
        assert (tmp_path / "abc001_a.png").read_bytes() == PNG
        assert generate(CARDS, client, **kwargs) == first
        with pytest.raises(ValueError, match="differs"):
            generate(CARDS, client, **(kwargs | {"size": "512x512"}))
    assert [r.url.path for r in requests].count("/prompt") == 1
    assert WORKFLOW["6"]["inputs"]["text"] == ""


def test_cards_and_workflow_validation(tmp_path):
    path = tmp_path / "cards.json"
    with pytest.raises(FileNotFoundError):
        load_cards(path)
    path.write_text("[]")
    with pytest.raises(ValueError, match="at least one"):
        load_cards(path)
    path.write_text(json.dumps(CARDS))
    assert load_cards(path) == CARDS
    path.write_text(json.dumps(CARDS * 2))
    with pytest.raises(ValueError, match="duplicate"):
        load_cards(path)
    with pytest.raises(ValueError, match="inputs.text"):
        configured_workflow(WORKFLOW, **(OPTIONS | {"positive_node": "9"}),
                            prompt="test", negative_prompt="bad", seed=1, size="512x512", step=30)
    with pytest.raises(ValueError, match="not found"):
        load_workflow(tmp_path / "missing.json")
    path.write_text("{invalid")
    with pytest.raises(ValueError, match="Invalid ComfyUI workflow JSON"):
        load_workflow(path)


def test_remote_errors():
    with pytest.raises(ValueError, match="path"):
        ComfyClient("https://example.com/api")
    with ComfyClient("https://comfy.example", transport=httpx.MockTransport(
            lambda request: httpx.Response(400, json={"error": "missing node"}))) as client:
        with pytest.raises(ComfyError, match="failed"):
            client.submit(WORKFLOW)


def test_retry_reuses_pending_prompt(tmp_path):
    calls = []

    class FakeClient:
        def submit(self, workflow):
            calls.append("submit")
            return "prompt-1"

        def result(self, prompt_id, *, timeout):
            calls.append("result")
            if calls.count("result") == 1:
                raise ComfyError("temporary failure")
            return {"outputs": {"9": {"images": [{"filename": "a.png"}]}}}

        def download(self, image):
            return PNG

    kwargs = dict(template=WORKFLOW, version="v1", model_id="model", size="512x512",
                  step=30, output_dir=tmp_path, **OPTIONS)
    with pytest.raises(ComfyError):
        generate(CARDS, FakeClient(), **kwargs)
    assert json.loads((tmp_path / "abc001_a.json").read_text())["status"] == "pending"
    generate(CARDS, FakeClient(), **kwargs)
    assert calls.count("submit") == 1


def test_main_reads_comfyui_env(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("COMFYUI_URL=http://localhost:8188\nCOMFYUI_MODEL=model-v1\nCOMFYUI_TOKEN=secret\n")
    monkeypatch.setattr(collector, "ENV_FILE", env_file)
    for key in ("COMFYUI_URL", "COMFYUI_MODEL", "COMFYUI_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    cards = tmp_path / "cards.json"
    cards.write_text(json.dumps(CARDS))
    workflow = tmp_path / "workflow.json"
    workflow.write_text(json.dumps(WORKFLOW))
    calls = []

    class FakeClient:
        def __init__(self, url, token):
            calls.append((url, token))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check(self):
            calls.append("check")

    monkeypatch.setattr(card_images, "ComfyClient", FakeClient)
    monkeypatch.setattr(card_images, "generate", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["card_images", "--cards", str(cards), "--workflow", str(workflow),
        "--image-version", "v1", "--positive-node", "6", "--seed-node", "3",
        "--negative-node", "7", "--output-node", "9", "--size-node", "5", "--step-node", "3"])
    card_images.main()
    assert calls[0] == ("http://localhost:8188", "secret")
    assert calls[2]["model_id"] == "model-v1"
