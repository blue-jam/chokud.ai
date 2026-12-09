"""Prepare complete cached AtCoder statements for reviewed card catalog authoring."""

import argparse
import hashlib
import json
from pathlib import Path

from bs4 import BeautifulSoup

from backend.collector import CACHE, DATA, allowed_url


def full_statement(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    for language in ("ja", "en"):
        root = soup.select_one(f"#task-statement .lang-{language}")
        if root is None:
            continue
        sections = []
        for section in root.select("section"):
            heading = section.find(["h3", "h4"])
            title = heading.get_text(" ", strip=True) if heading else ""
            content = section.get_text(" ", strip=True)
            if title and content.startswith(title):
                content = content[len(title):].strip()
            if content:
                sections.append(f"## {title}\n{content}" if title else content)
        if sections:
            return language, "\n\n".join(sections)
    raise ValueError("No complete task statement found")


def prepare(data_path: Path = DATA, cache_dir: Path = CACHE) -> list[dict]:
    actions = json.loads(data_path.read_text(encoding="utf-8"))
    if not isinstance(actions, list):
        raise ValueError("actions.json must be an array")
    result = []
    seen = set()
    for action in actions:
        task_id, url = action["task_id"], action["url"]
        if task_id in seen or not allowed_url(url):
            raise ValueError(f"Duplicate task or invalid URL: {task_id}")
        seen.add(task_id)
        cache_file = cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()}.html"
        if not cache_file.exists():
            raise FileNotFoundError(f"Missing AtCoder cache for {task_id}: {cache_file}")
        language, statement = full_statement(cache_file.read_text(encoding="utf-8"))
        result.append({"task_id": task_id, "title": action["title"], "url": url,
                       "summary_hint": action["summary"], "short_summary": action.get("short_summary", ""),
                       "language": language,
                       "statement": statement,
                       "statement_sha256": hashlib.sha256(statement.encode()).hexdigest()})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".cache/catalog-source.json"))
    args = parser.parse_args()
    records = prepare()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(records)} full statements in {args.output}")


if __name__ == "__main__":
    main()
