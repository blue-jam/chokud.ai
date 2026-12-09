"""Compare LM Studio models on small, explicit rarity examples."""

import argparse
import os
import time

import httpx

from backend.catalog_classify import classify_one
from backend.catalog_source import prepare
from backend.collector import load_env_file

# Expected category follows explicit statement facts. Debut override is excluded.
CASES = {"abc034_a": "normal", "abc100_d": "rare",
         "codefestival_2016_final_f": "sr", "agc014_c": "ssr"}


def main():
    env = load_env_file()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--lm-url", default=os.environ.get("LM_STUDIO_URL", env.get("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")))
    args = parser.parse_args()
    sources = {source["task_id"]: source for source in prepare() if source["task_id"] in CASES}
    token = os.environ.get("LM_STUDIO_BEARER_TOKEN", env.get("LM_STUDIO_BEARER_TOKEN", ""))
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(headers=headers, follow_redirects=False) as client:
        for model in args.models:
            correct = 0
            elapsed = 0.0
            for task_id, expected in CASES.items():
                start = time.perf_counter()
                reasoning = None if model == "llm-jp-4.1-8b-thinking" else "off"
                result = classify_one(client, args.lm_url, model, sources[task_id], reasoning=reasoning)
                seconds = time.perf_counter() - start
                elapsed += seconds
                actual = result["model_suggested_rarity"]
                correct += actual == expected
                print(f"{model} {task_id}: {actual} (expected {expected}, {seconds:.2f}s)", flush=True)
            print(f"{model}: {correct}/{len(CASES)} correct, {elapsed:.2f}s total", flush=True)


if __name__ == "__main__":
    main()
