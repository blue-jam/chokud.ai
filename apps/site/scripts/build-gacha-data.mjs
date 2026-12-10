import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const site = resolve(import.meta.dirname, '..');
const source = resolve(site, '../actions/data/actions.json');
const catalogSource = resolve(site, '../actions/data/gacha-catalog.json');
const destination = resolve(site, 'legacy/assets/gacha-cards.json');
const actions = JSON.parse(await readFile(source, 'utf8'));
if (!Array.isArray(actions)) throw new Error('actions.json must be an array');

const seen = new Set();
const debutTasks = new Set(['arc002_1', 'arc002_2', 'arc002_3', 'arc002_4',
  'abc002_1', 'abc002_2', 'abc002_3', 'abc002_4',
  'agc001_a', 'agc001_b', 'agc001_d', 'agc001_e', 'ahc001_a']);
const cards = actions.map((action) => {
  const { task_id, title, url, contest, contest_date } = action;
  const description = action.short_summary || action.summary;
  if ([task_id, title, description, url, contest_date].some((value) => typeof value !== 'string' || !value)) {
    throw new Error(`Incomplete action: ${task_id}`);
  }
  if (seen.has(task_id) || !url.startsWith('https://atcoder.jp/contests/')) {
    throw new Error(`Duplicate task or invalid URL: ${task_id}`);
  }
  seen.add(task_id);
  return { task_id, title, description, url, contest: contest || '', contest_date };
});

const sourceCatalog = JSON.parse(await readFile(catalogSource, 'utf8'));
if (!sourceCatalog || !Array.isArray(sourceCatalog.cards) || !sourceCatalog.version) {
  throw new Error('Invalid gacha catalog');
}
const sourceById = new Map(cards.map((card) => [card.task_id, card]));
const catalogById = new Map();
for (const card of sourceCatalog.cards) {
  if (catalogById.has(card.task_id) || !sourceById.has(card.task_id)) {
    throw new Error(`Unknown or duplicate catalog card: ${card.task_id}`);
  }
  if (!['normal', 'rare', 'sr', 'ssr'].includes(card.rarity)
      || typeof card.description !== 'string' || !card.description.trim()
      || (debutTasks.has(card.task_id) && card.rarity !== 'ssr')
      || card.source_url !== sourceById.get(card.task_id).url
      || card.description !== sourceById.get(card.task_id).description) {
    throw new Error(`Invalid catalog card: ${card.task_id}`);
  }
  catalogById.set(card.task_id, card);
}
if (catalogById.size !== cards.length) throw new Error('Catalog is incomplete');
const published = cards.map((base) => {
  const card = catalogById.get(base.task_id);
  return { ...base, description: card.description, rarity: card.rarity };
});
const weights = { normal: 7000, rare: 2200, sr: 700, ssr: 100 };
for (const rarity of Object.keys(weights)) {
  if (!published.some((card) => card.rarity === rarity)) throw new Error(`No published ${rarity} cards`);
}
const catalog = { mode: 'published', version: sourceCatalog.version, weights, cards: published };

await writeFile(destination, JSON.stringify(catalog));
console.log(`Prepared ${cards.length} gacha cards (${catalog.mode})`);
