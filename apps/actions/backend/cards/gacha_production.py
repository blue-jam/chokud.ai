"""Generate Takahashi cards for an inclusive AtCoder contest date range."""

import argparse
import fcntl
import json
import os
from pathlib import Path

from PIL import Image

from backend.cards.images import card_image_prompts
from backend.cards.rarity import catalog_classify
from backend.cards.images.card_images import configured_workflow, generate as generate_images, load_cards, load_workflow
from backend.cards.catalog_source import prepare_one
from backend.cards.rarity.catalog_constants import DEBUT
from backend.cards.rarity.rarity_decisions import apply_decision, load_decisions
from backend.catalog import DATA, TASK_ID, image_url, read_catalog
from backend.cards import collector
from backend.cards.images.comfy_client import ComfyClient, ComfyError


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
        prompt_model_overrides: dict[str, str] | None = None) -> tuple[set[str], set[str]]:
    selected_ids = {source["task_id"] for source in sources}
    if not selected_ids:
        raise ValueError("No source tasks selected")
    work_dir.mkdir(parents=True, exist_ok=True)
    classifications = work_dir / "catalog-classifications"
    prompts = work_dir / "card-image-prompts"
    prompt_file = work_dir / "generated-image-prompts.json"
    images = work_dir / f"card-images-comfyui-{image_version}"
    webp_images = work_dir / f"card-images-webp-{image_version}"

    print("1/3 レア度候補を生成", flush=True)
    failed_classifications = catalog_classify.run(sources, classifications, url=lm_url, model=lm_model,
                                                 token=lm_token, workers=lm_workers)
    selected_ids -= failed_classifications
    sources = [source for source in sources if source["task_id"] in selected_ids]

    print("2/3 画像用プロンプトを生成", flush=True)
    failed_prompt_ids = card_image_prompts.generate(
        sources, prompts, url=lm_url, model=lm_model,
        style=style, token=lm_token, workers=lm_workers,
        model_overrides=prompt_model_overrides) or set()
    selected_ids -= failed_prompt_ids
    ready_sources = [source for source in sources if source["task_id"] in selected_ids]
    successful = set()
    failed_images = set()
    if ready_sources:
        card_image_prompts.export_drafts(ready_sources, prompts, prompt_file, style, selected_ids)
        print("3/3 ComfyUI で画像を生成", flush=True)
        with ComfyClient(comfyui_url, comfyui_token) as client:
            for card in load_cards(prompt_file):
                task_id = card["task_id"]
                try:
                    generate_images([card], client, version=image_version, template=workflow,
                                    model_id=image_model, size=size, step=step,
                                    positive_node=positive_node, negative_node=negative_node,
                                    seed_node=seed_node, output_node=output_node,
                                    size_node=size_node, step_node=step_node, output_dir=images)
                    convert_to_webp(images, webp_images, {task_id})
                except (ComfyError, OSError, ValueError, KeyError) as exc:
                    failed_images.add(task_id)
                    print(f"{task_id}: 画像生成に失敗 ({exc})", flush=True)
                else:
                    successful.add(task_id)
    return successful, failed_classifications | failed_prompt_ids | failed_images


def produce(args, *, work_dir: Path, lm_url: str, lm_model: str, lm_token: str,
            math_model: str | None, image_settings: dict) -> int:
    published = {row["task_id"]: row for row in read_catalog(DATA.read_bytes())}
    summary_file = work_dir / "summaries.json"
    failed_summaries = collector.run(args.start, args.end, lm_url, lm_model, 5, args.max_pages,
                                     lm_token, math_model, data_path=summary_file, skip_ids=set(published))
    summaries = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.exists() else []
    summaries = {row["task_id"]: row for row in summaries if row["task_id"] not in published and not row.get("no_context")
                 and args.start.isoformat() <= row["contest_date"] <= args.end.isoformat()
                 and row.get("summary_prompt_sha256") == collector.SUMMARY_PROMPT_SHA256}

    sources = []
    failures = set()
    for task_id, row in summaries.items():
        try:
            sources.append(prepare_one(row))
        except (OSError, ValueError) as exc:
            failures.add(task_id)
            print(f"{task_id}: 全文の準備に失敗 ({exc})", flush=True)

    successful = set()
    if sources:
        decisions = load_decisions(sources, allow_unknown=True)
        successful, failed_cards = run(sources, lm_url=lm_url, lm_model=lm_model,
                                       lm_token=lm_token, work_dir=work_dir, **image_settings)
        failures.update(failed_cards)
        for task_id in successful:
            path = work_dir / "catalog-classifications" / f"{task_id}.json"
            classification = apply_decision(json.loads(path.read_text(encoding="utf-8")), decisions.get(task_id))
            rarity = classification.pop("rarity")
            classification.pop("task_id")
            if task_id in DEBUT:
                rarity = "ssr"
                classification["debut_category"], classification["debut_contest_id"] = DEBUT[task_id]
            published[task_id] = {
                **summaries[task_id], "rarity": rarity,
                "image_url": image_url(task_id, image_settings["image_version"]),
                "rarity_details": classification,
            }
        if successful:
            collector.write_rows(DATA, published.values())
            print(f"画像の出力先: {work_dir / ('card-images-webp-' + image_settings['image_version'])}", flush=True)
    print(f"カード追加 {len(successful)} 件、要約・取得失敗 {failed_summaries} 件、画像・分類等の失敗 {len(failures)} 件", flush=True)
    if failures:
        print("再試行対象: " + ", ".join(sorted(failures)), flush=True)
    return int(bool(failed_summaries or failures))


def main():
    env = collector.load_env_file()
    def setting(key: str, default=None):
        return os.environ.get(key, env.get(key, default))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=collector.parse_date, required=True, help="Inclusive YYYY-MM-DD (JST)")
    parser.add_argument("--end", type=collector.parse_date, required=True, help="Inclusive YYYY-MM-DD (JST)")
    parser.add_argument("--max-pages", type=int, help="Optional archive page limit for a trial run")
    parser.add_argument("--work-dir", type=Path, default=Path(".cache/cards"))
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
    if args.start > args.end or (args.max_pages is not None and args.max_pages < 1):
        parser.error("Invalid date range or archive page limit")
    if not TASK_ID.fullmatch(args.image_version) or not 1 <= args.lm_workers <= 4:
        parser.error("Invalid image version or LM worker count")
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
    lock_path = collector.CACHE.parent / "card-production.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "カード生成はすでに実行中です。完了後に再実行してください。\n")
        return produce(
            args, work_dir=args.work_dir, lm_url=setting("LM_STUDIO_URL", "http://127.0.0.1:1234/v1"),
            lm_model=config["LM_STUDIO_MODEL"], lm_token=setting("LM_STUDIO_BEARER_TOKEN", ""),
            math_model=setting("LM_STUDIO_MATH_MODEL"),
            image_settings={
                "comfyui_url": config["COMFYUI_URL"], "image_model": config["COMFYUI_MODEL"],
                "workflow": workflow, "positive_node": args.positive_node,
                "negative_node": args.negative_node, "seed_node": args.seed_node,
                "output_node": args.output_node, "size_node": args.size_node, "step_node": args.step_node,
                "style": style, "image_version": args.image_version, "size": args.size, "step": args.step,
                "lm_workers": args.lm_workers, "comfyui_token": setting("COMFYUI_TOKEN", ""),
                "prompt_model_overrides": prompt_model_overrides,
            },
        )


if __name__ == "__main__":
    raise SystemExit(main())
