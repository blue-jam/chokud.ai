from datetime import date, datetime
import json
import sys
from zoneinfo import ZoneInfo

import httpx
import pytest

from backend import collector
from backend.collector import archive_contests, statement, summarize, task_links


def test_parses_archive_tasks_and_only_japanese_statement():
    archive = '''<table><tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td>
    <td><a href="/contests/abc400">ABC 400</a></td></tr></table>'''
    assert list(archive_contests(archive)) == [(date(2025, 4, 5),
                                                  "https://atcoder.jp/contests/abc400", "ABC 400")]
    tasks = '''<table><tbody><tr><td><a href="/contests/abc400/tasks/abc400_d">D</a></td>
    <td><a href="/contests/abc400/tasks/abc400_d">Wall Breaker</a></td></tr></tbody></table>'''
    assert list(task_links(tasks)) == [("abc400_d", "https://atcoder.jp/contests/abc400/tasks/abc400_d?lang=ja")]
    html = '''<h2>D - Wall Breaker</h2><div id="task-statement"><span class="lang-ja">
    <section><h3>問題文</h3><p>高橋君はウナギを買いに行きます。</p></section>
    <section><h3>制約</h3><p>1≤N</p></section></span>
    <span class="lang-en"><section><h3>Problem Statement</h3><p>Takahashi</p></section></span></div>'''
    assert statement(html) == ("D - Wall Breaker", "高橋君はウナギを買いに行きます。")


def test_english_statement_is_used_when_japanese_is_missing():
    html = '''<h2>A - Walk</h2><div id="task-statement"><span class="lang-ja">
    <section><h3>問題文</h3></section></span><span class="lang-en">
    <section><h3>Problem Statement</h3><p>Takahashi walks home.</p></section>
    </span></div>'''
    assert statement(html) == ("A - Walk", "Takahashi walks home.")


@pytest.mark.parametrize("body", [
    "高橋くんは歩く。", "高橋君は歩く。", "高橋さんは歩く。",
    "Takahashi walks.", "takahashi walks.", "低橋は歩く。",
    "高箸くんは歩く。", "長橋くんは歩く。",
])
def test_takahashi_spellings_pass_name_filter(body):
    assert collector.NAME.search(body)


@pytest.mark.parametrize("body", ["Aoki walks.", "NotTakahashi walks.", "歩道橋を渡る。"])
def test_unrelated_text_does_not_pass_name_filter(body):
    assert not collector.NAME.search(body)


def test_lm_studio_structured_summary():
    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        assert b'"json_schema"' in request.content
        prompt = json.loads(request.content)["messages"][0]["content"]
        assert "400人" in prompt
        assert "3〜5文" in prompt
        assert "short_summary" in prompt
        assert "50字以内" in prompt
        assert r"\( ... \)" in prompt
        assert r"\(A\) インチ、\(B\) cm" in prompt
        assert r"\(A_i+B_i\le K\)" in prompt
        assert "数式やTeX記法を含めず" in prompt
        assert "アメリカン高橋君とブラジリアン高橋君の身長比べ" in prompt
        assert "Takahashi" in prompt
        assert "低橋" in prompt
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '{"has_context":true,"summary":"高橋君は400人いる。式典で長方形に並ぶ。",'
            '"short_summary":"式典で長方形に並ぶ400人の高橋くん"}'}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert summarize(client, "http://localhost:1234/v1", "test-model", "高橋君は400人いる。") == (
            "高橋君は400人いる。式典で長方形に並ぶ。", "式典で長方形に並ぶ400人の高橋くん")


def test_preserves_tex_and_distinctive_names_in_lm_response():
    summary = r"アメリカン高橋君は\(A\) インチ、ブラジリアン高橋君は\(B\) cmの身長である。"
    short_summary = "アメリカン高橋君とブラジリアン高橋君の身長比べ"

    def respond(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
            "has_context": True, "summary": summary, "short_summary": short_summary,
        })}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert summarize(client, "http://localhost:1234/v1", "test-model", "高橋君の身長") == (
            summary, short_summary)


def test_wraps_unmarked_math_without_touching_existing_tex():
    assert collector.format_summary_math(r"高橋君はA_i+B_i≤Kを調べ、\(N\) 個を数える。") == (
        r"高橋君は\(A_i+B_i\le K\)を調べ、\(N\) 個を数える。")
    assert collector.format_summary_math("身長は A インチと B cmである。") == (
        r"身長は \(A\) インチと \(B\) cmである。")
    assert collector.format_summary_math(r"身長は \textbf{\\(A\\)} インチと \textbf{2.54} cm。") == (
        r"身長は \(A\) インチと 2.54 cm。")
    assert collector.format_summary_math(
        r'身長は\textbf{\\"\\(A\\)\\"}インチ。\\(\\displaystyle 1\\text{inch}=2.54\\text{cm}\\)'
    ) == r'身長は"\(A\)"インチ。\(\displaystyle 1\text{inch}=2.54\text{cm}\)'


def test_repairs_missing_distinctive_names():
    calls = []
    names = "アメリカン高橋君とブラジリアン高橋君"

    def respond(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            result = {"has_context": True, "summary": "アメリカンエイリアン高橋君はAインチ。",
                      "short_summary": "高橋君たちの身長比べ"}
        else:
            result = {"has_context": True, "summary": f"{names}はAインチとBcmの身長を比べる。",
                      "short_summary": f"{names}の身長比べ"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        summary, short_summary = summarize(client, "http://localhost:1234/v1", "test-model",
                                           "アメリカン高橋君はAインチ、ブラジリアン高橋君はBcm。")
    assert len(calls) == 2
    assert r"\(A\)インチ" in summary
    assert r"\(B\)cm" in summary
    assert short_summary == f"{names}の身長比べ"


@pytest.mark.parametrize("short_summary", ["", "あ" * 51, "歩く\n高橋くん", r"\(N\)人の高橋くん"])
def test_rejects_invalid_short_summary(short_summary):
    def respond(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
            "has_context": True, "summary": "高橋くんは歩く。", "short_summary": short_summary,
        })}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ValueError, match="short_summary"):
            summarize(client, "http://localhost:1234/v1", "test-model", "高橋くんは歩く。")


def test_main_reads_lm_studio_settings_from_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text('LM_STUDIO_URL="http://localhost:2345/v1"\nLM_STUDIO_BEARER_TOKEN=secret-token\nLM_STUDIO_MODEL=file-model\n', encoding="utf-8")
    monkeypatch.setattr(collector, "ENV_FILE", env_file)
    monkeypatch.delenv("LM_STUDIO_URL", raising=False)
    monkeypatch.delenv("LM_STUDIO_BEARER_TOKEN", raising=False)
    monkeypatch.delenv("LM_STUDIO_MODEL", raising=False)
    monkeypatch.setattr(sys, "argv", ["collector", "--start", "2025-04-01", "--end", "2025-04-02"])
    calls = []
    monkeypatch.setattr(collector, "run", lambda *args: calls.append(args))

    collector.main()

    assert calls[0][2] == "http://localhost:2345/v1"
    assert calls[0][3] == "file-model"
    assert calls[0][-1] == "secret-token"


def test_main_prefers_environment_and_cli_over_env_file(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LM_STUDIO_URL=http://file:1234/v1\nLM_STUDIO_BEARER_TOKEN=file-token\nLM_STUDIO_MODEL=file-model\n", encoding="utf-8")
    monkeypatch.setattr(collector, "ENV_FILE", env_file)
    monkeypatch.setenv("LM_STUDIO_URL", "http://environment:1234/v1")
    monkeypatch.setenv("LM_STUDIO_BEARER_TOKEN", "environment-token")
    monkeypatch.setenv("LM_STUDIO_MODEL", "environment-model")
    monkeypatch.setattr(sys, "argv", ["collector", "--start", "2025-04-01", "--end", "2025-04-02",
                                           "--model", "test", "--lm-url", "http://cli:1234/v1"])
    calls = []
    monkeypatch.setattr(collector, "run", lambda *args: calls.append(args))

    collector.main()

    assert calls[0][2] == "http://cli:1234/v1"
    assert calls[0][3] == "test"
    assert calls[0][-1] == "environment-token"

    monkeypatch.setattr(sys, "argv", ["collector", "--start", "2025-04-01", "--end", "2025-04-02"])
    collector.main()
    assert calls[1][3] == "environment-model"


def test_run_sends_lm_studio_bearer_token(monkeypatch, tmp_path):
    data = tmp_path / "actions.json"
    data.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(collector, "DATA", data)

    class FakeFetcher:
        def __init__(self, delay):
            pass

        def get(self, url, max_age_seconds=None):
            return ""

    class FakeClient:
        def __init__(self, headers=None):
            assert headers == {"Authorization": "Bearer secret-token"}

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector.httpx, "Client", FakeClient)
    collector.run(date(2025, 4, 1), date(2025, 4, 2), "http://localhost:1234/v1", "test", 5, 1, "secret-token")


def test_run_skips_contest_when_tasks_return_404(monkeypatch, tmp_path, capsys):
    data = tmp_path / "actions.json"
    data.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(collector, "DATA", data)
    requested = []

    class FakeFetcher:
        def __init__(self, delay):
            pass

        def get(self, url, max_age_seconds=None):
            requested.append(url)
            if "/archive?" in url:
                return '''<table>
                    <tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td><td><a href="/contests/private">Private</a></td></tr>
                    <tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td><td><a href="/contests/public">Public</a></td></tr>
                    </table>'''
            if "/contests/private/tasks?" in url:
                response = httpx.Response(404, request=httpx.Request("GET", url))
                raise httpx.HTTPStatusError("Not Found", request=response.request, response=response)
            if "/contests/public/tasks?" in url:
                return '<table><tbody><tr><td><a href="/contests/public/tasks/public_a">A</a></td></tr></tbody></table>'
            return '<h2>A</h2><div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>高橋君は歩く。</p></section></span></div>'

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector, "summarize", lambda *_: ("高橋君は歩く。", "歩く高橋くん"))

    collector.run(date(2025, 4, 5), date(2025, 4, 5), "http://localhost:1234/v1", "test", 5, 1)

    assert "/contests/public/tasks?lang=ja" in requested[2]
    assert "問題一覧が404のためスキップ" in capsys.readouterr().out
    assert json.loads(data.read_text(encoding="utf-8"))[0]["task_id"] == "public_a"
    assert json.loads(data.read_text(encoding="utf-8"))[0]["short_summary"] == "歩く高橋くん"


@pytest.mark.parametrize("name", ["高橋君", "Takahashi", "低橋"])
def test_run_reports_discovery_and_processing(monkeypatch, tmp_path, capsys, name):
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
            return f'<h2>D - Wall</h2><div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>{name}はウナギを買いに行く。</p></section></span></div>'

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector, "summarize", lambda *_: ("高橋君はウナギを買いに行く。", "ウナギを買いに行く高橋くん"))
    collector.run(date(2025, 4, 5), date(2025, 4, 5), "http://localhost:1234/v1", "test", 5, 1)
    output = capsys.readouterr().out
    assert "一覧 1 ページ" in output
    assert "[1/1 コンテスト・1/1 問]" in output
    assert "完了: 1 問確認、1 件追加" in output
    rows = json.loads(data.read_text(encoding="utf-8"))
    assert len(rows) == 2
    assert all("model" not in row for row in rows)
    added = next(row for row in rows if row["task_id"] == "abc400_d")
    assert added["summarized_on"] == datetime.now(ZoneInfo("Asia/Tokyo")).date().isoformat()
    assert added["summary_prompt_sha256"] == collector.SUMMARY_PROMPT_SHA256
    assert added["short_summary"] == "ウナギを買いに行く高橋くん"


def test_run_refreshes_old_prompt_summaries(monkeypatch, tmp_path):
    data = tmp_path / "actions.json"
    data.write_text(json.dumps([{"task_id": "abc400_a", "title": "old", "summary": "old",
                                 "contest_date": "2025-04-05", "summary_prompt_sha256": "old-prompt"}]),
                    encoding="utf-8")
    monkeypatch.setattr(collector, "DATA", data)

    class FakeFetcher:
        def __init__(self, delay):
            pass

        def get(self, url, max_age_seconds=None):
            if "/archive?" in url:
                return '<tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td><td><a href="/contests/abc400">ABC 400</a></td></tr>'
            if url.endswith("/tasks?lang=ja"):
                return '<table><tbody><tr><td><a href="/contests/abc400/tasks/abc400_a">A</a></td></tr></tbody></table>'
            return '<h2>A - Party</h2><div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>高橋君が400人います。</p></section></span></div>'

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector, "summarize", lambda *_: ("高橋君が400人いる。", "400人いる高橋くん"))
    collector.run(date(2025, 4, 5), date(2025, 4, 5), "http://localhost:1234/v1", "test", 5, 1)
    row = json.loads(data.read_text(encoding="utf-8"))[0]
    assert row["summary"] == "高橋君が400人いる。"
    assert row["short_summary"] == "400人いる高橋くん"
    assert row["summary_prompt_sha256"] == collector.SUMMARY_PROMPT_SHA256
    assert row["summarized_on"]


@pytest.mark.parametrize("failures, expected_attempts, saved", [(2, 3, True), (4, 4, False)])
def test_run_retries_failed_summaries(monkeypatch, tmp_path, capsys, failures, expected_attempts, saved):
    data = tmp_path / "actions.json"
    data.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(collector, "DATA", data)
    sleeps = []
    monkeypatch.setattr(collector.time, "sleep", sleeps.append)

    class FakeFetcher:
        def __init__(self, delay):
            pass

        def get(self, url, max_age_seconds=None):
            if "/archive?" in url:
                return '<tr><td><time class="fixtime">2025-04-05 21:00:00+0900</time></td><td><a href="/contests/abc400">ABC 400</a></td></tr>'
            if url.endswith("/tasks?lang=ja"):
                return '<table><tbody><tr><td><a href="/contests/abc400/tasks/abc400_a">A</a></td></tr></tbody></table>'
            return '<h2>A</h2><div id="task-statement"><span class="lang-ja"><section><h3>問題文</h3><p>高橋君は歩く。</p></section></span></div>'

    attempts = []

    def fake_summarize(*_):
        attempts.append(1)
        if len(attempts) <= failures:
            raise ValueError("Invalid LM Studio response")
        return "高橋君は歩く。", "歩く高橋くん"

    monkeypatch.setattr(collector, "Fetcher", FakeFetcher)
    monkeypatch.setattr(collector, "summarize", fake_summarize)
    collector.run(date(2025, 4, 5), date(2025, 4, 5), "http://localhost:1234/v1", "test", 5, 1)

    assert len(attempts) == expected_attempts
    assert sleeps == [2 ** attempt for attempt in range(expected_attempts - 1)]
    assert bool(json.loads(data.read_text(encoding="utf-8"))) is saved
    output = capsys.readouterr().out
    assert output.count("再試行") == expected_attempts - 1
    assert ("失敗 1" in output) is (not saved)
