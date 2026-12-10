import hashlib
import json

from backend.catalog_source import full_statement, prepare


def test_full_statement_includes_input_constraints_and_examples():
    html = '''<div id="task-statement"><span class="lang-ja">
      <section><h3>問題文</h3><p>高橋くんは歩く。</p></section>
      <section><h3>制約</h3><p>N は 100 以下</p></section>
      <section><h3>入力例1</h3><pre>3 4</pre></section>
    </span></div>'''
    language, body = full_statement(html)
    assert language == "ja"
    assert "## 問題文\n高橋くんは歩く。" in body
    assert "## 制約\nN は 100 以下" in body
    assert "## 入力例1\n3 4" in body


def test_full_statement_reads_legacy_parts():
    html = '''<div id="task-statement">
    <div class="part"><h3>問題文</h3><section>高橋君は分身できる。</section></div>
    <div class="part"><h3>入力</h3><section>単語を入力する。</section></div></div>'''
    language, body = full_statement(html)
    assert language == "ja"
    assert body == "## 問題文\n高橋君は分身できる。\n\n## 入力\n単語を入力する。"


def test_prepare_uses_url_hash_cache_without_network(tmp_path):
    url = "https://atcoder.jp/contests/abc001/tasks/abc001_a?lang=ja"
    data = tmp_path / "actions.json"
    cache = tmp_path / "cache"
    cache.mkdir()
    data.write_text(json.dumps([{"task_id": "abc001_a", "title": "A", "summary": "hint",
                                 "short_summary": "short", "url": url}]))
    (cache / (hashlib.sha256(url.encode()).hexdigest() + ".html")).write_text(
        '<div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>全文</p></section></span></div>')
    result = prepare(data, cache)
    assert result[0]["statement"] == "## 問題文\n全文"
    assert result[0]["summary_hint"] == "hint"
    assert result[0]["short_summary"] == "short"


def test_legacy_arc014_card_is_in_both_published_sources():
    from pathlib import Path

    data = Path(__file__).resolve().parents[1] / "data"
    actions = json.loads((data / "actions.json").read_text(encoding="utf-8"))
    catalog = json.loads((data / "gacha-catalog.json").read_text(encoding="utf-8"))
    action = next(row for row in actions if row["task_id"] == "arc014_2")
    card = next(row for row in catalog["cards"] if row["task_id"] == "arc014_2")
    assert action["contest_date"] == "2013-06-16"
    assert card["source_url"] == action["url"]
    assert card["description"] == action["short_summary"]


def test_debut_exceptions_follow_earliest_catalog_contests():
    from pathlib import Path
    import re
    from backend.catalog_constants import DEBUT

    data = Path(__file__).resolve().parents[1] / "data"
    actions = json.loads((data / "actions.json").read_text(encoding="utf-8"))
    cards = json.loads((data / "gacha-catalog.json").read_text(encoding="utf-8"))["cards"]
    contest_id = lambda action: action["url"].split("/contests/", 1)[1].split("/", 1)[0]
    first_overall = contest_id(min(actions, key=lambda action: action["contest_date"]))
    expected = {action["task_id"] for action in actions if contest_id(action) == first_overall}
    for category in ("abc", "arc", "agc", "ahc"):
        category_actions = [action for action in actions
                            if re.match(rf"{category}\d+_", action["task_id"])]
        first_contest = contest_id(min(category_actions, key=lambda action: action["contest_date"]))
        expected.update(action["task_id"] for action in category_actions
                        if contest_id(action) == first_contest)
    assert set(DEBUT) == expected
    flagged = {card["task_id"] for card in cards if card["debut_category"] is not None}
    assert flagged == set(DEBUT)
    assert all(card["rarity"] == "ssr" for card in cards if card["task_id"] in DEBUT)
    assert {card["task_id"] for card in cards if card["debut_contest_id"] == "arc002"} == {
        "arc002_1", "arc002_2", "arc002_3", "arc002_4"}
    assert {card["task_id"] for card in cards if card["debut_contest_id"] == "abc002"} == {
        "abc002_1", "abc002_2", "abc002_3", "abc002_4"}
    for card in cards:
        if card["task_id"] in {"codefestival_2015_qualB_b", "codefestival_2015_qualB_c",
                               "abc034_a", "abc034_c", "arc060_a", "arc060_c"}:
            assert card["rarity"] == "normal"
            assert card["debut_category"] is None
