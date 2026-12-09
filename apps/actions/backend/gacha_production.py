"""Run rarity drafting, image prompt creation, and image generation."""

import argparse
import os
from pathlib import Path

from PIL import Image

from backend import card_image_prompts
from backend import catalog_classify
from backend.card_images import configured_workflow, generate as generate_images, load_cards, load_workflow
from backend.catalog_source import prepare
from backend.collector import load_env_file
from backend.comfy_client import ComfyClient


def convert_to_webp(image_dir: Path, output_dir: Path, task_ids: set[str]) -> None:
    """Write upload-ready WebP copies while retaining the original PNG files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for task_id in sorted(task_ids):
        source = image_dir / f"{task_id}.png"
        destination = output_dir / f"{task_id}.webp"
        temporary = output_dir / f"{task_id}.webp.tmp"
        try:
            with Image.open(source) as image:
                image.save(temporary, format="WEBP", quality=90, method=6)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def run(sources: list[dict], *, lm_url: str, lm_model: str,
        comfyui_url: str, image_model: str, workflow: dict, positive_node: str,
        negative_node: str,
        seed_node: str, output_node: str, size_node: str, step_node: str,
        style: str, image_version: str,
        size: str, step: int | None,
        work_dir: Path, lm_workers: int = 4,
        lm_token: str = "", comfyui_token: str = "",
        prompt_model_overrides: dict[str, str] | None = None) -> dict:
    selected_ids = {source["task_id"] for source in sources}
    if not selected_ids:
        raise ValueError("No source tasks selected")
    work_dir.mkdir(parents=True, exist_ok=True)
    classifications = work_dir / "catalog-classifications"
    prompts = work_dir / "card-image-prompts"
    prompt_file = work_dir / "generated-image-prompts.json"
    images = work_dir / f"card-images-comfyui-{image_version}"
    webp_images = work_dir / f"card-images-webp-{image_version}"

    with ComfyClient(comfyui_url, comfyui_token) as client:
        client.check()

    print("1/3 レア度候補を生成", flush=True)
    catalog_classify.run(sources, classifications, url=lm_url, model=lm_model,
                         token=lm_token, workers=lm_workers)

    print("2/3 画像用プロンプトを生成", flush=True)
    failed_prompt_ids = card_image_prompts.generate(
        sources, prompts, url=lm_url, model=lm_model,
        style=style, token=lm_token, workers=lm_workers,
        model_overrides=prompt_model_overrides) or set()
    selected_ids -= failed_prompt_ids
    ready_sources = [source for source in sources if source["task_id"] in selected_ids]
    if not ready_sources:
        result = {"image_count": 0, "failed_prompt_task_ids": sorted(failed_prompt_ids)}
        print(f"画像用プロンプトは全件失敗。失敗 {len(failed_prompt_ids)} 件。", flush=True)
        return result
    card_image_prompts.export_drafts(ready_sources, prompts, prompt_file, style, selected_ids)

    print("3/3 ComfyUI で画像を生成", flush=True)
    with ComfyClient(comfyui_url, comfyui_token) as client:
        generate_images(load_cards(prompt_file), client, version=image_version,
                        template=workflow, model_id=image_model, size=size, step=step,
                        positive_node=positive_node, negative_node=negative_node,
                        seed_node=seed_node,
                        output_node=output_node, size_node=size_node, step_node=step_node,
                        output_dir=images)

    convert_to_webp(images, webp_images, selected_ids)

    result = {"image_count": len(ready_sources),
              "failed_prompt_task_ids": sorted(failed_prompt_ids)}
    print(f"完了: {result['image_count']} 枚。プロンプト失敗 {len(failed_prompt_ids)} 件。", flush=True)
    return result


def main():
    env = load_env_file()
    def setting(key: str, default=None):
        return os.environ.get(key, env.get(key, default))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="Process first N cards for a trial; 0 means all")
    parser.add_argument("--task-id", help="Process one task for a trial")
    parser.add_argument("--work-dir", type=Path, default=Path(".cache/gacha-production"))
    parser.add_argument("--style-file", type=Path, default=card_image_prompts.STYLE_FILE)
    parser.add_argument("--image-version", default="v2")
    parser.add_argument("--workflow", type=Path, default=Path(setting("COMFYUI_WORKFLOW", "data/comfy-workflow-api.json")))
    parser.add_argument("--positive-node", default=setting("COMFYUI_POSITIVE_NODE"))
    parser.add_argument("--negative-node", default=setting("COMFYUI_NEGATIVE_NODE", "7"))
    parser.add_argument("--seed-node", default=setting("COMFYUI_SEED_NODE"))
    parser.add_argument("--output-node", default=setting("COMFYUI_OUTPUT_NODE"))
    parser.add_argument("--size-node", default=setting("COMFYUI_SIZE_NODE", ""))
    parser.add_argument("--step-node", default=setting("COMFYUI_STEP_NODE", ""))
    parser.add_argument("--size", default="1024x1024")
    parser.add_argument("--step", type=int, default=28)
    parser.add_argument("--lm-workers", type=int, default=4,
                        help="Concurrent LM Studio requests per stage (1-4)")
    args = parser.parse_args()
    if args.limit < 0 or not 1 <= args.lm_workers <= 4:
        parser.error("--limit must be nonnegative and --lm-workers between 1 and 4")
    config = {"LM_STUDIO_MODEL": setting("LM_STUDIO_MODEL"),
              "COMFYUI_URL": setting("COMFYUI_URL"), "COMFYUI_MODEL": setting("COMFYUI_MODEL"),
              "COMFYUI_WORKFLOW": args.workflow, "COMFYUI_POSITIVE_NODE": args.positive_node,
              "COMFYUI_NEGATIVE_NODE": args.negative_node,
              "COMFYUI_SEED_NODE": args.seed_node, "COMFYUI_OUTPUT_NODE": args.output_node,
              "COMFYUI_SIZE_NODE": args.size_node, "COMFYUI_STEP_NODE": args.step_node}
    missing = [key for key, value in config.items() if not value]
    if missing:
        parser.error("Set these values in apps/actions/.env: " + ", ".join(missing))
    try:
        workflow = load_workflow(args.workflow)
        configured_workflow(workflow, positive_node=args.positive_node,
            negative_node=args.negative_node, negative_prompt="test",
            seed_node=args.seed_node, output_node=args.output_node,
            size_node=args.size_node, step_node=args.step_node,
            prompt="test", seed=1, size=args.size, step=args.step)
    except ValueError as exc:
        parser.error(str(exc))
    style = args.style_file.read_text(encoding="utf-8").strip()
    if not style:
        parser.error("Style file must not be empty")
    try:
        prompt_model_overrides = card_image_prompts.parse_model_overrides(
            setting("LM_STUDIO_PROMPT_MODEL_OVERRIDES", ""))
    except ValueError as exc:
        parser.error(str(exc))
    sources = prepare()
    if args.task_id:
        sources = [source for source in sources if source["task_id"] == args.task_id]
        if not sources:
            parser.error("Unknown --task-id")
    elif args.limit:
        sources = sources[:args.limit]
    run(sources, lm_url=setting("LM_STUDIO_URL", "http://127.0.0.1:1234/v1"),
        lm_model=config["LM_STUDIO_MODEL"],
        comfyui_url=config["COMFYUI_URL"], image_model=config["COMFYUI_MODEL"],
        workflow=workflow, positive_node=args.positive_node,
        negative_node=args.negative_node, seed_node=args.seed_node,
        output_node=args.output_node, size_node=args.size_node, step_node=args.step_node,
        style=style, image_version=args.image_version, size=args.size, step=args.step,
        work_dir=args.work_dir,
        lm_workers=args.lm_workers,
        lm_token=setting("LM_STUDIO_BEARER_TOKEN", ""), comfyui_token=setting("COMFYUI_TOKEN", ""),
        prompt_model_overrides=prompt_model_overrides)


if __name__ == "__main__":
    main()
