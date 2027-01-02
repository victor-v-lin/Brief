const CACHE = 'brief-v10';
const ASSETS = ['./', 'manifest.webmanifest', 'icons/icon.svg', 'icons/apple-touch-icon.png', 'icons/icon-192.png', 'icons/icon-512.png'];
const LIVE = 'https://raw.githubusercontent.com/victor-v-lin/Brief/data/';

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS.map(a => new Request(a, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  // Other apps share this github.io address, so only touch caches that belong to Brief.
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith('brief-') && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url), live = url.href.startsWith(LIVE);
  if (e.request.method !== 'GET' || (url.origin !== location.origin && !live)) return;
  // The ?v= part of a data address changes with each update. One copy is kept, for offline use.
  const key = e.request.mode === 'navigate' ? './' : live ? LIVE + url.pathname.split('/').pop() : e.request;
  const cached = () => caches.match(key, { ignoreSearch: true, cacheName: CACHE });
  const fetched = fetch(e.request).then(res => [res, res.ok && res.clone()]);
  const online = fetched.then(([res]) => res);
  e.waitUntil(fetched.then(([, copy]) => copy && caches.open(CACHE).then(c => c.put(key, copy))).catch(() => {}));
  if (live) e.respondWith(online.catch(async () => (await cached()) || Response.error()));
  else {
    // The network comes first so updates show right away, but a slow connection only gets 2.5 seconds.
    const slow = new Promise(r => setTimeout(r, 2500)).then(cached).then(hit => hit || online);
    e.respondWith(Promise.race([online, slow]).catch(async () => (await cached()) || Response.error()));
  }
});
