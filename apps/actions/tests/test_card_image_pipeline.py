import hashlib
import json
import sys

import httpx
import pytest
from PIL import Image

from backend.card_image_prompts import draft_one, export_drafts, generate, parse_model_overrides
from backend.card_image_audit import audit, inspect_one
from backend.card_image_review import review_plan
from backend import gacha_production

PNG = b"\x89PNG\r\n\x1a\n" + b"test image"
SOURCE = {"task_id": "abc034_a", "title": "A - テスト", "url": "https://atcoder.jp/example",
          "statement": "高橋君が二回テストを受けた。", "statement_sha256": "statement-hash"}


def test_prompt_draft_resume_and_export(tmp_path):
    output = tmp_path / "prompts"
    requests = []

    def respond(request):
        requests.append(request)
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat"
        assert body["reasoning"] == "off"
        assert body["store"] is False
        assert SOURCE["statement"] in body["input"]
        return httpx.Response(200, json={"output": [{"type": "message",
            "content": json.dumps({"positive_prompt": "1boy, taking a test",
                                   "negative_prompt": "extra people"})}]})

    # Substitute the HTTP transport while keeping the batch loop and resume logic.
    class Client(httpx.Client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(respond), **kwargs)

    from backend import card_image_prompts
    original = card_image_prompts.httpx.Client
    card_image_prompts.httpx.Client = Client
    try:
        generate([SOURCE], output, url="http://localhost:1234/v1", model="model", style="style")
        generate([SOURCE], output, url="http://localhost:1234/v1", model="model", style="style")
    finally:
        card_image_prompts.httpx.Client = original
    assert len(requests) == 1
    candidate = json.loads((output / "abc034_a.json").read_text())
    assert "review_status" not in candidate
    assert candidate["reasoning_setting"] == "off"
    destination = tmp_path / "export.json"
    assert export_drafts([SOURCE], output, destination, "style") == 1
    exported = json.loads(destination.read_text())[0]
    assert exported["task_id"] == "abc034_a"
    assert exported["prompt"].startswith("masterpiece, high score, great score, absurdres")
    assert "1boy, taking a test" in exported["prompt"]
    assert "bad hands" in exported["negative_prompt"]
    assert "extra people" in exported["negative_prompt"]
    with pytest.raises(ValueError, match="stale"):
        export_drafts([SOURCE], output, destination, "changed style")


def test_prompt_json_failure_is_recorded_and_other_tasks_continue(tmp_path, monkeypatch):
    from backend import card_image_prompts

    output = tmp_path / "prompts"
    failed_source = SOURCE
    good_source = {**SOURCE, "task_id": "abc034_b"}
    attempts = {"abc034_a": 0, "abc034_b": 0}
    recover = False

    def respond(request):
        nonlocal recover
        source_id = "abc034_a" if SOURCE["statement"] in json.loads(request.content)["input"] else "abc034_b"
        attempts[source_id] += 1
        content = ("" if source_id == "abc034_a" and not recover else
                   json.dumps({"positive_prompt": "1boy, taking a test",
                               "negative_prompt": "extra people"}))
        return httpx.Response(200, json={"output": [{"type": "message", "content": content}]})

    good_source["statement"] = "別の問題文"
    real_client = httpx.Client
    monkeypatch.setattr(card_image_prompts.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(card_image_prompts.time, "sleep", lambda _: None)

    failed = generate([failed_source, good_source], output, url="http://localhost:1234/v1",
                      model="model", style="style", workers=2)
    assert failed == {"abc034_a"}
    assert attempts == {"abc034_a": 3, "abc034_b": 1}
    failure_path = output / ".failures" / "abc034_a.json"
    assert json.loads(failure_path.read_text())["attempts"] == 3
    assert not (output / "abc034_a.json").exists()
    destination = tmp_path / "export.json"
    assert export_drafts([good_source], output, destination, "style", {"abc034_b"}) == 1

    recover = True
    assert generate([failed_source], output, url="http://localhost:1234/v1",
                    model="model", style="style") == set()
    assert not failure_path.exists()
    assert (output / "abc034_a.json").exists()


def test_prompt_model_override_only_regenerates_selected_task(tmp_path, monkeypatch):
    from backend import card_image_prompts

    other = {**SOURCE, "task_id": "abc034_b"}
    used = []

    def respond(request):
        body = json.loads(request.content)
        used.append(body["model"])
        return httpx.Response(200, json={"output": [{"type": "message", "content": json.dumps({
            "positive_prompt": "test scene", "negative_prompt": "extra people"})}]})

    real_client = httpx.Client
    monkeypatch.setattr(card_image_prompts.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(respond), **kwargs))
    output = tmp_path / "prompts"
    options = {"url": "http://localhost:1234/v1", "model": "default", "style": "style",
               "workers": 1}
    generate([SOURCE, other], output, **options)
    overrides = parse_model_overrides('{"abc034_a":"alternate"}')
    generate([SOURCE, other], output, model_overrides=overrides, **options)
    generate([SOURCE, other], output, model_overrides=overrides, **options)

    assert used == ["default", "default", "alternate"]
    assert json.loads((output / "abc034_a.json").read_text())["model_id"] == "alternate"
    assert json.loads((output / "abc034_b.json").read_text())["model_id"] == "default"
    assert len(list((output / ".history").glob("abc034_a.*.json"))) == 1
    with pytest.raises(ValueError, match="must map task IDs"):
        parse_model_overrides('{"abc034_a":""}')


def test_vision_audit_and_review_plan(tmp_path, monkeypatch):
    image_dir, prompt_dir, output_dir = (tmp_path / name for name in ("images", "prompts", "audits"))
    for directory in (image_dir, prompt_dir):
        directory.mkdir()
    (image_dir / "abc034_a.png").write_bytes(PNG)
    prompt = "1boy, taking a test"
    negative_prompt = "text, extra people"
    (image_dir / "abc034_a.json").write_text(json.dumps({
        "task_id": "abc034_a", "sha256": hashlib.sha256(PNG).hexdigest(),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "negative_prompt_sha256": hashlib.sha256(negative_prompt.encode()).hexdigest()}))
    (prompt_dir / "abc034_a.json").write_text(json.dumps({
        "task_id": "abc034_a", "statement_sha256": SOURCE["statement_sha256"],
        "prompt": prompt, "negative_prompt": negative_prompt}))

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat"
        assert body["input"][1]["data_url"].startswith("data:image/png;base64,")
        assert body["reasoning"] == "off"
        return httpx.Response(200, json={"output": [{"type": "message", "content": "```json\n" + json.dumps({
            "matches_statement": True, "has_text_or_logo": False,
            "visual_defects": False, "uncertain": False, "reason": "一致"}) + "\n```"}]})

    from backend import card_image_audit
    real_client = httpx.Client
    monkeypatch.setattr(card_image_audit.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(respond), **kwargs))
    audit([SOURCE], image_dir, prompt_dir, output_dir, url="http://localhost:1234/v1", model="vision")
    assert review_plan(image_dir, output_dir, sample_size=20)["sampled_task_ids"] == ["abc034_a"]
    result = json.loads((output_dir / "abc034_a.json").read_text())
    result["status"] = "flagged"
    (output_dir / "abc034_a.json").write_text(json.dumps(result))
    assert review_plan(image_dir, output_dir)["flagged_task_ids"] == ["abc034_a"]


def test_single_command_runs_all_stages_and_writes_review_plan(tmp_path, monkeypatch):
    calls = []

    def classify(sources, output, **kwargs):
        calls.append("classify")
        output.mkdir()
        (output / "abc034_a.json").write_text(json.dumps({"task_id": "abc034_a",
            "rarity": "ssr"}))

    def prompts(sources, output, **kwargs):
        calls.append("prompts")
        output.mkdir()

    def export(sources, output, destination, style, selected_ids):
        calls.append("export")
        assert selected_ids == {"abc034_a"}
        destination.write_text(json.dumps([{"task_id": "abc034_a", "prompt": "test",
                                           "negative_prompt": "bad"}]))

    class FakeComfyUI:
        def __init__(self, *_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check(self):
            calls.append("check")

    def images(cards, client, **kwargs):
        calls.append("images")
        assert cards[0] == {"task_id": "abc034_a", "prompt": "test", "negative_prompt": "bad"}
        kwargs["output_dir"].mkdir()
        Image.new("RGB", (2, 2), "red").save(kwargs["output_dir"] / "abc034_a.png")

    monkeypatch.setattr(gacha_production.catalog_classify, "run", classify)
    monkeypatch.setattr(gacha_production.card_image_prompts, "generate", prompts)
    monkeypatch.setattr(gacha_production.card_image_prompts, "export_drafts", export)
    monkeypatch.setattr(gacha_production, "ComfyClient", FakeComfyUI)
    monkeypatch.setattr(gacha_production, "generate_images", images)
    result = gacha_production.run([SOURCE], lm_url="http://localhost:1234/v1",
        lm_model="text", comfyui_url="http://localhost:8188",
        image_model="image", workflow={"9": {}}, positive_node="6", negative_node="7", seed_node="3",
        output_node="9", size_node="5", step_node="3",
        style="style", image_version="v1", size="512x512",
        step=30, work_dir=tmp_path)
    assert calls == ["check", "classify", "prompts", "export", "images"]
    assert result == {"image_count": 1, "failed_prompt_task_ids": []}
    png = tmp_path / "card-images-comfyui-v1" / "abc034_a.png"
    webp_dir = tmp_path / "card-images-webp-v1"
    assert png.is_file()
    assert [path.name for path in webp_dir.iterdir()] == ["abc034_a.webp"]
    with Image.open(webp_dir / "abc034_a.webp") as converted:
        assert converted.format == "WEBP"
        assert converted.size == (2, 2)
    assert not (tmp_path / "check-plan.json").exists()


def test_single_command_records_all_failed_prompts_without_running_image_stages(tmp_path, monkeypatch):
    class FakeComfyUI:
        def __init__(self, *_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check(self):
            pass

    monkeypatch.setattr(gacha_production, "ComfyClient", FakeComfyUI)
    monkeypatch.setattr(gacha_production.catalog_classify, "run", lambda *args, **kwargs: None)
    monkeypatch.setattr(gacha_production.card_image_prompts, "generate",
                        lambda *args, **kwargs: {SOURCE["task_id"]})
    monkeypatch.setattr(gacha_production.card_image_prompts, "export_drafts",
                        lambda *args, **kwargs: pytest.fail("export should be skipped"))
    result = gacha_production.run([SOURCE], lm_url="http://localhost:1234/v1",
        lm_model="text", comfyui_url="http://localhost:8188",
        image_model="image", workflow={"9": {}}, positive_node="6", negative_node="7", seed_node="3",
        output_node="9", size_node="5", step_node="3",
        style="style", image_version="v1", size="512x512",
        step=30, work_dir=tmp_path)
    assert result["failed_prompt_task_ids"] == [SOURCE["task_id"]]
    assert result["image_count"] == 0
    assert not (tmp_path / "check-plan.json").exists()


def test_review_sample_spreads_across_rarity_and_contest(tmp_path):
    image_dir = tmp_path / "images"
    audit_dir = tmp_path / "audits"
    image_dir.mkdir()
    audit_dir.mkdir()
    rarities = {"abc001_a": "normal", "abc002_a": "normal",
                "agc001_a": "ssr", "agc002_a": "ssr"}
    for task_id in rarities:
        (image_dir / f"{task_id}.png").write_bytes(PNG)
        (audit_dir / f"{task_id}.json").write_text(json.dumps({
            "task_id": task_id, "status": "pass"}))
    plan = review_plan(image_dir, audit_dir, sample_size=2, seed=1, rarities=rarities)
    assert len(plan["sampled_task_ids"]) == 2
    assert {task_id[:3] for task_id in plan["sampled_task_ids"]} == {"abc", "agc"}
    limited = review_plan(image_dir, audit_dir, sample_size=20, seed=1,
                          rarities=rarities, task_ids={"abc001_a", "agc001_a"})
    assert limited["image_count"] == 2
    assert limited["sampled_task_ids"] == ["abc001_a", "agc001_a"]


def test_limit_option_selects_only_requested_cards_for_all_stages(tmp_path, monkeypatch):
    style = tmp_path / "style.txt"
    style.write_text("common style")
    settings = {"LM_STUDIO_MODEL": "text",
                "LM_STUDIO_PROMPT_MODEL_OVERRIDES": '{"abc001_a":"alternate"}',
                "COMFYUI_URL": "http://localhost:8188", "COMFYUI_MODEL": "image",
                "COMFYUI_WORKFLOW": str(tmp_path / "workflow.json"),
                "COMFYUI_POSITIVE_NODE": "6", "COMFYUI_SEED_NODE": "3",
                "COMFYUI_NEGATIVE_NODE": "7",
                "COMFYUI_OUTPUT_NODE": "9", "COMFYUI_SIZE_NODE": "5", "COMFYUI_STEP_NODE": "3"}
    (tmp_path / "workflow.json").write_text(json.dumps({
        "3": {"class_type": "KSampler", "inputs": {"seed": 0, "steps": 30}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": 1024, "height": 1024}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "card"}},
    }))
    monkeypatch.setattr(gacha_production, "load_env_file", lambda: settings)
    for key in settings:
        monkeypatch.delenv(key, raising=False)
    sources = [{"task_id": f"abc{i:03d}_a"} for i in range(1, 6)]
    monkeypatch.setattr(gacha_production, "prepare", lambda: sources)
    selected = []
    passed = {}
    def capture(rows, **kwargs):
        selected.extend(rows)
        passed.update(kwargs)
    monkeypatch.setattr(gacha_production, "run", capture)
    monkeypatch.setattr(sys, "argv", ["gacha_production", "--limit", "2",
                                       "--style-file", str(style)])
    gacha_production.main()
    assert selected == sources[:2]
    assert passed["prompt_model_overrides"] == {"abc001_a": "alternate"}
