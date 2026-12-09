"""Shortlist rare cards that may meet the SR or SSR criteria; never auto-publish."""

import argparse
import json
import os
from pathlib import Path
import time

import httpx

from backend.catalog_source import prepare
from backend.collector import load_env_file
from backend.rarity_decisions import load_decisions

PROMPT = ("高橋君の設定と行動が通常からどれだけ外れているか、問題文全文を確認して分類する。"
          "答えは keep, sr, ssr の1語のみ。"
          "sr=王国、ピラミッド、消える魔球、宇宙船など少しシュールな設定。"
          "ssr=高橋君が毒入り料理やカードを食べる、ワープや魔法を使う、ロボット掃除機になる等の極めてシュールな設定。"
          "keep=別キャラクターがいるだけ、数値が大きいだけ、通常のゲームや日常の行動。"
          "人間のレビュー候補を広めに拾う。問題文にない事実を補わない。")


def suggest(client: httpx.Client, url: str, model: str, source: dict) -> str:
    endpoint = url.rstrip("/").removesuffix("/v1") + "/api/v1/chat"
    payload = {"model": model, "system_prompt": PROMPT, "input": source["statement"],
               "reasoning": "off", "store": False, "temperature": 0}
    response = client.post(endpoint, json=payload, timeout=300)
    if response.status_code == 500 and "exceed_context_size_error" in response.text:
        payload["context_length"] = 65536
        response = client.post(endpoint, json=payload, timeout=300)
    response.raise_for_status()
    raw = "".join(item["content"] for item in response.json()["output"] if item["type"] == "message").strip().lower().rstrip(".!。")
    if raw not in {"keep", "sr", "ssr"}:
        raise ValueError(f"Invalid SR review suggestion: {raw[:100]}")
    return raw


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lm-url", default=os.environ.get("LM_STUDIO_URL", env.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")))
    parser.add_argument("--model", default=os.environ.get("LM_STUDIO_MODEL", env.get("LM_STUDIO_MODEL")))
    parser.add_argument("--classifications-dir", type=Path, default=Path(".cache/catalog-classifications-v2"))
    parser.add_argument("--output-dir", type=Path, default=Path(".cache/sr-review-suggestions"))
    args = parser.parse_args()
    if not args.model:
        parser.error("Set LM_STUDIO_MODEL or --model")
    sources = prepare()
    decisions = load_decisions(sources)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("LM_STUDIO_BEARER_TOKEN", env.get("LM_STUDIO_BEARER_TOKEN", ""))
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(headers=headers, follow_redirects=False) as client:
        for index, source in enumerate(sources, 1):
            task_id = source["task_id"]
            classification = json.loads((args.classifications_dir / f"{task_id}.json").read_text(encoding="utf-8"))
            if classification["rarity"] != "rare" or task_id in decisions:
                continue
            path = args.output_dir / f"{task_id}.json"
            if path.exists():
                previous = json.loads(path.read_text(encoding="utf-8"))
                if previous.get("statement_sha256") == source["statement_sha256"] and previous.get("model_id") == args.model:
                    continue
                raise ValueError(f"Stale SR suggestion: {path}")
            for attempt in range(3):
                try:
                    result = suggest(client, args.lm_url, args.model, source)
                    break
                except (httpx.HTTPError, ValueError, KeyError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
            path.write_text(json.dumps({"task_id": task_id, "suggestion": result,
                                        "statement_sha256": source["statement_sha256"], "model_id": args.model,
                                        "review_status": "needs_review"}, ensure_ascii=False, indent=2) + "\n")
            print(f"[{index}/{len(sources)}] {task_id}: {result}", flush=True)


if __name__ == "__main__":
    main()
