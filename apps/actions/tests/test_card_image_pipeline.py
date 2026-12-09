import hashlib
import json
import sys

import httpx
import pytest

from backend.card_image_prompts import draft_one, export_drafts, generate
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
            "content": "高橋君と二回のテスト"}]})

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
    assert json.loads(destination.read_text())[0] == {"task_id": "abc034_a", "prompt": "高橋君と二回のテスト"}
    with pytest.raises(ValueError, match="stale"):
        export_drafts([SOURCE], output, destination, "changed style")


def test_vision_audit_and_review_plan(tmp_path, monkeypatch):
    image_dir, prompt_dir, output_dir = (tmp_path / name for name in ("images", "prompts", "audits"))
    for directory in (image_dir, prompt_dir):
        directory.mkdir()
    (image_dir / "abc034_a.png").write_bytes(PNG)
    prompt = "高橋君と二回のテスト"
    (image_dir / "abc034_a.json").write_text(json.dumps({
        "task_id": "abc034_a", "sha256": hashlib.sha256(PNG).hexdigest(),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}))
    (prompt_dir / "abc034_a.json").write_text(json.dumps({
        "task_id": "abc034_a", "statement_sha256": SOURCE["statement_sha256"], "prompt": prompt}))

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/api/v1/chat"
        assert body["input"][1]["data_url"].startswith("data:image/png;base64,")
        return httpx.Response(200, json={"output": [{"type": "message", "content": json.dumps({
            "matches_statement": True, "has_text_or_logo": False,
            "visual_defects": False, "uncertain": False, "reason": "一致"})}]})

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

    def rarity(sources, output, **kwargs):
        calls.append("rarity")
        output.mkdir()
        (output / "abc034_a.json").write_text(json.dumps({"task_id": "abc034_a",
            "rarity": "normal",
            "llm_flagged": True, "classification_disagreed": False}))

    def prompts(sources, output, **kwargs):
        calls.append("prompts")
        output.mkdir()

    def export(sources, output, destination, style, selected_ids):
        calls.append("export")
        assert selected_ids == {"abc034_a"}
        destination.write_text(json.dumps([{"task_id": "abc034_a", "prompt": "test"}]))

    class FakeLocalAI:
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
        assert cards[0] == {"task_id": "abc034_a", "prompt": "test"}

    def audits(sources, image_dir, prompt_dir, output_dir, **kwargs):
        calls.append("audit")

    def plan(image_dir, audit_dir, **kwargs):
        calls.append("review")
        return {"image_count": 1, "flagged_task_ids": [], "sampled_task_ids": ["abc034_a"]}

    monkeypatch.setattr(gacha_production.catalog_classify, "run", classify)
    monkeypatch.setattr(gacha_production.catalog_generate, "run", rarity)
    monkeypatch.setattr(gacha_production.card_image_prompts, "generate", prompts)
    monkeypatch.setattr(gacha_production.card_image_prompts, "export_drafts", export)
    monkeypatch.setattr(gacha_production, "LocalAIClient", FakeLocalAI)
    monkeypatch.setattr(gacha_production, "generate_images", images)
    monkeypatch.setattr(gacha_production.card_image_audit, "audit", audits)
    monkeypatch.setattr(gacha_production.card_image_review, "review_plan", plan)
    result = gacha_production.run([SOURCE], lm_url="http://localhost:1234/v1",
        lm_model="text", vision_model="vision", localai_url="http://localhost:8080",
        image_model="image", style="style", image_version="v1", size="512x512",
        step=30, sample_size=20, seed=12, work_dir=tmp_path)
    assert calls == ["check", "classify", "rarity", "prompts", "export", "images", "audit", "review"]
    assert result["rarity_check_task_ids"] == ["abc034_a"]
    assert json.loads((tmp_path / "check-plan.json").read_text()) == result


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
    settings = {"LM_STUDIO_MODEL": "text", "LM_STUDIO_VISION_MODEL": "vision",
                "LOCALAI_URL": "http://localhost:8080", "LOCALAI_MODEL": "image"}
    monkeypatch.setattr(gacha_production, "load_env_file", lambda: settings)
    for key in settings:
        monkeypatch.delenv(key, raising=False)
    sources = [{"task_id": f"abc{i:03d}_a"} for i in range(1, 6)]
    monkeypatch.setattr(gacha_production, "prepare", lambda: sources)
    selected = []
    monkeypatch.setattr(gacha_production, "run", lambda rows, **kwargs: selected.extend(rows))
    monkeypatch.setattr(sys, "argv", ["gacha_production", "--limit", "2",
                                       "--style-file", str(style)])
    gacha_production.main()
    assert selected == sources[:2]
