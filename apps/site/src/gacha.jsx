import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { drawCard } from './gacha-random.js';
import './gacha.css';

const rarityNames = { normal: 'ノーマル', rare: 'レア', sr: 'SR', ssr: 'SSR' };

function shareUrl(card) {
  const text = `高橋くんガチャで【${rarityNames[card.rarity]}】${card.title} を引きました！`;
  const url = new URL('https://twitter.com/intent/tweet');
  url.searchParams.set('text', text);
  url.searchParams.set('url', window.location.href);
  return url.toString();
}

function App() {
  const [catalog, setCatalog] = useState(null);
  const [loadState, setLoadState] = useState('loading');
  const [drawn, setDrawn] = useState(null);
  const [count, setCount] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/assets/gacha-cards.json', { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((data) => {
        if (!Array.isArray(data.cards) || data.cards.length === 0 || !['preview', 'published'].includes(data.mode)) throw new Error('Invalid catalog');
        setCatalog(data);
        setLoadState('ready');
      })
      .catch((error) => { if (error.name !== 'AbortError') setLoadState('error'); });
    return () => controller.abort();
  }, []);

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
    <section className="gacha-intro">
      <p className="eyebrow">ATCODER × TAKAHASHI</p>
      <h1>高橋くんガチャ</h1>
      <p>高橋くんが登場する問題から、1枚をランダムに引けます。回数制限はありません。</p>
      <button type="button" onClick={draw} disabled={loadState !== 'ready'}>ガチャを引く</button>
      {loadState === 'loading' && <p role="status">カードを読み込み中…</p>}
      {loadState === 'error' && <p role="alert">カードを読み込めませんでした。ページを再読み込みしてください。</p>}
      <span className="draw-count">この画面で {count} 回引きました</span>
    </section>
    <section className="draw-result" aria-live="polite" aria-atomic="true">
      {drawn ? <article className="draw-card" key={`${drawn.task_id}-${count}`}>
        <p className="draw-label">引いたカード</p>
        <p className={`draw-rarity rarity-${drawn.rarity}`}>レア度: {rarityNames[drawn.rarity]}</p>
        <p className="draw-contest">{drawn.contest}　{drawn.contest_date}</p>
        <h2>{drawn.title}</h2>
        <p className="draw-summary">{drawn.description}</p>
        <div className="draw-actions">
          <a href={drawn.url} target="_blank" rel="noopener noreferrer">AtCoderで問題を見る ↗</a>
          <a className="share-button" href={shareUrl(drawn)} target="_blank" rel="noopener noreferrer">𝕏 Xで結果をシェア ↗</a>
        </div>
      </article> : <p className="draw-placeholder">ボタンを押すとカードがここに表示されます。</p>}
    </section>
    {catalog?.mode === 'published' ? <p className="gacha-note">排出率: ノーマル 70%・レア 22%・SR 7%・SSR 1%。各レア度内は等確率です。</p>
      : <p className="gacha-note">現在は目録の審査中です。{catalog?.cards.length ?? '公開中の'} 種から等確率で抽選するプレビューを表示しています。</p>}
    <p className="gacha-note">内容は出典の問題文で確認してください。抽選履歴は保存しません。</p>
  </main>;
}

createRoot(document.getElementById('root')).render(<App />);
