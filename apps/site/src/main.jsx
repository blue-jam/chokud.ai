import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const API_URL = import.meta.env.DEV ? window.location.origin : (import.meta.env.VITE_API_URL || 'http://localhost:8000');
const modes = [
  ['hybrid', 'すべて'],
  ['keyword', 'キーワード'],
  ['semantic', '意味検索'],
];

function App() {
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState('hybrid');
  const [page, setPage] = useState(1);
  const [result, setResult] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const resultsRef = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    const url = new URL('/api/actions', API_URL);
    url.searchParams.set('q', query);
    url.searchParams.set('mode', mode);
    url.searchParams.set('page', String(page));
    setLoading(true);
    setError('');
    fetch(url, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then(setResult)
      .catch((reason) => {
        if (reason.name !== 'AbortError') setError('検索結果を取得できませんでした。しばらくしてから再度お試しください。');
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [query, mode, page]);

  useLayoutEffect(() => {
    const node = resultsRef.current;
    let active = true;
    const typeset = async () => {
      const mathJax = window.MathJax;
      if (!mathJax?.startup?.promise || loading || error) return;
      await mathJax.startup.promise;
      if (active && node.isConnected) await mathJax.typesetPromise([node]);
    };
    window.addEventListener('mathjax-ready', typeset);
    typeset();
    return () => {
      active = false;
      window.removeEventListener('mathjax-ready', typeset);
      window.MathJax?.typesetClear?.([node]);
    };
  }, [result.items, loading, error]);

  function submit(event) {
    event.preventDefault();
    setPage(1);
    setQuery(draft.trim());
  }

  return <main className="shell">
    <header className="header">
      <a href="../index.html" className="brand">chokud.ai</a>
      <a href="./index.html" className="back">ページ一覧</a>
    </header>
    <div className="hero">
      <p className="eyebrow">ATCODER × TAKAHASHI</p>
      <h1>高橋くん、<br/><span>何してる？</span></h1>
      <p className="intro">AtCoderの問題に出てくる高橋くんの行動を、短い要約から探せます。</p>
    </div>
    <form onSubmit={submit} className="search-box" role="search">
      <label htmlFor="search">行動を検索</label>
      <div className="search-line">
        <input id="search" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="例: ウナギを買いに行く" maxLength={200} />
        <button type="submit">検索</button>
      </div>
    </form>
    <div className="modes" role="group" aria-label="検索方式">
      {modes.map(([value, label]) => <button key={value} type="button" className={mode === value ? 'selected' : ''}
        aria-pressed={mode === value} onClick={() => { setMode(value); setPage(1); }}>{label}</button>)}
    </div>
    <section ref={resultsRef} aria-live="polite" aria-busy={loading}>
      <div className="result-heading"><h2>行動の記録</h2>{!loading && !error && <span>{result.total} 件</span>}</div>
      {loading && <p className="status">読み込み中…</p>}
      {error && <p className="status error" role="alert">{error}</p>}
      {!loading && !error && result.items.length === 0 && <p className="status">該当する行動はまだありません。</p>}
      {!loading && !error && <div className="cards">{result.items.map((item) => <article className="card" key={`${item.task_id}:${item.summary}`}>
        <div className="card-meta"><span>{item.contest_date}</span><span>{item.contest}</span></div>
        <h3>{item.summary}</h3>
        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title || item.task_id} ↗</a>
      </article>)}</div>}
    </section>
    {!loading && !error && result.total > 20 && <nav className="pagination" aria-label="検索結果ページ">
      <button disabled={page === 1} onClick={() => setPage(page - 1)}>前へ</button>
      <span>{page} / {Math.ceil(result.total / 20)}</span>
      <button disabled={page * 20 >= result.total} onClick={() => setPage(page + 1)}>次へ</button>
    </nav>}
    <footer>要約はAIが生成しています。内容はリンク先のAtCoderの問題文をご確認ください。</footer>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
