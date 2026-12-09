"""Inspect generated card images against AtCoder statements with an LM Studio VLM."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import time

import httpx

from backend.catalog_source import prepare
from backend.collector import load_env_file
from backend.parallel import map_batches

AUDIT_VERSION = "card-image-audit-v3"
SYSTEM_PROMPT = """あなたはカード画像の検査者です。問題文と画像用プロンプトを資料として扱い、画像に描かれた内容と照合してください。問題文にない人物・道具・行動が目立つ場合、別の問題の場面に見える場合、読める文字・数字・ロゴが混入した場合、人物や物体が破綻している場合、判断できない場合を検出してください。推測で合格にしないでください。JSONオブジェクトのみ返してください。キーは matches_statement, has_text_or_logo, visual_defects, uncertain, reason。最初の4つは真偽値、reasonは短い日本語の説明です。"""
BOOL_FIELDS = ("matches_statement", "has_text_or_logo", "visual_defects", "uncertain")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def inspect_one(client: httpx.Client, url: str, model: str, source: dict,
                prompt: str, image: bytes, negative_prompt: str = "") -> dict:
    payload = {"model": model, "system_prompt": SYSTEM_PROMPT, "temperature": 0,
               "stream": False, "store": False, "reasoning": "off",
               "max_output_tokens": 512, "input": [
                   {"type": "text", "content": json.dumps({
                       "title": source["title"], "statement": source["statement"],
                       "image_prompt": prompt,
                       "negative_image_prompt": negative_prompt}, ensure_ascii=False)},
                   {"type": "image", "data_url": "data:image/png;base64," + base64.b64encode(image).decode()},
               ]}
    native_url = url.rstrip("/").removesuffix("/v1") + "/api/v1/chat"
    response = client.post(native_url, json=payload, timeout=300)
    response.raise_for_status()
    messages = [item["content"] for item in response.json()["output"] if item["type"] == "message"]
    content = "".join(messages).strip()
    if not content:
        raise ValueError(f"Empty image audit response for {source['task_id']}")
    if content.startswith("```json\n") and content.endswith("\n```"):
        content = content[len("```json\n"):-len("\n```")].strip()
    answer = json.loads(content)
    if (not isinstance(answer, dict) or set(answer) != {*BOOL_FIELDS, "reason"}
            or any(type(answer[field]) is not bool for field in BOOL_FIELDS)
            or not isinstance(answer["reason"], str) or not answer["reason"].strip()):
        raise ValueError(f"Invalid image audit response for {source['task_id']}")
    return answer


def audit(sources: list[dict], image_dir: Path, prompt_dir: Path, output_dir: Path,
          *, url: str, model: str, token: str = "", limit: int = 0,
          workers: int = 4) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    selected = [source for source in sources if (image_dir / f"{source['task_id']}.png").exists()]
    selected = selected[:limit] if limit else selected
    if not selected:
        raise ValueError(f"No generated PNG images found in {image_dir}")
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    def inspect(source):
        task_id = source["task_id"]
        image = (image_dir / f"{task_id}.png").read_bytes()
        image_record = json.loads((image_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        prompt_record = json.loads((prompt_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        if (image_record.get("task_id") != task_id or image_record.get("sha256") != sha256(image)
                or prompt_record.get("task_id") != task_id
                or prompt_record.get("statement_sha256") != source["statement_sha256"]
                or image_record.get("prompt_sha256") != sha256(prompt_record["prompt"].encode())
                or image_record.get("negative_prompt_sha256") != sha256(
                    prompt_record["negative_prompt"].encode())):
            raise ValueError(f"Image or prompt record does not match source: {task_id}")
        path = output_dir / f"{task_id}.json"
        inputs = {"image_sha256": sha256(image), "statement_sha256": source["statement_sha256"],
                  "prompt_sha256": image_record["prompt_sha256"],
                  "negative_prompt_sha256": image_record["negative_prompt_sha256"],
                  "audit_version": AUDIT_VERSION,
                  "instruction_sha256": sha256(SYSTEM_PROMPT.encode()), "model_id": model}
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            if all(previous.get(key) == value for key, value in inputs.items()):
                if previous.get("status") == "needs_review":
                    previous["status"] = "flagged"
                    path.write_text(json.dumps(previous, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                return None
            raise ValueError(f"Existing audit has different inputs: {path}; use a new output directory")
        with httpx.Client(headers=headers, follow_redirects=False) as client:
            for attempt in range(3):
                try:
                    findings = inspect_one(client, url, model, source, prompt_record["prompt"],
                                           image, prompt_record["negative_prompt"])
                    break
                except (httpx.HTTPError, ValueError, KeyError, IndexError, json.JSONDecodeError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
        status = "pass" if (findings["matches_statement"] and not any(
            findings[key] for key in ("has_text_or_logo", "visual_defects", "uncertain"))) else "flagged"
        record = {"task_id": task_id, **inputs, **findings, "status": status}
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return status

    for index, (source, status) in enumerate(zip(selected, map_batches(selected, inspect, workers=workers)), 1):
        if status is not None:
            print(f"[{index}/{len(selected)}] {source['task_id']}: {status}", flush=True)


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lm-url", default=os.environ.get("LM_STUDIO_URL", env.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")))
    parser.add_argument("--model", default=os.environ.get("LM_STUDIO_VISION_MODEL", env.get("LM_STUDIO_VISION_MODEL")))
    parser.add_argument("--image-dir", type=Path, default=Path(".cache/card-images"))
    parser.add_argument("--prompt-dir", type=Path, default=Path(".cache/card-image-prompts"))
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/card-image-audits"))
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    if not args.model:
        parser.error("Set LM_STUDIO_VISION_MODEL or --model to an image-capable model")
    if args.limit < 0:
        parser.error("--limit must be nonnegative")
    audit(prepare(), args.image_dir, args.prompt_dir, args.output_dir,
          url=args.lm_url, model=args.model,
          token=os.environ.get("LM_STUDIO_BEARER_TOKEN", env.get("LM_STUDIO_BEARER_TOKEN", "")),
          limit=args.limit)


if __name__ == "__main__":
    main()
