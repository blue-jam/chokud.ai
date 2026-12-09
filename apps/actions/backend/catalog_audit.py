"""Check first-pass classification coverage and reviewed rarity corrections."""

import argparse
from collections import Counter
import json
from pathlib import Path

from backend.catalog_source import prepare
from backend.rarity_decisions import load_decisions


def audit(sources: list[dict], classifications_dir: Path) -> dict:
    expected = {source["task_id"]: source for source in sources}
    paths = list(classifications_dir.glob("*.json"))
    if {path.stem for path in paths} != set(expected) or len(paths) != len(expected):
        raise ValueError("Classification does not cover every source task exactly once")
    decisions = load_decisions(sources)
    counts = Counter()
    for task_id, source in expected.items():
        row = json.loads((classifications_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        if row.get("task_id") != task_id or row.get("statement_sha256") != source["statement_sha256"]:
            raise ValueError(f"Invalid classification: {task_id}")
        counts[decisions.get(task_id, row)["rarity"]] += 1
    return {"total": len(expected), "rarities": {key: counts[key] for key in ("normal", "rare", "sr", "ssr")},
            "reviewed_decisions": len(decisions)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classifications-dir", type=Path, default=Path(".cache/catalog-classifications-v2"))
    args = parser.parse_args()
    print(json.dumps(audit(prepare(), args.classifications_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
