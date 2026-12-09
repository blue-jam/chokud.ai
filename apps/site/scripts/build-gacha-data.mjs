import { readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';

const site = resolve(import.meta.dirname, '..');
const source = resolve(site, '../actions/data/actions.json');
const approvedSource = resolve(site, '../actions/data/gacha-catalog.json');
const previewRaritiesSource = resolve(site, '../actions/data/gacha-preview-rarities.json');
const destination = resolve(site, 'legacy/assets/gacha-cards.json');
const actions = JSON.parse(await readFile(source, 'utf8'));
if (!Array.isArray(actions)) throw new Error('actions.json must be an array');

const seen = new Set();
const debutTasks = new Set(['codefestival_2015_qualB_b', 'codefestival_2015_qualB_c',
  'abc034_a', 'abc034_c', 'arc060_a', 'arc060_c', 'agc001_a', 'agc001_b', 'agc001_d', 'agc001_e', 'ahc001_a']);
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

const previewRarities = JSON.parse(await readFile(previewRaritiesSource, 'utf8'));
if (Object.keys(previewRarities).length !== cards.length
    || cards.some((card) => !['normal', 'rare', 'sr', 'ssr'].includes(previewRarities[card.task_id]))) {
  throw new Error('Preview rarities must cover every card');
}
let catalog = { mode: 'preview', cards: cards.map((card) => ({ ...card, rarity: previewRarities[card.task_id] })) };
if (existsSync(approvedSource)) {
  const approved = JSON.parse(await readFile(approvedSource, 'utf8'));
  if (!approved || !Array.isArray(approved.cards) || !approved.version) {
    throw new Error('Invalid approved gacha catalog');
  }
  const sourceById = new Map(cards.map((card) => [card.task_id, card]));
  const approvedById = new Map();
  for (const card of approved.cards) {
    if (approvedById.has(card.task_id) || !sourceById.has(card.task_id)) {
      throw new Error(`Unknown or duplicate approved card: ${card.task_id}`);
    }
    if (card.review_status !== 'approved' || !['normal', 'rare', 'sr', 'ssr'].includes(card.rarity)
        || typeof card.description !== 'string' || !card.description.trim()
        || (debutTasks.has(card.task_id) && card.rarity !== 'ssr')
        || card.source_url !== sourceById.get(card.task_id).url) {
      throw new Error(`Invalid approved card: ${card.task_id}`);
    }
    approvedById.set(card.task_id, card);
  }
  if (approvedById.size !== cards.length) throw new Error('Approved catalog is incomplete');
  const published = cards.map((base) => {
    const card = approvedById.get(base.task_id);
    return { ...base, description: card.description, rarity: card.rarity };
  });
  const weights = { normal: 7000, rare: 2200, sr: 700, ssr: 100 };
  for (const rarity of Object.keys(weights)) {
    if (!published.some((card) => card.rarity === rarity)) throw new Error(`No approved ${rarity} cards`);
  }
  catalog = { mode: 'published', version: approved.version, weights, cards: published };
}

await writeFile(destination, JSON.stringify(catalog));
console.log(`Prepared ${cards.length} gacha cards (${catalog.mode})`);
