import json
import sys

import httpx
import pytest
from PIL import Image

from backend.cards.images.card_image_prompts import draft_one, export_drafts, generate, parse_model_overrides
from backend.cards import gacha_production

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

    from backend.cards.images import card_image_prompts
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
    from backend.cards.images import card_image_prompts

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
    from backend.cards.images import card_image_prompts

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


def test_production_generates_png_and_webp(tmp_path, monkeypatch):
    calls = []

    def classify(sources, output, **kwargs):
        calls.append("classify")
        output.mkdir()
        (output / "abc034_a.json").write_text(json.dumps({"task_id": "abc034_a",
            "rarity": "ssr"}))
        return set()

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
    assert calls == ["classify", "prompts", "export", "images"]
    assert result == ({"abc034_a"}, set())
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
    monkeypatch.setattr(gacha_production.catalog_classify, "run", lambda *args, **kwargs: set())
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
    assert result == (set(), {SOURCE["task_id"]})
    assert not (tmp_path / "check-plan.json").exists()


def test_period_and_model_override_reach_production(tmp_path, monkeypatch):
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
    monkeypatch.setattr(gacha_production.collector, "load_env_file", lambda: settings)
    monkeypatch.setattr(gacha_production.collector, "CACHE", tmp_path / "atcoder")
    for key in settings:
        monkeypatch.delenv(key, raising=False)
    passed = {}
    def capture(args, **kwargs):
        passed.update(kwargs)
        assert args.start.isoformat() == "2025-04-01"
        assert args.end.isoformat() == "2025-04-30"
        return 0

    monkeypatch.setattr(gacha_production, "produce", capture)
    monkeypatch.setattr(sys, "argv", ["gacha_production", "--start", "2025-04-01",
                                       "--end", "2025-04-30", "--style-file", str(style)])
    assert gacha_production.main() == 0
    assert passed["image_settings"]["prompt_model_overrides"] == {"abc001_a": "alternate"}


def test_period_retry_publishes_only_completed_cards(tmp_path, monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    from backend.catalog import DATA, read_catalog

    task_ids = ("test_first", "test_retry")
    catalog = tmp_path / "actions.json"
    catalog.write_bytes(DATA.read_bytes())
    monkeypatch.setattr(gacha_production, "DATA", catalog)
    collected = []

    def collect(*args, data_path, skip_ids):
        collected.append(skip_ids.intersection(task_ids))
        original = read_catalog(DATA.read_bytes())[0]
        rows = [dict(original, task_id=task_id, contest_date="2025-04-01",
                     summary_prompt_sha256=gacha_production.collector.SUMMARY_PROMPT_SHA256)
                for task_id in task_ids]
        gacha_production.collector.write_rows(data_path, rows)
        return 0

    generated = []

    def generate_cards(sources, *, work_dir, **kwargs):
        pending = {source["task_id"] for source in sources}
        generated.append(pending)
        failures = {"test_retry"} if len(generated) == 1 else set()
        directory = work_dir / "catalog-classifications"
        directory.mkdir(exist_ok=True)
        for task_id in pending - failures:
            (directory / f"{task_id}.json").write_text(json.dumps({"task_id": task_id, "rarity": "rare"}))
        return pending - failures, failures

    monkeypatch.setattr(gacha_production.collector, "run", collect)
    monkeypatch.setattr(gacha_production, "prepare_one", lambda row: row)
    monkeypatch.setattr(gacha_production, "run", generate_cards)

    args = SimpleNamespace(start=date(2025, 4, 1), end=date(2025, 4, 30), max_pages=None)
    options = dict(work_dir=tmp_path / "cache", lm_url="test", lm_model="test", lm_token="",
                   math_model=None, image_settings={"image_version": "v2"})
    assert gacha_production.produce(args, **options) == 1
    assert {row["task_id"] for row in read_catalog(catalog.read_bytes())}.intersection(task_ids) == {"test_first"}
    assert gacha_production.produce(args, **options) == 0
    assert {row["task_id"] for row in read_catalog(catalog.read_bytes())}.intersection(task_ids) == set(task_ids)
    after_success = catalog.read_bytes()
    assert gacha_production.produce(args, **options) == 0
    assert catalog.read_bytes() == after_success
    assert collected == [set(), {"test_first"}, set(task_ids)]
    assert generated == [set(task_ids), {"test_retry"}]
