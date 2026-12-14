// Keeps the reader working offline. Bump VERSION after changing the app files so phones get the update.
// Chapters are saved the first time they are opened, so read once online and they work offline later.
const VERSION = 'lesen-v2';
const SHELL = ['./', './index.html', './manifest.webmanifest', './icon.svg', './icon-180.png', './icon-192.png', './icon-512.png', './books/index.json'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== location.origin) return;
  const url = new URL(e.request.url);
  const isBookData = url.pathname.includes('/books/') && !url.pathname.endsWith('/index.json');
  if (isBookData) {
    // the saved copy at once, and a fresh one for next time
    e.respondWith(caches.open(VERSION).then(async c => {
      const hit = await c.match(e.request);
      const fresh = fetch(e.request).then(res => { if (res.ok) c.put(e.request, res.clone()); return res; });
      if (hit) { fresh.catch(() => {}); return hit; }
      return fresh;
    }));
    return;
  }
  // app and book list: network first, the saved copy when offline
  e.respondWith(
    fetch(e.request)
      .then(res => { const copy = res.clone(); caches.open(VERSION).then(c => c.put(e.request, copy)); return res; })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
