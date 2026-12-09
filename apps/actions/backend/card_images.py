"""Generate private, review-pending card art on a remote ComfyUI server.

Input JSON is an array of {task_id, prompt, review_status} objects. Only
approved prompts are sent. The exported ComfyUI API workflow is supplied by
the operator because model and node choices belong to the image version.
"""

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re

from backend.comfy_client import ComfyClient, ComfyError

TASK_ID = re.compile(r"[A-Za-z0-9_\-]+\Z")


def seed_for(version: str, task_id: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{version}\0{task_id}".encode()).digest()[:8], "big") % (2**63)


def load_cards(path: Path) -> list[dict]:
    cards = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(cards, list):
        raise ValueError("Card prompts must be a JSON array")
    seen = set()
    for card in cards:
        if not isinstance(card, dict):
            raise ValueError("Invalid card prompt")
        task_id = card.get("task_id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id) or task_id in seen:
            raise ValueError(f"Invalid or duplicate task_id: {task_id}")
        if not isinstance(card.get("prompt"), str) or not card["prompt"].strip():
            raise ValueError(f"Missing image prompt: {task_id}")
        if card.get("review_status") != "approved":
            raise ValueError(f"Image prompt needs human approval: {task_id}")
        seen.add(task_id)
    return cards


def configured_workflow(template: dict, positive_node: str, seed_node: str, prompt: str, seed: int) -> dict:
    workflow = copy.deepcopy(template)
    for node_id, field, value in ((positive_node, "text", prompt), (seed_node, "seed", seed)):
        node = workflow.get(node_id)
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or field not in node["inputs"]:
            raise ValueError(f"Workflow node {node_id} needs an inputs.{field} field")
        node["inputs"][field] = value
    return workflow


def generate(cards: list[dict], template: dict, client: ComfyClient, *, version: str,
             positive_node: str, seed_node: str, output_node: str, output_dir: Path,
             model_id: str, timeout: float = 1800) -> list[dict]:
    if not TASK_ID.fullmatch(version):
        raise ValueError("Invalid image version")
    if not model_id.strip():
        raise ValueError("Model ID is required for reproducibility")
    if not isinstance(template, dict) or not template:
        raise ValueError("Workflow must be an API-format JSON object")
    output_dir.mkdir(parents=True, exist_ok=True)
    workflow_sha = hashlib.sha256(json.dumps(template, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    records = []
    for card in cards:
        task_id = card["task_id"]
        destination = output_dir / f"{task_id}.png"
        record_path = output_dir / f"{task_id}.json"
        seed = seed_for(version, task_id)
        prompt_sha = hashlib.sha256(card["prompt"].encode()).hexdigest()
        if destination.exists() and record_path.exists():
            old = json.loads(record_path.read_text(encoding="utf-8"))
            if (old.get("workflow_sha256"), old.get("prompt_sha256"), old.get("model_id"), old.get("seed")) == (workflow_sha, prompt_sha, model_id, seed) and old.get("sha256") == hashlib.sha256(destination.read_bytes()).hexdigest():
                records.append(old)
                continue
            raise ValueError(f"Existing output differs from current settings: {task_id}; use a new image version")
        if destination.exists():
            raise ValueError(f"Incomplete existing output: {task_id}; inspect it before retrying")
        workflow = configured_workflow(template, positive_node, seed_node, card["prompt"], seed)
        if record_path.exists():
            pending = json.loads(record_path.read_text(encoding="utf-8"))
            if (pending.get("status"), pending.get("workflow_sha256"), pending.get("prompt_sha256"),
                    pending.get("model_id"), pending.get("seed")) != ("pending", workflow_sha, prompt_sha, model_id, seed):
                raise ValueError(f"Existing pending job differs from current settings: {task_id}")
            prompt_id = pending["prompt_id"]
        else:
            prompt_id = client.submit(workflow)
            pending = {"task_id": task_id, "status": "pending", "prompt_id": prompt_id,
                       "workflow_sha256": workflow_sha, "prompt_sha256": prompt_sha,
                       "model_id": model_id, "seed": seed}
            record_path.write_text(json.dumps(pending, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        history = client.result(prompt_id, timeout=timeout)
        images = history.get("outputs", {}).get(output_node, {}).get("images", [])
        if len(images) != 1:
            raise ComfyError(f"Expected one image from output node {output_node}, got {len(images)}")
        raw = client.download(images[0])
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ComfyError(f"Expected PNG output for {task_id}")
        record = {"task_id": task_id, "image_version": version, "model_id": model_id,
                  "seed": seed, "prompt_id": prompt_id, "workflow_sha256": workflow_sha,
                  "prompt_sha256": prompt_sha, "sha256": hashlib.sha256(raw).hexdigest(),
                  "review_status": "needs_review"}
        temp = destination.with_suffix(".png.tmp")
        temp.write_bytes(raw)
        temp.replace(destination)
        record_temp = record_path.with_suffix(".json.tmp")
        record_temp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        record_temp.replace(record_path)
        records.append(record)
        print(f"{task_id}: generated {prompt_id}", flush=True)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--workflow", type=Path, required=True)
    parser.add_argument("--image-version", required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--positive-node", required=True)
    parser.add_argument("--seed-node", required=True)
    parser.add_argument("--output-node", required=True)
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/card-images"))
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    url = os.environ.get("COMFYUI_URL", "")
    if not url:
        parser.error("COMFYUI_URL is required")
    cards = load_cards(args.cards)
    template = json.loads(args.workflow.read_text(encoding="utf-8"))
    configured_workflow(template, args.positive_node, args.seed_node, cards[0]["prompt"] if cards else "test", 1)
    if args.output_node not in template:
        parser.error("Output node is absent from workflow")
    with ComfyClient(url, os.environ.get("COMFYUI_TOKEN", "")) as client:
        client.check()
        generate(cards, template, client, version=args.image_version, model_id=args.model_id,
                 positive_node=args.positive_node, seed_node=args.seed_node,
                 output_node=args.output_node, output_dir=args.output_dir, timeout=args.timeout)


if __name__ == "__main__":
    main()
