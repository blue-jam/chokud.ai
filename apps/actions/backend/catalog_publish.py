"""Validate reviewed LM Studio candidates and build the public rarity catalog."""

import argparse
import hashlib
import json
from pathlib import Path

from backend.catalog_generate import DEBUT
from backend.catalog_source import prepare
from backend.rarity_decisions import DECISIONS, load_decisions


def publish(sources: list[dict], candidates_dir: Path, version: str, decisions_path: Path = DECISIONS) -> dict:
    if not version or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in version):
        raise ValueError("Invalid catalog version")
    expected = {row["task_id"]: row for row in sources}
    decisions = load_decisions(sources, decisions_path)
    paths = list(candidates_dir.glob("*.json"))
    if {path.stem for path in paths} != set(expected) or len(paths) != len(expected):
        missing = sorted(set(expected) - {path.stem for path in paths})
        extra = sorted({path.stem for path in paths} - set(expected))
        raise ValueError(f"Catalog has missing or extra cards: missing={missing[:5]}, extra={extra[:5]}")
    cards = []
    for task_id, source in expected.items():
        card = json.loads((candidates_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        debut = DEBUT.get(task_id)
        if (card.get("task_id") != task_id or card.get("review_status") != "approved"
                or card.get("source_url") != source["url"]
                or card.get("statement_sha256") != source["statement_sha256"]
                or card.get("rarity") not in {"normal", "rare", "sr", "ssr"}
                or not isinstance(card.get("description"), str) or not card["description"].strip()
                or not isinstance(card.get("rarity_reason"), str) or not card["rarity_reason"].strip()
                or not isinstance(card.get("character_tags"), list)
                or any(tag not in {"aoki", "snuke", "rng"} for tag in card["character_tags"])
                or not isinstance(card.get("theme_tags"), list)
                or any(tag not in {"king", "magic", "robot_vacuum"} for tag in card["theme_tags"])
                or card.get("title") != source["title"]
                or (card.get("debut_category"), card.get("debut_contest_id")) != (debut or (None, None))
                or (debut and card["rarity"] != "ssr")):
            raise ValueError(f"Unapproved or inconsistent card: {task_id}")
        if task_id in decisions and (card["rarity"] != decisions[task_id]["rarity"]
                                     or card["rarity_reason"] != decisions[task_id]["reason"]
                                     or card.get("manual_rarity_review", {}).get("source_quote") != decisions[task_id]["source_quote"]):
            raise ValueError(f"Rarity review decision is not applied: {task_id}")
        cards.append({key: card[key] for key in ("task_id", "title", "description", "source_url", "rarity",
                                                    "rarity_reason", "character_tags", "theme_tags",
                                                    "debut_category", "debut_contest_id", "review_status",
                                                    "statement_sha256", "prompt_version", "prompt_sha256", "model_id")})
        if card.get("manual_rarity_review"):
            cards[-1]["manual_rarity_review"] = card["manual_rarity_review"]
    counts = {rarity: sum(card["rarity"] == rarity for card in cards) for rarity in ("normal", "rare", "sr", "ssr")}
    if any(count == 0 for count in counts.values()):
        raise ValueError(f"Each rarity needs at least one card: {counts}")
    input_hash = hashlib.sha256(json.dumps([(row["task_id"], row["statement_sha256"]) for row in sources],
                                           ensure_ascii=False).encode()).hexdigest()
    return {"version": version, "input_sha256": input_hash, "counts": counts, "cards": cards}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates-dir", type=Path, default=Path(".cache/catalog-verified"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, default=Path("data/gacha-catalog.json"))
    args = parser.parse_args()
    catalog = publish(prepare(), args.candidates_dir, args.version)
    args.output.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(catalog['cards'])} reviewed cards: {catalog['counts']}")


if __name__ == "__main__":
    main()
