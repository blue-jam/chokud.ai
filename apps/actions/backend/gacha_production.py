"""Run rarity drafting, image generation, LLM inspection, and review selection."""

import argparse
import json
import os
from pathlib import Path

from backend import card_image_audit, card_image_prompts, card_image_review
from backend import catalog_classify, catalog_generate
from backend.card_images import generate as generate_images, load_cards
from backend.catalog_source import prepare
from backend.collector import load_env_file
from backend.localai_client import LocalAIClient


def run(sources: list[dict], *, lm_url: str, lm_model: str, vision_model: str,
        localai_url: str, image_model: str, style: str, image_version: str,
        size: str, step: int | None, sample_size: int, seed: int,
        work_dir: Path, verify_model: str | None = None, lm_workers: int = 4,
        lm_token: str = "", localai_token: str = "") -> dict:
    selected_ids = {source["task_id"] for source in sources}
    if not selected_ids:
        raise ValueError("No source tasks selected")
    work_dir.mkdir(parents=True, exist_ok=True)
    classifications = work_dir / "catalog-classifications"
    rarities = work_dir / "catalog-rarities"
    prompts = work_dir / "card-image-prompts"
    prompt_file = work_dir / "generated-image-prompts.json"
    images = work_dir / "card-images"
    audits = work_dir / "card-image-audits"

    with LocalAIClient(localai_url, localai_token) as client:
        client.check()

    print("1/5 レア度候補を生成", flush=True)
    catalog_classify.run(sources, classifications, url=lm_url, model=lm_model,
                         token=lm_token, workers=lm_workers)
    catalog_generate.run(sources, rarities, url=lm_url, model=verify_model or lm_model,
                         token=lm_token, classifications_dir=classifications,
                         classification_model=lm_model, workers=lm_workers)

    print("2/5 画像用プロンプトを生成", flush=True)
    card_image_prompts.generate(sources, prompts, url=lm_url, model=lm_model,
                                style=style, token=lm_token, workers=lm_workers)
    card_image_prompts.export_drafts(sources, prompts, prompt_file, style, selected_ids)

    print("3/5 LocalAI で画像を生成", flush=True)
    with LocalAIClient(localai_url, localai_token) as client:
        generate_images(load_cards(prompt_file), client, version=image_version,
                        model_id=image_model, size=size, step=step, output_dir=images)

    print("4/5 画像を LLM で検査", flush=True)
    card_image_audit.audit(sources, images, prompts, audits, url=lm_url,
                           model=vision_model, token=lm_token, workers=lm_workers)

    print("5/5 人手確認の対象を選択", flush=True)
    rarities_by_id = {}
    rarity_flags = []
    for source in sources:
        candidate = json.loads((rarities / f"{source['task_id']}.json").read_text(encoding="utf-8"))
        rarities_by_id[source["task_id"]] = candidate["rarity"]
        if candidate.get("llm_flagged") or candidate.get("classification_disagreed"):
            rarity_flags.append(source["task_id"])
    plan = card_image_review.review_plan(images, audits, sample_size=sample_size, seed=seed,
                                         rarities=rarities_by_id, task_ids=selected_ids)
    plan["rarity_flagged_task_ids"] = sorted(rarity_flags)
    plan["rarity_check_task_ids"] = sorted(set(rarity_flags) | set(plan["sampled_task_ids"]))
    plan_path = work_dir / "check-plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"完了: {plan['image_count']} 枚。画像検出 {len(plan['flagged_task_ids'])} 件、"
          f"レア度要確認 {len(rarity_flags)} 件、抜き取り {len(plan['sampled_task_ids'])} 件。"
          f"確認対象: {plan_path}", flush=True)
    return plan


def main():
    env = load_env_file()
    def setting(key: str, default=None):
        return os.environ.get(key, env.get(key, default))

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="Process first N cards for a trial; 0 means all")
    parser.add_argument("--task-id", help="Process one task for a trial")
    parser.add_argument("--work-dir", type=Path, default=Path(".cache/gacha-production"))
    parser.add_argument("--style-file", type=Path, default=card_image_prompts.STYLE_FILE)
    parser.add_argument("--image-version", default="v1")
    parser.add_argument("--size", default="512x512")
    parser.add_argument("--step", type=int, default=30)
    parser.add_argument("--sample-size", type=int, default=20)
    parser.add_argument("--lm-workers", type=int, default=4,
                        help="Concurrent LM Studio requests per stage (1-4)")
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    if args.limit < 0 or args.sample_size < 1 or not 1 <= args.lm_workers <= 4:
        parser.error("--limit must be nonnegative, --sample-size positive, and --lm-workers between 1 and 4")
    config = {"LM_STUDIO_MODEL": setting("LM_STUDIO_MODEL"),
              "LM_STUDIO_VISION_MODEL": setting("LM_STUDIO_VISION_MODEL"),
              "LOCALAI_URL": setting("LOCALAI_URL"), "LOCALAI_MODEL": setting("LOCALAI_MODEL")}
    missing = [key for key, value in config.items() if not value]
    if missing:
        parser.error("Set these values in apps/actions/.env: " + ", ".join(missing))
    style = args.style_file.read_text(encoding="utf-8").strip()
    if not style:
        parser.error("Style file must not be empty")
    sources = prepare()
    if args.task_id:
        sources = [source for source in sources if source["task_id"] == args.task_id]
        if not sources:
            parser.error("Unknown --task-id")
    elif args.limit:
        sources = sources[:args.limit]
    run(sources, lm_url=setting("LM_STUDIO_URL", "http://127.0.0.1:1234/v1"),
        lm_model=config["LM_STUDIO_MODEL"], vision_model=config["LM_STUDIO_VISION_MODEL"],
        verify_model=setting("LM_STUDIO_VERIFY_MODEL", config["LM_STUDIO_MODEL"]),
        localai_url=config["LOCALAI_URL"], image_model=config["LOCALAI_MODEL"],
        style=style, image_version=args.image_version, size=args.size, step=args.step,
        sample_size=args.sample_size, seed=args.seed, work_dir=args.work_dir,
        lm_workers=args.lm_workers,
        lm_token=setting("LM_STUDIO_BEARER_TOKEN", ""), localai_token=setting("LOCALAI_TOKEN", ""))


if __name__ == "__main__":
    main()
