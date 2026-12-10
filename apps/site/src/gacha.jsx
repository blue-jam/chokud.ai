import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { drawCard } from './gacha-random.js';
import { API_URL, CardImage, cardPageUrl, rarityNames } from './gacha-cards.jsx';
import './gacha.css';

function shareUrl(card) {
  const text = `高橋くんガチャで【${rarityNames[card.rarity]}】${card.title} を引きました！ #高橋くんガチャ`;
  const url = new URL('https://twitter.com/intent/tweet');
  url.searchParams.set('text', text);
  url.searchParams.set('url', new URL(cardPageUrl(card), window.location.href).href);
  return url.toString();
}

function App() {
  const [catalog, setCatalog] = useState(null);
  const [loadState, setLoadState] = useState('loading');
  const [drawn, setDrawn] = useState(null);
  const [count, setCount] = useState(0);
  const resultRef = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(new URL('/api/cards', API_URL), { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (!Array.isArray(data.cards) || data.cards.length === 0 || !data.weights) throw new Error('Invalid catalog');
        setCatalog(data);
        setLoadState('ready');
      })
      .catch((error) => { if (error.name !== 'AbortError') setLoadState('error'); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (count > 0) resultRef.current?.scrollIntoView({ block: 'start' });
  }, [count]);

  function draw() {
    if (!catalog) return;
    setDrawn(drawCard(catalog));
    setCount((previous) => previous + 1);
  }

  return <main className="gacha-shell">
    <header className="gacha-header">
      <a className="brand" href="../index.html">chokud.ai</a>
      <a href="./index.html">ページ一覧</a>
    </header>
    <section className={`gacha-intro${drawn ? ' has-result' : ''}`}>
      <p className="eyebrow">ATCODER × TAKAHASHI</p>
      <h1>高橋くんガチャ</h1>
      <p>高橋くんが登場する問題から、1枚をランダムに引けます。回数制限はありません。</p>
      <button type="button" onClick={draw} disabled={loadState !== 'ready'}>ガチャを引く</button>
      <a className="catalog-link" href="./takahashi-actions.html">高橋くんの行動を探す →</a>
      {loadState === 'loading' && <p role="status">カードを読み込み中…</p>}
      {loadState === 'error' && <p role="alert">カードを読み込めませんでした。ページを再読み込みしてください。</p>}
      <span className="draw-count">この画面で {count} 回引きました</span>
    </section>
    <section className="draw-result" ref={resultRef} aria-live="polite" aria-atomic="true">
      {drawn ? <>
        <article className="draw-card" key={`${drawn.task_id}-${count}`}>
        <p className={`draw-rarity rarity-${drawn.rarity}`}>{rarityNames[drawn.rarity]}</p>
        <CardImage card={drawn} loading="eager" />
        <p className="draw-contest">{drawn.contest}　{drawn.contest_date}</p>
        <h2>{drawn.title}</h2>
        <p className="draw-summary">{drawn.short_summary}</p>
        <div className="draw-actions">
          <a href={cardPageUrl(drawn)}>このカードを見る →</a>
          <a href={drawn.url} target="_blank" rel="noopener noreferrer">AtCoderで問題を見る ↗</a>
        </div>
        </article>
        <div className="draw-repeat-actions">
          <a className="share-button" href={shareUrl(drawn)} target="_blank" rel="noopener noreferrer">𝕏 結果をシェア ↗</a>
          <button className="draw-again-button" type="button" onClick={draw}>続けて引く</button>
        </div>
      </> : <p className="draw-placeholder">ボタンを押すとカードがここに表示されます。</p>}
    </section>
    {catalog && <p className="gacha-note">排出率: {Object.entries(catalog?.weights ?? {}).map(([rarity, weight]) => `${rarityNames[rarity]} ${weight / 100}%`).join('・')}。各レア度内は等確率です。</p>}
    <p className="gacha-note">内容は出典の問題文で確認してください。抽選履歴は保存しません。</p>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
