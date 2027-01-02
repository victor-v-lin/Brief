const CACHE = 'brief-v13';
const ASSETS = ['./', 'lock.js?v=2', 'notify.js?v=1', 'manifest.webmanifest', 'icons/icon.svg', 'icons/apple-touch-icon.png', 'icons/icon-192.png', 'icons/icon-512.png'];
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
  if (new URL(e.request.url).pathname.endsWith('/privacy.html')) return; // A page of its own, always read fresh.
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

// Notifications, sent from the Brief repo (notify/). Tapping one opens the app at the right place.
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (_) {}
  e.waitUntil(registration.showNotification(d.title || 'Brief', { body: d.body || '', tag: d.tag || undefined, renotify: Boolean(d.tag), icon: new URL('icons/icon-192.png', registration.scope).href, data: { go: d.go } }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const go = String(e.notification.data?.go || ''), hash = go[0] === '#' ? go : '';
  e.waitUntil((async () => {
    const open = (await clients.matchAll({ type: 'window', includeUncontrolled: true })).find(c => c.url.startsWith(registration.scope));
    if (!open) return clients.openWindow(registration.scope + hash);
    await open.focus();
    if (hash) open.postMessage({ vlinGo: hash });
  })());
});
