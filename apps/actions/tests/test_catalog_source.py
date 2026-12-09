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
