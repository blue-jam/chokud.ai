"""Source-backed rarity decisions made during catalog review."""

import json
from pathlib import Path

DECISIONS = Path(__file__).resolve().parents[1] / "data" / "rarity-review-decisions.json"


def load_decisions(sources: list[dict], path: Path = DECISIONS, *, allow_unknown: bool = False) -> dict[str, dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    source_by_id = {source["task_id"]: source for source in sources}
    result = {}
    for row in rows:
        task_id = row.get("task_id")
        source = source_by_id.get(task_id)
        if source is None and allow_unknown:
            continue
        if (task_id in result or source is None or row.get("rarity") not in {"normal", "rare", "sr", "ssr"}
                or not isinstance(row.get("source_quote"), str) or not row["source_quote"]
                or row["source_quote"] not in source["statement"]
                or not isinstance(row.get("reason"), str) or not row["reason"].strip()):
            raise ValueError(f"Invalid rarity review decision: {task_id}")
        result[task_id] = row
    return result


def apply_decision(candidate: dict, decision: dict | None) -> dict:
    if decision is None:
        return candidate
    updated = candidate.copy()
    updated["rarity"] = decision["rarity"]
    updated["rarity_reason"] = decision["reason"]
    updated["manual_rarity_review"] = {"source_quote": decision["source_quote"],
                                       "reason": decision["reason"]}
    return updated
