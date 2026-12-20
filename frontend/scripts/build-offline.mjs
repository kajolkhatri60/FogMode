import {
  readFile,
  writeFile,
} from 'node:fs/promises';

import { createHash } from 'node:crypto';

const manifest = JSON.parse(
  await readFile('dist/.vite/manifest.json', 'utf8'),
);

const files = new Set(['/index.html']);
const visited = new Set();

function include(key) {
  if (visited.has(key)) return;

  visited.add(key);

  const chunk = manifest[key];

  if (!chunk) {
    throw new Error('Missing build chunk: ' + key);
  }

  files.add('/' + chunk.file);

  for (const file of chunk.css || []) {
    files.add('/' + file);
  }

  for (const dependency of chunk.imports || []) {
    include(dependency);
  }
}

const entry = Object.keys(manifest).find(
  key => manifest[key].isEntry,
);

const active = Object.keys(manifest).find(
  key => key.endsWith('/ActiveJourneyPage.tsx'),
);

if (!entry || !active) {
  throw new Error(
    'Cannot identify offline dashboard assets.',
  );
}

include(entry);
include(active);
const navigation = Object.keys(manifest).find(
  key => key.endsWith('/StationMapPage.tsx')
);
if (!navigation) throw new Error('Missing station navigation assets.');
include(navigation);

const paths = [...files].sort();

const version = createHash('sha256')
  .update(JSON.stringify(paths))
  .update(await readFile('dist/index.html'))
  .digest('hex')
  .slice(0, 16);

await writeFile(
  'dist/fogmode-offline.js',
  `
const CACHE = 'fogmode-shell-${version}';
const FILES = ${JSON.stringify(paths)};

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(FILES))
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(
        keys.filter(key =>
          key.startsWith('fogmode-shell-') &&
          key !== CACHE
        ).map(key => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);

  if (
    request.method !== 'GET' ||
    url.origin !== self.location.origin
  ) return;

  // API responses and private sharing links
  // are deliberately not cached here.

  if (
    request.mode === 'navigate' &&
    ['/active', '/stations'].includes(url.pathname)
  ) {
    event.respondWith((async () => {
      const controller = new AbortController();

      const timer = setTimeout(
        () => controller.abort(),
        4000
      );

      try {
        return await fetch(request, {
          signal: controller.signal
        });
      } catch (error) {
        const cache = await caches.open(CACHE);
        const cached = await cache.match('/index.html');

        if (cached) return cached;

        throw error;
      } finally {
        clearTimeout(timer);
      }
    })());

    return;
  }

  if (
    url.pathname.startsWith('/assets/') &&
    FILES.includes(url.pathname)
  ) {
    event.respondWith(
      caches.open(CACHE).then(async cache =>
        await cache.match(url.pathname) ||
        fetch(request)
      )
    );
  }
});
`,
);

console.log(
  'Offline dashboard shell:',
  paths.length,
  'static assets',
);
