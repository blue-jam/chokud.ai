import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { CardImage, rarityNames } from './gacha-cards.jsx';
import './gacha.css';

function App() {
  const [catalog, setCatalog] = useState(null);
  const [error, setError] = useState(false);
  const pageId = /^\/pages\/cards\/([A-Za-z0-9_-]+)\.html$/.exec(window.location.pathname);
  const id = pageId ? pageId[1] : new URLSearchParams(window.location.search).get('id');

  useEffect(() => {
    const controller = new AbortController();
    fetch('/assets/gacha-cards.json', { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (!Array.isArray(data.cards) || data.mode !== 'published') throw new Error('Invalid catalog');
        setCatalog(data);
      })
      .catch((reason) => { if (reason.name !== 'AbortError') setError(true); });
    return () => controller.abort();
  }, []);

  const card = catalog?.cards.find((item) => item.task_id === id);
  return <main className="gacha-shell card-page">
    <header className="gacha-header">
      <a className="brand" href="/index.html">chokud.ai</a>
      <a href="/pages/index.html">ページ一覧</a>
    </header>
    <nav className="card-page-nav" aria-label="カードページの移動">
      <a href="/pages/takahashi-actions.html">← 図鑑に戻る</a>
      <a href="/pages/takahashi-gacha.html">ガチャへいく →</a>
    </nav>
    {!catalog && !error && <p role="status">カードを読み込み中…</p>}
    {error && <p role="alert">カードを読み込めませんでした。ページを再読み込みしてください。</p>}
    {catalog && !card && <p role="status">指定されたカードは見つかりませんでした。</p>}
    {card && <article className="draw-card">
      <p className={`draw-rarity rarity-${card.rarity}`}>{rarityNames[card.rarity]}</p>
      <CardImage card={card} loading="eager" />
      <p className="draw-contest">{card.contest}　{card.contest_date}</p>
      <h1>{card.title}</h1>
      <p className="draw-summary">{card.description}</p>
      <a href={card.url} target="_blank" rel="noopener noreferrer">AtCoderで問題を見る ↗</a>
    </article>}
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
