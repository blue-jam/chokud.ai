"""Generate private card art with LocalAI.

Input JSON is an array of {task_id, prompt} objects.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from backend.localai_client import LocalAIClient
from backend.collector import load_env_file

TASK_ID = re.compile(r"[A-Za-z0-9_\-]+\Z")
SIZE = re.compile(r"[1-9][0-9]*x[1-9][0-9]*\Z")


def seed_for(version: str, task_id: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{version}\0{task_id}".encode()).digest()[:4], "big")


def load_cards(path: Path) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Image prompt file not found: {path}. Generate and export a JSON array of "
            "{task_id, prompt} entries before running card_images "
            "(see docs/gacha-production.md)."
        )
    cards = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cards, list):
        raise ValueError("Card prompts must be a JSON array")
    if not cards:
        raise ValueError("Card prompts must contain at least one card")
    seen = set()
    for card in cards:
        if not isinstance(card, dict):
            raise ValueError("Invalid card prompt")
        task_id = card.get("task_id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id) or task_id in seen:
            raise ValueError(f"Invalid or duplicate task_id: {task_id}")
        if not isinstance(card.get("prompt"), str) or not card["prompt"].strip():
            raise ValueError(f"Missing image prompt: {task_id}")
        seen.add(task_id)
    return cards


def generate(cards: list[dict], client: LocalAIClient, *, version: str, model_id: str,
             size: str, output_dir: Path, step: int | None = None,
             negative_prompt: str = "") -> list[dict]:
    if not TASK_ID.fullmatch(version):
        raise ValueError("Invalid image version")
    if not model_id.strip():
        raise ValueError("Model ID is required for reproducibility")
    if not SIZE.fullmatch(size):
        raise ValueError("Invalid image size; use WIDTHxHEIGHT")
    if step is not None and step < 1:
        raise ValueError("Step must be positive")
    settings = {"model_id": model_id, "size": size, "step": step,
                "negative_prompt": negative_prompt}
    output_dir.mkdir(parents=True, exist_ok=True)
    settings_sha = hashlib.sha256(json.dumps(settings, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    records = []
    for card in cards:
        task_id = card["task_id"]
        destination = output_dir / f"{task_id}.png"
        record_path = output_dir / f"{task_id}.json"
        seed = seed_for(version, task_id)
        prompt_sha = hashlib.sha256(card["prompt"].encode()).hexdigest()
        if destination.exists() and record_path.exists():
            old = json.loads(record_path.read_text(encoding="utf-8"))
            if ((old.get("settings_sha256"), old.get("prompt_sha256"), old.get("seed"))
                    == (settings_sha, prompt_sha, seed)
                    and old.get("sha256") == hashlib.sha256(destination.read_bytes()).hexdigest()):
                if "review_status" in old:
                    del old["review_status"]
                    record_path.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                records.append(old)
                continue
            raise ValueError(f"Existing output differs from current settings: {task_id}; use a new image version")
        if destination.exists() or record_path.exists():
            raise ValueError(f"Incomplete existing output: {task_id}; inspect it before retrying")
        raw = client.generate(model=model_id, prompt=card["prompt"], seed=seed,
                              size=size, step=step, negative_prompt=negative_prompt)
        record = {"task_id": task_id, "image_version": version, **settings,
                  "seed": seed, "settings_sha256": settings_sha,
                  "prompt_sha256": prompt_sha, "sha256": hashlib.sha256(raw).hexdigest()}
        temp = destination.with_suffix(".png.tmp")
        temp.write_bytes(raw)
        temp.replace(destination)
        record_temp = record_path.with_suffix(".json.tmp")
        record_temp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        record_temp.replace(record_path)
        records.append(record)
        print(f"{task_id}: generated", flush=True)
    return records


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--image-version", required=True)
    parser.add_argument("--localai-url", default=os.environ.get("LOCALAI_URL", env.get("LOCALAI_URL")))
    parser.add_argument("--model-id", default=os.environ.get("LOCALAI_MODEL", env.get("LOCALAI_MODEL")))
    parser.add_argument("--size", default="512x512")
    parser.add_argument("--step", type=int)
    parser.add_argument("--negative-prompt", default="")
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/card-images"))
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    if not args.localai_url:
        parser.error("Set LOCALAI_URL in apps/actions/.env or pass --localai-url")
    if not args.model_id:
        parser.error("Set LOCALAI_MODEL in apps/actions/.env or pass --model-id")
    try:
        cards = load_cards(args.cards)
    except FileNotFoundError as exc:
        parser.error(str(exc))
    token = os.environ.get("LOCALAI_TOKEN", env.get("LOCALAI_TOKEN", ""))
    with LocalAIClient(args.localai_url, token, timeout=args.timeout) as client:
        client.check()
        generate(cards, client, version=args.image_version, model_id=args.model_id,
                 size=args.size, step=args.step, negative_prompt=args.negative_prompt,
                 output_dir=args.output_dir)


if __name__ == "__main__":
    main()
