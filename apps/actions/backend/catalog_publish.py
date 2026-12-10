"""Validate generated LM Studio candidates and build the public rarity catalog."""

import argparse
import hashlib
import json
from pathlib import Path

from backend.catalog_constants import DEBUT
from backend.catalog_source import prepare
from backend.rarity_decisions import DECISIONS, load_decisions


def publish_classifications(sources: list[dict], classifications_dir: Path,
                            version: str, decisions_path: Path = DECISIONS,
                            manual_cards: dict[str, dict] | None = None) -> dict:
    """Build the production catalog directly from first-pass classifications."""
    if not version or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in version):
        raise ValueError("Invalid catalog version")
    expected = {source["task_id"]: source for source in sources}
    manual_cards = manual_cards or {}
    if not set(manual_cards) <= set(expected):
        raise ValueError("Manual catalog contains unknown tasks")
    paths = list(classifications_dir.glob("*.json"))
    classified = set(expected) - set(manual_cards)
    if len(paths) != len(classified) or {path.stem for path in paths} != classified:
        raise ValueError("Classification does not cover every source task exactly once")
    decisions = load_decisions(sources, decisions_path)
    cards = []
    for task_id, source in expected.items():
        if task_id in manual_cards:
            card = manual_cards[task_id]
            debut = DEBUT.get(task_id)
            if (card.get("model_id") != "manual-review"
                    or card.get("source_url") != source["url"]
                    or card.get("statement_sha256") != source["statement_sha256"]
                    or card.get("description") != source["short_summary"]
                    or card.get("rarity") not in {"normal", "rare", "sr", "ssr"}
                    or (task_id in DEBUT and card.get("rarity") != "ssr")
                    or card.get("debut_category") != (debut[0] if debut else None)
                    or card.get("debut_contest_id") != (debut[1] if debut else None)):
                raise ValueError(f"Invalid manual catalog card: {task_id}")
            cards.append(card)
            continue
        row = json.loads((classifications_dir / f"{task_id}.json").read_text(encoding="utf-8"))
        if (row.get("task_id") != task_id or row.get("statement_sha256") != source["statement_sha256"]
                or row.get("suggested_rarity") not in {"normal", "rare", "sr", "ssr"}
                or not isinstance(row.get("model_id"), str) or not row["model_id"]):
            raise ValueError(f"Invalid classification: {task_id}")
        description = source.get("short_summary", "").strip()
        if not description:
            raise ValueError(f"Missing short_summary: {task_id}")
        debut = DEBUT.get(task_id)
        rarity = "ssr" if debut else row["suggested_rarity"]
        evidence = row.get("rule_evidence", [])
        reason = f"一次分類: {row['suggested_rarity']}。"
        if evidence:
            reason += " 根拠語: " + "、".join(evidence) + "。"
        if debut:
            reason += " 初登場特例。"
        statement = source["statement"]
        card = {"task_id": task_id, "title": source["title"], "description": description,
                "source_url": source["url"], "rarity": rarity, "rarity_reason": reason,
                "character_tags": [tag for tag, names in (
                    ("aoki", ("青木くん", "青木君")), ("snuke", ("すぬけくん", "すぬけ君")),
                    ("rng", ("りんごさん",))) if any(name in statement for name in names)],
                "theme_tags": [tag for tag, term in (("king", "王様"), ("magic", "魔法"),
                    ("robot_vacuum", "ロボット掃除機")) if term in statement],
                "debut_category": debut[0] if debut else None,
                "debut_contest_id": debut[1] if debut else None,
                "statement_sha256": source["statement_sha256"],
                "prompt_version": row.get("prompt_version", ""),
                "prompt_sha256": row.get("prompt_sha256", ""), "model_id": row["model_id"]}
        if task_id in decisions:
            decision = decisions[task_id]
            card["rarity"] = decision["rarity"]
            card["rarity_reason"] = decision["reason"]
            card["manual_rarity_review"] = {"source_quote": decision["source_quote"],
                                            "reason": decision["reason"]}
        cards.append(card)
    counts = {rarity: sum(card["rarity"] == rarity for card in cards)
              for rarity in ("normal", "rare", "sr", "ssr")}
    if any(count == 0 for count in counts.values()):
        raise ValueError(f"Each rarity needs at least one card: {counts}")
    input_hash = hashlib.sha256(json.dumps([(row["task_id"], row["statement_sha256"])
                                            for row in sources], ensure_ascii=False).encode()).hexdigest()
    return {"version": version, "input_sha256": input_hash, "counts": counts, "cards": cards}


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
        if (card.get("task_id") != task_id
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
            raise ValueError(f"Inconsistent card: {task_id}")
        if task_id in decisions and (card["rarity"] != decisions[task_id]["rarity"]
                                     or card["rarity_reason"] != decisions[task_id]["reason"]
                                     or card.get("manual_rarity_review", {}).get("source_quote") != decisions[task_id]["source_quote"]):
            raise ValueError(f"Rarity review decision is not applied: {task_id}")
        cards.append({key: card[key] for key in ("task_id", "title", "description", "source_url", "rarity",
                                                    "rarity_reason", "character_tags", "theme_tags",
                                                    "debut_category", "debut_contest_id",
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
    parser.add_argument("--classifications-dir", type=Path, default=Path(".cache/catalog-classifications-v2"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, default=Path("data/gacha-catalog.json"))
    args = parser.parse_args()
    manual_cards = {}
    if args.output.exists():
        previous = json.loads(args.output.read_text(encoding="utf-8"))
        manual_cards = {card["task_id"]: card for card in previous["cards"]
                        if card.get("model_id") == "manual-review"}
    catalog = publish_classifications(prepare(), args.classifications_dir, args.version,
                                      manual_cards=manual_cards)
    args.output.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Published {len(catalog['cards'])} cards: {catalog['counts']}")


if __name__ == "__main__":
    main()
