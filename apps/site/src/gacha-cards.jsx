import React, { useState } from 'react';

export const rarityNames = { normal: 'ノーマル', rare: 'レア', sr: 'SR', ssr: 'SSR' };
export const imageBaseUrl = 'https://images.chokud.ai/card-images-webp-v2/';

export function cardImageUrl(card) {
  return `${imageBaseUrl}${encodeURIComponent(card.task_id)}.webp`;
}

export function cardPageUrl(card) {
  return `/pages/cards/${encodeURIComponent(card.task_id)}.html`;
}

export function CardImage({ card, loading = 'lazy' }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return <div className="card-image card-image-placeholder" role="img"
      aria-label={`${card.title}のカード画像を読み込めませんでした`}>
      <span>高橋くんカード</span><strong>{card.title}</strong><small>画像を読み込めませんでした</small>
    </div>;
  }
  return <img className="card-image" src={cardImageUrl(card)} alt={`${card.description}のカード画像`}
    loading={loading} decoding="async" onError={() => setFailed(true)} />;
}
