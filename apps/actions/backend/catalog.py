"""Shared public card data and validation."""

import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "actions.json"
WEIGHTS = {"normal": 7000, "rare": 2200, "sr": 700, "ssr": 100}
IMAGE_ORIGIN = "https://images.chokud.ai"
PUBLIC_FIELDS = ("task_id", "title", "short_summary", "url", "contest", "contest_date", "rarity", "image_url")
TASK_ID = re.compile(r"[A-Za-z0-9_-]+")


def image_url(task_id: str, version: str) -> str:
    return f"{IMAGE_ORIGIN}/card-images-webp-{version}/{task_id}.webp"


def read_catalog(data: bytes) -> list[dict]:
    rows = json.loads(data)
    if not isinstance(rows, list):
        raise ValueError("Expected an array of cards")
    seen = set()
    rarities = set()
    for row in rows:
        if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key].strip()
                                            for key in (*PUBLIC_FIELDS, "summary")):
            raise ValueError("Incomplete card data")
        task_id = row["task_id"]
        if (not TASK_ID.fullmatch(task_id) or task_id in seen or row["rarity"] not in WEIGHTS
                or not row["url"].startswith("https://atcoder.jp/contests/")
                or not re.fullmatch(rf"{re.escape(IMAGE_ORIGIN)}/card-images-webp-[A-Za-z0-9_-]+/{task_id}\.webp",
                                    row["image_url"])):
            raise ValueError(f"Invalid or duplicate card: {task_id}")
        seen.add(task_id)
        rarities.add(row["rarity"])
    if rarities != WEIGHTS.keys():
        raise ValueError("Each rarity needs at least one card")
    return rows
