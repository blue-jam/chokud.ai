export function randomIndex(length) {
  if (!Number.isSafeInteger(length) || length < 1 || length > 0xffffffff) {
    throw new RangeError('カード数が不正です');
  }
  const ceiling = 0x100000000;
  const limit = ceiling - (ceiling % length);
  const value = new Uint32Array(1);
  do {
    crypto.getRandomValues(value);
  } while (value[0] >= limit);
  return value[0] % length;
}

export function drawCard(catalog, choose = randomIndex) {
  if (catalog.mode === 'preview') return catalog.cards[choose(catalog.cards.length)];
  const roll = choose(10000);
  let boundary = 0;
  for (const rarity of ['normal', 'rare', 'sr', 'ssr']) {
    boundary += catalog.weights[rarity];
    if (roll < boundary) {
      const matching = catalog.cards.filter((card) => card.rarity === rarity);
      return matching[choose(matching.length)];
    }
  }
  throw new Error('排出率の合計が不正です');
}
