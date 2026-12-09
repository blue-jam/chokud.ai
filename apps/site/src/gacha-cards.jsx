import React from 'react';

export const rarityNames = { normal: 'ノーマル', rare: 'レア', sr: 'SR', ssr: 'SSR' };
export const imageBaseUrl = 'https://images.chokud.ai/card-images-webp-v2/';

export function cardImageUrl(card) {
  return `${imageBaseUrl}${encodeURIComponent(card.task_id)}.webp`;
}

export function cardPageUrl(card) {
  return `./takahashi-card.html?id=${encodeURIComponent(card.task_id)}`;
}

export function CardImage({ card, loading = 'lazy' }) {
  return <img className="card-image" src={cardImageUrl(card)} alt={`${card.description}のカード画像`}
    loading={loading} decoding="async" />;
}
