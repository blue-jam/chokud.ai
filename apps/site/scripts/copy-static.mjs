import { cp, mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';

const site = resolve(import.meta.dirname, '..');
const legacy = resolve(site, 'legacy');
const dist = resolve(site, 'dist');
await mkdir(resolve(dist, 'pages'), { recursive: true });
await cp(resolve(legacy, 'index.html'), resolve(dist, 'index.html'));
await cp(resolve(legacy, 'CNAME'), resolve(dist, 'CNAME'));
await cp(resolve(legacy, 'assets'), resolve(dist, 'assets'), {
  recursive: true,
  filter: (source) => !source.endsWith('/.DS_Store'),
});
for (const page of ['index.html', 'chokudai-shooter.html', 'chokudai-jump.html']) {
  await cp(resolve(legacy, 'pages', page), resolve(dist, 'pages', page));
}
