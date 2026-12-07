from datetime import date
import json

import httpx

from backend import collector
from backend.collector import archive_contests, statement, summarize, task_links


def test_parses_archive_tasks_and_only_japanese_statement():
    archive = '''<table><tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td>
    <td><a href="/contests/abc400">ABC 400</a></td></tr></table>'''
    assert list(archive_contests(archive)) == [(date(2025, 4, 5),
                                                  "https://atcoder.jp/contests/abc400", "ABC 400")]
    tasks = '<table><tbody><tr><td><a href="/contests/abc400/tasks/abc400_d">D</a></td></tr></tbody></table>'
    assert list(task_links(tasks)) == [("abc400_d", "https://atcoder.jp/contests/abc400/tasks/abc400_d?lang=ja")]
    html = '''<h2>D - Wall Breaker</h2><div id="task-statement"><span class="lang-ja">
    <section><h3>問題文</h3><p>高橋君はウナギを買いに行きます。</p></section>
    <section><h3>制約</h3><p>1≤N</p></section></span>
    <span class="lang-en"><section><h3>Problem Statement</h3><p>Takahashi</p></section></span></div>'''
    assert statement(html) == ("D - Wall Breaker", "高橋君はウナギを買いに行きます。")


def test_lm_studio_structured_summary():
    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        assert b'"json_schema"' in request.content
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '{"has_action":true,"summary":"高橋君はウナギを買いに行く。"}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert summarize(client, "http://localhost:1234/v1", "test-model", "高橋君はウナギを買いに行く。") == "高橋君はウナギを買いに行く。"


def test_run_reports_discovery_and_processing(monkeypatch, tmp_path, capsys):
    data = tmp_path / "actions.json"
    data.write_text(json.dumps([{"task_id": "existing", "model": "old-model", "contest_date": "2025-04-05"}]), encoding="utf-8")
    monkeypatch.setattr(collector, "DATA", data)

    class FakeFetcher:
        def __init__(self, delay):
            pass

        def get(self, url, max_age_seconds=None):
            if "/archive?" in url:
                return '<tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td><td><a href="/contests/abc400">ABC 400</a></td></tr>'
            if url.endswith("/tasks?lang=ja"):
                return '<table><tbody><tr><td><a href="/contests/abc400/tasks/abc400_d">D</a></td></tr></tbody></table>'
            return '<h2>D - Wall</h2><div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>高橋君はウナギを買いに行く。</p></section></span></div>'

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector, "summarize", lambda *_: "高橋君はウナギを買いに行く。")
    collector.run(date(2025, 4, 5), date(2025, 4, 5), "http://localhost:1234/v1", "test", 5, 1)
    output = capsys.readouterr().out
    assert "一覧 1 ページ" in output
    assert "[1/1 コンテスト・1/1 問]" in output
    assert "完了: 1 問確認、1 件追加" in output
    rows = json.loads(data.read_text(encoding="utf-8"))
    assert len(rows) == 2
    assert all("model" not in row for row in rows)
