import assert from 'node:assert/strict';
import test from 'node:test';
import { drawCard } from './gacha-random.js';

test('published weights select each rarity at its boundary', () => {
  const cards = ['normal', 'rare', 'sr', 'ssr'].map((rarity) => ({ task_id: rarity, rarity }));
  const catalog = { mode: 'published', cards, weights: { normal: 7000, rare: 2200, sr: 700, ssr: 100 } };
  for (const [roll, expected] of [[0, 'normal'], [6999, 'normal'], [7000, 'rare'],
                                   [9199, 'rare'], [9200, 'sr'], [9899, 'sr'], [9900, 'ssr']]) {
    const values = [roll, 0];
    assert.equal(drawCard(catalog, () => values.shift()).rarity, expected);
  }
});

test('preview uses uniform draw among source cards', () => {
  const cards = [{ task_id: 'a' }, { task_id: 'b' }];
  assert.equal(drawCard({ mode: 'preview', cards }, () => 1), cards[1]);
});
