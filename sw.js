const CACHE = 'brief-v16';
const DATA = 'brief-data'; // Stories and prices for offline use. Unlike CACHE, it stays when the app is updated.
const ASSETS = ['./', 'lock.js?v=3', 'notify.js?v=1', 'manifest.webmanifest', 'icons/icon.svg', 'icons/apple-touch-icon.png', 'icons/icon-192.png', 'icons/icon-512.png'];
const LIVE = 'https://raw.githubusercontent.com/victor-v-lin/Brief/data/';

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS.map(a => new Request(a, { cache: 'reload' })))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  // Other apps share this github.io address, so only touch caches that belong to Brief.
  e.waitUntil((async () => {
    const old = (await caches.keys()).filter(k => k.startsWith('brief-') && k !== CACHE && k !== DATA), data = await caches.open(DATA);
    for (const k of old) {
      const c = await caches.open(k); // Until v15 the data was kept in here too, so bring it along.
      for (const r of await c.keys()) if (/\/data\/(meta|news|assets|stocks|history|signals)\.json$/.test(r.url) && r.url.startsWith(LIVE) && !await data.match(r)) await data.put(r, await c.match(r));
      await caches.delete(k);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', e => {
  if (new URL(e.request.url).pathname.endsWith('/privacy.html')) return; // A page of its own, always read fresh.
  const url = new URL(e.request.url), live = url.href.startsWith(LIVE);
  if (e.request.method !== 'GET' || (url.origin !== location.origin && !live)) return;
  // The ?v= part of a data address changes with each update. One copy is kept, for offline use.
  const key = e.request.mode === 'navigate' ? './' : live ? url.href.split('?')[0] : e.request, store = live ? DATA : CACHE;
  const cached = () => caches.match(key, { ignoreSearch: true, cacheName: store });
  const fetched = fetch(e.request).then(res => [res, res.ok && res.clone()]);
  const online = fetched.then(([res]) => res);
  e.waitUntil(fetched.then(([, copy]) => copy && caches.open(store).then(c => c.put(key, copy))).catch(() => {}));
  // A saved copy says so, which is how the app knows it is offline.
  const saved = async () => { const hit = await cached(); return hit ? new Response(hit.body, { headers: { 'content-type': 'application/json', 'x-brief-saved': '1' } }) : Response.error(); };
  if (live && !url.pathname.includes('/full/')) e.respondWith(online.catch(saved));
  else {
    // The network comes first so updates show right away, but a slow connection only gets 2.5 seconds.
    const slow = new Promise(r => setTimeout(r, 2500)).then(cached).then(hit => hit || online);
    e.respondWith(Promise.race([online, slow]).catch(async () => (await cached()) || Response.error()));
  }
});

// Saves these whole stories for offline reading and drops the rest. They are small: all of them come to about half a megabyte.
async function keepStories(ids) {
  const c = await caches.open(DATA), want = new Set(ids.filter(id => /^\w{1,40}$/.test(id)).slice(0, 120).map(id => `${LIVE}full/${id}.json`));
  for (const r of await c.keys()) if (r.url.startsWith(LIVE + 'full/') && !want.delete(r.url)) await c.delete(r);
  const left = [...want];
  await Promise.all([1, 2, 3, 4].map(async () => { for (let u; (u = left.shift());) try { const r = await fetch(u); if (r.ok) await c.put(u, r); } catch (_) {} }));
}
const PREFS = new URL('offline-prefs', registration.scope).href;
self.addEventListener('message', e => {
  const d = e.data || {};
  if (d.prefs) e.waitUntil(caches.open(DATA).then(c => c.put(PREFS, new Response(JSON.stringify(d.prefs)))));
  if (Array.isArray(d.keep)) e.waitUntil(keepStories(d.keep).then(() => e.source?.postMessage({ kept: true })));
});

// The daily notification carries the top headline. It is picked here, on the device, because the sender
// can't see anyone's topics or muted words. If the news can't be reached in time, the plain text shows.
async function daily(d) {
  const show = (body, go) => registration.showNotification('Your daily brief', { body, tag: 'daily', renotify: true, icon: new URL('icons/icon-192.png', registration.scope).href, data: { go } });
  let news, copies, p = {};
  try {
    const c = await caches.open(DATA), get = f => fetch(`${LIVE}${f}.json?t=${Math.floor(Date.now() / 6e4)}`, { cache: 'no-cache', signal: AbortSignal.timeout(6000) }).then(async r => { if (!r.ok) throw 0; return [f, r.clone(), await r.json()]; });
    p = await (await c.match(PREFS))?.json() || {};
    copies = await Promise.all(['news', 'meta'].map(get)); news = copies[0][2];
    const ok = news.filter(n => (!p.follow || p.follow.includes(n.c)) && !(p.mute || []).some(m => `${n.t} ${n.s}`.toLowerCase().includes(m.toLowerCase())));
    const top = ok.find(n => !n.f && n.c !== 'bay') || ok[0];
    await show(top.t, '#brief-' + top.id);
  } catch (_) { return show(d.body || 'Your daily brief is ready.', '#brief'); }
  // Then the morning's stories are saved, ready for a train or a plane.
  try {
    const c = await caches.open(DATA);
    for (const [f, r] of copies) await c.put(`${LIVE}${f}.json`, r);
    await keepStories([...news.filter(n => n.f).map(n => n.id), ...(p.keep || [])]);
  } catch (_) {}
}

// Notifications, sent from the Brief repo (notify/). Tapping one opens the app at the right place.
self.addEventListener('push', e => {
  let d = {};
  try { d = e.data.json(); } catch (_) {}
  if (d.tag === 'daily') return e.waitUntil(daily(d));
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
