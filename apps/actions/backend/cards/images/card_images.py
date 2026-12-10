"""Generate private card art with a ComfyUI API workflow.

Input JSON is an array of {task_id, prompt, negative_prompt} objects.
"""

import argparse
import copy
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re

from PIL import Image

from backend.cards.images.comfy_client import ComfyClient, ComfyJobFailed
from backend.cards.collector import load_env_file
from backend.catalog import TASK_ID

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
        if not isinstance(card.get("negative_prompt"), str) or not card["negative_prompt"].strip():
            raise ValueError(f"Missing negative image prompt: {task_id}")
        seen.add(task_id)
    return cards


def load_workflow(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"ComfyUI workflow file not found: {path}. Export an API-format workflow or use data/comfy-workflow-api.json")
    try:
        workflow = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid ComfyUI workflow JSON: {path}: {exc}") from exc
    if not isinstance(workflow, dict) or not workflow:
        raise ValueError(f"ComfyUI workflow must be a nonempty API-format JSON object: {path}")
    return workflow


def configured_workflow(template: dict, *, positive_node: str, negative_node: str,
                        seed_node: str, output_node: str, prompt: str,
                        negative_prompt: str, seed: int, size: str,
                        step: int | None, size_node: str = "", step_node: str = "") -> dict:
    workflow = copy.deepcopy(template)
    for node_id, field, value in ((positive_node, "text", prompt),
                                  (negative_node, "text", negative_prompt),
                                  (seed_node, "seed", seed)):
        node = workflow.get(node_id)
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or field not in node["inputs"]:
            raise ValueError(f"Workflow node {node_id} needs an inputs.{field} field")
        node["inputs"][field] = value
    if output_node not in workflow or workflow[output_node].get("class_type") != "SaveImage":
        raise ValueError(f"Workflow output node {output_node} must be SaveImage")
    if size_node:
        width, height = (int(value) for value in size.split("x"))
        for field, value in (("width", width), ("height", height)):
            if field not in workflow.get(size_node, {}).get("inputs", {}):
                raise ValueError(f"Workflow node {size_node} needs an inputs.{field} field")
            workflow[size_node]["inputs"][field] = value
    if step_node and step is not None:
        if "steps" not in workflow.get(step_node, {}).get("inputs", {}):
            raise ValueError(f"Workflow node {step_node} needs an inputs.steps field")
        workflow[step_node]["inputs"]["steps"] = step
    return workflow


def generate(cards: list[dict], client: ComfyClient, *, template: dict, version: str,
             model_id: str, size: str, output_dir: Path, positive_node: str,
             negative_node: str, seed_node: str, output_node: str,
             size_node: str = "", step_node: str = "",
             step: int | None = None, timeout: float = 1800) -> list[dict]:
    if not TASK_ID.fullmatch(version):
        raise ValueError("Invalid image version")
    if not model_id.strip():
        raise ValueError("Model ID is required for reproducibility")
    if not SIZE.fullmatch(size):
        raise ValueError("Invalid image size; use WIDTHxHEIGHT")
    if step is not None and step < 1:
        raise ValueError("Step must be positive")
    if not isinstance(template, dict) or not template:
        raise ValueError("Workflow must be an API-format JSON object")
    configured_workflow(template, positive_node=positive_node, negative_node=negative_node,
                        seed_node=seed_node, output_node=output_node,
                        prompt="test", negative_prompt="test", seed=1, size=size,
                        step=step, size_node=size_node, step_node=step_node)
    workflow_sha = hashlib.sha256(json.dumps(template, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    settings = {"backend": "comfyui", "model_id": model_id, "size": size, "step": step,
                "workflow_sha256": workflow_sha, "positive_node": positive_node,
                "negative_node": negative_node,
                "seed_node": seed_node, "output_node": output_node,
                "size_node": size_node, "step_node": step_node}
    output_dir.mkdir(parents=True, exist_ok=True)
    settings_sha = hashlib.sha256(json.dumps(settings, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    records = []
    for card in cards:
        task_id = card["task_id"]
        destination = output_dir / f"{task_id}.png"
        record_path = output_dir / f"{task_id}.json"
        seed = seed_for(version, task_id)
        prompt_sha = hashlib.sha256(card["prompt"].encode()).hexdigest()
        negative_prompt_sha = hashlib.sha256(card["negative_prompt"].encode()).hexdigest()
        old = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else {}
        if destination.exists() and old.get("status") != "pending":
            if ((old.get("settings_sha256"), old.get("prompt_sha256"),
                 old.get("negative_prompt_sha256"), old.get("seed"))
                    == (settings_sha, prompt_sha, negative_prompt_sha, seed)
                    and old.get("sha256") == hashlib.sha256(destination.read_bytes()).hexdigest()):
                if "review_status" in old:
                    del old["review_status"]
                    record_path.write_text(json.dumps(old, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                records.append(old)
                continue
            raise ValueError(f"Existing output differs from current settings: {task_id}; use a new image version")
        if old:
            pending = old
            if (pending.get("status"), pending.get("settings_sha256"),
                    pending.get("prompt_sha256"), pending.get("negative_prompt_sha256"),
                    pending.get("seed")) != ("pending", settings_sha, prompt_sha,
                                            negative_prompt_sha, seed):
                raise ValueError(f"Existing pending job differs from current settings: {task_id}")
            prompt_id = pending["prompt_id"]
        else:
            workflow = configured_workflow(template, positive_node=positive_node,
                negative_node=negative_node, seed_node=seed_node, output_node=output_node,
                prompt=card["prompt"], negative_prompt=card["negative_prompt"],
                seed=seed, size=size, step=step, size_node=size_node, step_node=step_node)
            prompt_id = client.submit(workflow)
            pending = {"task_id": task_id, "status": "pending", "prompt_id": prompt_id,
                       "settings_sha256": settings_sha, "prompt_sha256": prompt_sha,
                       "negative_prompt_sha256": negative_prompt_sha, "seed": seed}
            write_record(record_path, pending)
        try:
            history = client.result(prompt_id, timeout=timeout)
            images = history.get("outputs", {}).get(output_node, {}).get("images", [])
            if len(images) != 1:
                raise ComfyJobFailed(f"Expected one image from output node {output_node}, got {len(images)}")
            raw = client.download(images[0])
            try:
                with Image.open(BytesIO(raw)) as image:
                    if image.format != "PNG":
                        raise ValueError("Expected PNG output")
                    image.verify()
            except (OSError, ValueError, SyntaxError) as exc:
                raise ComfyJobFailed(f"Invalid PNG output for {task_id}") from exc
        except ComfyJobFailed:
            if destination.exists():
                destination.unlink()
            record_path.unlink(missing_ok=True)
            raise
        record = {"task_id": task_id, "image_version": version, **settings,
                  "seed": seed, "prompt_id": prompt_id, "settings_sha256": settings_sha,
                  "prompt_sha256": prompt_sha, "negative_prompt_sha256": negative_prompt_sha,
                  "sha256": hashlib.sha256(raw).hexdigest()}
        temp = destination.with_suffix(".png.tmp")
        temp.write_bytes(raw)
        temp.replace(destination)
        write_record(record_path, record)
        records.append(record)
        print(f"{task_id}: generated", flush=True)
    return records


def write_record(path: Path, record: dict) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--image-version", required=True)
    parser.add_argument("--comfyui-url", default=os.environ.get("COMFYUI_URL", env.get("COMFYUI_URL")))
    parser.add_argument("--workflow", type=Path, required=True)
    parser.add_argument("--model-id", default=os.environ.get("COMFYUI_MODEL", env.get("COMFYUI_MODEL")))
    parser.add_argument("--positive-node", required=True)
    parser.add_argument("--negative-node", required=True)
    parser.add_argument("--seed-node", required=True)
    parser.add_argument("--output-node", required=True)
    parser.add_argument("--size-node", required=True)
    parser.add_argument("--step-node", required=True)
    parser.add_argument("--size", default="1024x1024")
    parser.add_argument("--step", type=int, default=28)
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/card-images-comfyui"))
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    if not args.comfyui_url:
        parser.error("Set COMFYUI_URL in apps/actions/.env or pass --comfyui-url")
    if not args.model_id:
        parser.error("Set COMFYUI_MODEL in apps/actions/.env or pass --model-id")
    try:
        cards = load_cards(args.cards)
    except FileNotFoundError as exc:
        parser.error(str(exc))
    try:
        template = load_workflow(args.workflow)
    except ValueError as exc:
        parser.error(str(exc))
    token = os.environ.get("COMFYUI_TOKEN", env.get("COMFYUI_TOKEN", ""))
    with ComfyClient(args.comfyui_url, token) as client:
        client.check()
        generate(cards, client, template=template, version=args.image_version,
                 model_id=args.model_id, size=args.size, step=args.step,
                 positive_node=args.positive_node, negative_node=args.negative_node,
                 seed_node=args.seed_node,
                 output_node=args.output_node, size_node=args.size_node,
                 step_node=args.step_node, output_dir=args.output_dir, timeout=args.timeout)


if __name__ == "__main__":
    main()
