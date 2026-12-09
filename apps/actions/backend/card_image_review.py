"""Choose every flagged image and a reproducible random sample for spot checks."""

import argparse
import json
from pathlib import Path
import random
import re


def contest_type(task_id: str) -> str:
    match = re.match(r"(abc|arc|agc|ahc)[0-9]+_", task_id)
    return match.group(1) if match else "other"


def review_plan(image_dir: Path, audit_dir: Path, *, sample_size: int = 20,
                seed: int = 20261209, rarities: dict[str, str] | None = None,
                task_ids: set[str] | None = None) -> dict:
    if sample_size < 1:
        raise ValueError("Sample size must be positive")
    image_ids = {path.stem for path in image_dir.glob("*.png")}
    audit_ids = {path.stem for path in audit_dir.glob("*.json")}
    if task_ids is not None:
        image_ids &= task_ids
        audit_ids &= task_ids
    required = task_ids if task_ids is not None else image_ids
    if not image_ids or image_ids != required or audit_ids != required:
        raise ValueError(f"Every selected image needs an audit: missing_images={sorted(required - image_ids)[:5]}, missing_audits={sorted(required - audit_ids)[:5]}, extra={sorted(audit_ids - image_ids)[:5]}")
    flagged, passed = [], []
    for task_id in sorted(image_ids):
        result = json.loads((audit_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        if result.get("task_id") != task_id or result.get("status") not in {"pass", "flagged"}:
            raise ValueError(f"Invalid audit result: {task_id}")
        (flagged if result["status"] == "flagged" else passed).append(task_id)
    rng = random.Random(seed)
    selected = []
    if rarities:
        groups: dict[tuple[str, str], list[str]] = {}
        for task_id in passed:
            groups.setdefault((rarities.get(task_id, "unknown"), contest_type(task_id)), []).append(task_id)
        keys = sorted(groups)
        rng.shuffle(keys)
        for key in keys[:sample_size]:
            selected.append(rng.choice(groups[key]))
    remaining = sorted(set(passed) - set(selected))
    selected.extend(rng.sample(remaining, min(sample_size - len(selected), len(remaining))))
    selected.sort()
    return {"seed": seed, "sample_size": sample_size, "image_count": len(image_ids),
            "flagged_task_ids": flagged, "sampled_task_ids": selected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-dir", type=Path, default=Path(".cache/card-images"))
    parser.add_argument("--audit-dir", type=Path, default=Path(".cache/card-image-audits"))
    parser.add_argument("--output", type=Path, default=Path(".cache/card-image-check-plan.json"))
    parser.add_argument("--sample-size", type=int, default=20)
    parser.add_argument("--seed", type=int, default=20261209)
    args = parser.parse_args()
    plan = review_plan(args.image_dir, args.audit_dir, sample_size=args.sample_size, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Check {len(plan['flagged_task_ids'])} flagged and {len(plan['sampled_task_ids'])} sampled images: {args.output}")


if __name__ == "__main__":
    main()
