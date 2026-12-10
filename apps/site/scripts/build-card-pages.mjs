import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const site = resolve(import.meta.dirname, '..');
const pages = resolve(site, 'dist/pages');
const cardsDir = resolve(pages, 'cards');
const template = await readFile(resolve(pages, 'takahashi-card.html'), 'utf8');
const catalog = JSON.parse(await readFile(resolve(site, 'dist/assets/gacha-cards.json'), 'utf8'));
if (catalog.mode !== 'published' || !Array.isArray(catalog.cards)) {
  throw new Error('Invalid published card catalog');
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[character]);
}

const titleTag = '<title>高橋くんのカード | chokud.ai</title>';
const descriptionTag = '<meta name="description" content="高橋くんガチャのカードの詳細ページです。" />';
if (!template.includes(titleTag) || !template.includes(descriptionTag)) {
  throw new Error('Card page template has changed');
}

await mkdir(cardsDir, { recursive: true });
for (const card of catalog.cards) {
  if (!/^[A-Za-z0-9_-]+$/.test(card.task_id)) throw new Error(`Invalid card ID: ${card.task_id}`);
  const pageUrl = `https://chokud.ai/pages/cards/${card.task_id}.html`;
  const imageUrl = `https://images.chokud.ai/card-images-webp-v2/${card.task_id}.webp`;
  const title = `${card.title} | 高橋くんガチャ`;
  const description = card.description;
  const imageAlt = `${card.title}のカード画像`;
  const meta = [
    `<link rel="canonical" href="${escapeHtml(pageUrl)}" />`,
    '<meta property="og:type" content="article" />',
    `<meta property="og:url" content="${escapeHtml(pageUrl)}" />`,
    `<meta property="og:title" content="${escapeHtml(title)}" />`,
    `<meta property="og:description" content="${escapeHtml(description)}" />`,
    `<meta property="og:image" content="${escapeHtml(imageUrl)}" />`,
    `<meta property="og:image:alt" content="${escapeHtml(imageAlt)}" />`,
    '<meta name="twitter:card" content="summary_large_image" />',
    `<meta name="twitter:title" content="${escapeHtml(title)}" />`,
    `<meta name="twitter:description" content="${escapeHtml(description)}" />`,
    `<meta name="twitter:image" content="${escapeHtml(imageUrl)}" />`,
    `<meta name="twitter:image:alt" content="${escapeHtml(imageAlt)}" />`,
  ].join('\n    ');
  const html = template
    .replace(titleTag, `<title>${escapeHtml(title)} | chokud.ai</title>`)
    .replace(descriptionTag, `<meta name="description" content="${escapeHtml(description)}" />\n    ${meta}`);
  await writeFile(resolve(cardsDir, `${card.task_id}.html`), html);
}

console.log(`Generated ${catalog.cards.length} shareable card pages`);
