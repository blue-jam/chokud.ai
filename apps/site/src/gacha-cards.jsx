import React, { useState } from 'react';

export const rarityNames = { normal: 'ノーマル', rare: 'レア', sr: 'SR', ssr: 'SSR' };
export const API_URL = import.meta.env.DEV
  ? window.location.origin
  : (import.meta.env.VITE_API_URL || 'http://localhost:8000');

export function cardPageUrl(card) {
  const id = encodeURIComponent(card.task_id);
  return import.meta.env.DEV ? `/pages/takahashi-card.html?id=${id}` : `/pages/cards/${id}.html`;
}

export function CardImage({ card, loading = 'lazy' }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return <div className="card-image card-image-placeholder" role="img"
      aria-label={`${card.title}のカード画像を読み込めませんでした`}>
      <span>高橋くんカード</span><strong>{card.title}</strong><small>画像を読み込めませんでした</small>
    </div>;
  }
  return <img className="card-image" src={card.image_url} alt={`${card.short_summary}のカード画像`}
    loading={loading} decoding="async" onError={() => setFailed(true)} />;
}
