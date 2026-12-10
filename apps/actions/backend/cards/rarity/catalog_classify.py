"""Fast first-pass rarity classification with LM Studio thinking disabled."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import time

import httpx

from backend.cards.rarity.catalog_constants import DEBUT
from backend.cards.catalog_source import prepare
from backend.cards.collector import load_env_file
from backend.cards.parallel import map_batches

PROMPT_VERSION = "rarity-category-v2"
SYSTEM_PROMPT = ("AtCoder問題の高橋くんの設定を4段階で分類してください。回答は normal, rare, sr, ssr の1語のみ。"
                 "判定順: (1) 高橋くんが毒入りの食べ物やカードを食べる、ワープ・魔法を使う、ロボット掃除機である等の極めてシュールな設定なら ssr。"
                 "(2) 王様、パンチで道路の障害物を破壊する等の少しシュールな設定なら sr。"
                 "(3) 数値が通常考えられない、または青木くん・すぬけくん・りんごさん等の別キャラクターが関わるなら rare。"
                 "(4) どれにも該当しない通常の設定だけ normal。別キャラクターが登場したら normal にしない。"
                 "本文だけでなく入力・出力・制約・サンプル説明の事実を使う。複数該当なら最も高いレア度。原文にない事実を補わない。")
RARITIES = {"normal", "rare", "sr", "ssr"}
ORDER = {"normal": 0, "rare": 1, "sr": 2, "ssr": 3}


def rule_floor(statement: str) -> tuple[str, list[str]]:
    checks = (("ssr", ("魔法", "ワープ", "ロボット掃除機")),
              ("sr", ("王様",)),
              ("rare", ("青木くん", "青木君", "すぬけくん", "すぬけ君", "りんごさん")))
    for rarity, terms in checks:
        found = [term for term in terms if term in statement]
        if found:
            return rarity, found
    return "normal", []


def classify_one(client: httpx.Client, url: str, model: str, source: dict, *, reasoning: str | None = "off") -> dict:
    native_url = url.rstrip("/").removesuffix("/v1") + "/api/v1/chat"
    payload = {
        "model": model, "system_prompt": SYSTEM_PROMPT,
        "input": json.dumps({"title": source["title"], "statement": source["statement"]}, ensure_ascii=False),
        "temperature": 0, "store": False,
    }
    if reasoning is not None:
        payload["reasoning"] = reasoning
    response = client.post(native_url, json=payload, timeout=300)
    if response.status_code == 500 and "exceed_context_size_error" in response.text:
        payload["context_length"] = 65536
        response = client.post(native_url, json=payload, timeout=300)
    response.raise_for_status()
    messages = [item["content"] for item in response.json()["output"] if item["type"] == "message"]
    raw = "".join(messages).strip().lower()
    if not re.fullmatch(r"(?:normal|rare|sr|ssr)[.!。]?", raw):
        raise ValueError(f"Invalid category response: {raw[:100]}")
    suggested = raw.rstrip(".!。")
    debut = DEBUT.get(source["task_id"])
    floor, evidence = rule_floor(source["statement"])
    effective = max((suggested, floor), key=ORDER.__getitem__)
    return {"task_id": source["task_id"], "model_suggested_rarity": suggested,
            "suggested_rarity": effective, "rule_floor": floor, "rule_evidence": evidence,
            "rarity": "ssr" if debut else effective,
            "debut_category": debut[0] if debut else None,
            "statement_sha256": source["statement_sha256"],
            "prompt_version": PROMPT_VERSION,
            "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
            "model_id": model, "reasoning_setting": reasoning or "model_default"}


def run(sources: list[dict], output_dir: Path, *, url: str, model: str, token: str = "",
        limit: int = 0, workers: int = 4) -> set[str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    selected = sources[:limit] if limit else sources

    def classify(source):
        path = output_dir / f"{source['task_id']}.json"
        prompt_sha = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            if (previous.get("statement_sha256"), previous.get("prompt_sha256"), previous.get("model_id")) == (
                    source["statement_sha256"], prompt_sha, model):
                return None
        with httpx.Client(headers=headers, follow_redirects=False) as client:
            for attempt in range(3):
                try:
                    category = classify_one(client, url, model, source)
                    break
                except (httpx.HTTPError, ValueError, KeyError, IndexError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(category, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
        return category["rarity"]

    def attempt(source):
        try:
            return classify(source)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, OSError) as exc:
            print(f"{source['task_id']}: レア度分類に失敗 ({exc})", flush=True)
            return "failed"

    failed = set()
    for index, (source, rarity) in enumerate(zip(selected, map_batches(selected, attempt, workers=workers)), 1):
        if rarity == "failed":
            failed.add(source["task_id"])
        elif rarity is not None:
            print(f"[{index}/{len(selected)}] {source['task_id']}: {rarity}", flush=True)
    return failed


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lm-url", default=os.environ.get("LM_STUDIO_URL", env.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")))
    parser.add_argument("--model", default=os.environ.get("LM_STUDIO_MODEL", env.get("LM_STUDIO_MODEL")))
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/catalog-classifications-v2"))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--task-id", help="Classify one task for a trial")
    args = parser.parse_args()
    if not args.model:
        parser.error("Set LM_STUDIO_MODEL or --model")
    if args.limit < 0:
        parser.error("--limit must be nonnegative")
    sources = prepare()
    if args.task_id:
        sources = [source for source in sources if source["task_id"] == args.task_id]
        if not sources:
            parser.error("Unknown --task-id")
    failed = run(sources, args.output_dir, url=args.lm_url, model=args.model,
        token=os.environ.get("LM_STUDIO_BEARER_TOKEN", env.get("LM_STUDIO_BEARER_TOKEN", "")), limit=args.limit)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
