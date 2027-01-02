// Decides who hears about what. Say and Altar leave a short slip in users/{uid}/notify_outbox when something happens.
// A slip is only a hint: everything in it is checked against the real chat or prayer before anyone is told.
const DAY = 864e5;
const HOSTS = /(^|\.)(push\.apple\.com|fcm\.googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com)$/;
const REMIND = {
  cedar: { en: ['Cedar', 'Today’s story is ready.'], zh: ['Cedar', '今天的故事準備好了。'], go: '#/today' },
  altar: { en: ['Altar', 'Time to pray. Your friends’ requests are here.'], go: '#/pray' },
  lambfold: { en: ['Lambfold', 'Story time! Tonight’s story is ready.'], zh: ['Lambfold', '故事時間到了！今晚的故事準備好了。'], go: '#tonight' },
  brief: { en: ['Brief', 'Your daily brief is ready.'], go: '#today' }
};
const ms = t => typeof t === 'number' ? t : t?.toMillis?.() ?? 0;
const text = (v, max, other) => (typeof v === 'string' ? v.replace(/\s+/g, ' ').trim().slice(0, max) : '') || other;
const isId = v => typeof v === 'string' && /^[A-Za-z0-9_-]{1,200}$/.test(v);

export function validDevice(d) {
  try {
    const u = new URL(d.endpoint);
    return u.protocol === 'https:' && !u.port && HOSTS.test(u.hostname) && typeof d.p256dh === 'string' && typeof d.auth === 'string' && ['say', 'altar', 'cedar', 'lambfold', 'brief', 'afoot'].includes(d.app);
  } catch { return false; }
}
// The date and time on the person's own clock.
export function local(now, tz) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(now).map(x => [x.type, x.value]));
  return { date: `${p.year}-${p.month}-${p.day}`, mins: +p.hour * 60 + +p.minute };
}
// Due for three hours from the time they picked. Later than that, today is skipped.
export function due(d, now) {
  if (!REMIND[d.app] || !d.on?.daily || !/^([01]\d|2[0-3]):[0-5]\d$/.test(d.time || '')) return '';
  let t; try { t = local(now, d.tz); } catch { return ''; }
  const [h, m] = d.time.split(':').map(Number), late = t.mins - (h * 60 + m), key = `${t.date} ${d.time}`;
  return late >= 0 && late < 180 && d.sent !== key ? key : '';
}

// Afoot plan reminders: the app stores only the times. Due from 5 minutes early to 3 hours late, each sent once.
export function planTimes(d, now) {
  if (d.app !== 'afoot' || !d.on?.plans || typeof d.due !== 'string') return [];
  return [...new Set(d.due.slice(0, 2000).split(',').map(Number))].filter(t => t > (d.dueSent || 0) && t <= now + 3e5 && t > now - 108e5).sort((a, b) => a - b).slice(-5);
}
// Afoot weekend ideas: Thursdays from 6 to 9 PM on the person's own clock.
export function weekendDue(d, now) {
  if (d.app !== 'afoot' || !d.on?.weekend) return '';
  let t; try { t = local(now, d.tz); } catch { return ''; }
  return new Date(t.date + 'T12:00Z').getUTCDay() === 4 && t.mins >= 1080 && t.mins < 1260 && d.sent !== t.date ? t.date : '';
}

export async function run({ db, push, prices, now }) {
  const stats = { slips: 0, sent: 0, gone: 0, failed: 0 };
  const devices = new Map();
  for (const s of (await db.collectionGroup('notify_devices').get()).docs) {
    const uid = s.ref.parent.parent?.id, d = s.data();
    if (!/^users\/[^/]+\/notify_devices\/[^/]+$/.test(s.ref.path) || !validDevice(d)) continue;
    const list = devices.get(uid) || devices.set(uid, []).get(uid);
    if (list.length < 20) list.push({ ref: s.ref, ...d });
  }
  const tell = async (d, payload, ttl) => {
    try { await push({ endpoint: d.endpoint, keys: { p256dh: d.p256dh, auth: d.auth } }, payload, ttl); stats.sent++; return true; }
    catch (e) {
      if (e.statusCode === 404 || e.statusCode === 410) { stats.gone++; await d.ref.delete().catch(() => {}); } else stats.failed++;
      return false;
    }
  };
  const tellAll = (uids, app, kind, payload) => Promise.all([...new Set(uids)].flatMap(u => (devices.get(u) || []).filter(d => d.app === app && d.on?.[kind]).map(d => tell(d, payload, 86400))));

  /* ---------- what happened in Say and Altar ---------- */
  const get = async path => { const s = await db.doc(path).get(); return s.exists ? s.data() : null; };
  const sayName = async uid => text((await get(`apps/say/people/${uid}`))?.name, 60, 'A friend');
  const altarName = async uid => text((await get(`users_public/${uid}`))?.displayName, 60, 'A friend');
  const friendsOf = async uid => (await db.collection('friendships').where('members', 'array-contains', uid).get()).docs.flatMap(d => d.data().members.filter(m => m !== uid));
  // A prayer for all friends, or one for a group, which only the friends in "to" may hear about.
  const prayer = async id => { const all = await get(`prayers/${id}`); return all || get(`circle_prayers/${id}`); };
  const listeners = async (uid, p) => { const friends = await friendsOf(uid); return p.circle || p.to ? friends.filter(f => Array.isArray(p.to) && p.to.includes(f)) : friends; };
  const fresh = t => t > now - DAY && t < now + 36e5;

  const HANDLE = {
    async 'say message'(uid, { chat, group }) {
      const c = await get(`apps/say/${group ? 'groups' : 'chats'}/${chat}`);
      if (!c?.members?.includes(uid) || (!group && c.state !== 'on') || c.last?.from !== uid || !fresh(ms(c.last.at))) return;
      const name = await sayName(uid), to = [];
      for (const m of c.members) if (m !== uid && devices.has(m)) {
        const mine = await get(`apps/say/users/${m}`); // Not if they already read it, or muted this chat until later than it was sent.
        if (Math.max(ms(c.seen?.[m]), ms(mine?.read?.[chat]), ms(mine?.mute?.[chat])) < ms(c.last.at)) to.push(m);
      }
      await tellAll(to, 'say', 'messages', { title: group ? text(c.name, 60, 'Group') : name, body: group ? `New message from ${name}` : 'Sent you a message', tag: `chat-${chat}`, go: `#chat-${chat}` });
    },
    async 'say request'(uid, { chat }) {
      const c = await get(`apps/say/chats/${chat}`);
      if (!c?.members?.includes(uid) || c.state !== 'asked' || c.by !== uid || !fresh(ms(c.at))) return;
      await tellAll(c.members.filter(m => m !== uid), 'say', 'messages', { title: await sayName(uid), body: 'Wants to be friends on Say', tag: `ask-${chat}` });
    },
    async 'altar prayer'(uid, { id }) {
      const p = await prayer(id);
      if (p?.authorUid !== uid || !fresh(ms(p.createdAt))) return;
      await tellAll(await listeners(uid, p), 'altar', 'prayers', { title: await altarName(uid), body: 'Shared a prayer request', tag: `prayer-${id}`, go: `#/prayer/${id}` });
    },
    async 'altar update'(uid, { id }) {
      const p = await prayer(id);
      if (p?.authorUid !== uid || !(p.status === 'answered' || fresh(ms(p.newsAt)) || (p.updates || []).some(u => fresh(ms(u?.at))))) return;
      await tellAll(await listeners(uid, p), 'altar', 'prayers', { title: await altarName(uid), body: p.status === 'answered' ? 'Marked a prayer answered' : 'Shared an update on a prayer', tag: `prayer-${id}`, go: `#/prayer/${id}` });
    },
    async 'altar comment'(uid, { id }) {
      const p = await prayer(id);
      if (!p || p.authorUid === uid || !(p.comments || []).some(c => c?.authorUid === uid && fresh(ms(c.createdAt))) || !(await friendsOf(uid)).includes(p.authorUid)) return;
      await tellAll([p.authorUid], 'altar', 'prayers', { title: await altarName(uid), body: 'Left you an encouragement', tag: `kind-${id}`, go: `#/prayer/${id}` });
    },
    async 'altar request'(uid, { id }) {
      const r = await get(`friend_requests/${id}`);
      if (r?.fromUid !== uid || r.status !== 'pending' || !fresh(ms(r.createdAt))) return;
      await tellAll([r.toUid], 'altar', 'prayers', { title: await altarName(uid), body: 'Wants to pray with you', tag: `ask-${id}`, go: '#/friends' });
    }
  };
  const count = new Map();
  for (const s of (await db.collectionGroup('notify_outbox').get()).docs) {
    if (!/^users\/[^/]+\/notify_outbox\/[^/]+$/.test(s.ref.path)) continue;
    const uid = s.ref.parent.parent.id, v = s.data(), n = (count.get(uid) || 0) + 1;
    count.set(uid, n); stats.slips++;
    try { if (n <= 30 && isId(v.chat ?? v.id)) await HANDLE[`${v.app} ${v.kind}`]?.(uid, v); }
    catch { stats.failed++; if (now - ms(s.createTime) < DAY) continue; } // Try again next time.
    // If the app wrote a newer slip in the meantime, that one stays for the next run.
    await s.ref.delete({ lastUpdateTime: s.updateTime }).catch(() => {});
  }

  /* ---------- daily reminders ---------- */
  const all = [...devices.values()].flat();
  for (const d of all) {
    const key = due(d, now);
    if (!key) continue;
    const r = REMIND[d.app], [title, body] = r[d.lang] || r.en;
    if (await tell(d, { title, body, tag: 'daily', go: r.go }, 7200)) await d.ref.set({ sent: key }, { merge: true });
  }

  /* ---------- Afoot ---------- */
  for (const d of all) {
    const times = planTimes(d, now), week = weekendDue(d, now), put = {};
    // The device looks up what the reminder is for. This text shows only if it can't.
    for (const at of times) if (await tell(d, { title: 'Afoot', body: 'You have a plan coming up.', tag: `plan-${at}`, go: '#/plan', at }, 7200)) put.dueSent = at; else break;
    if (week && await tell(d, { title: 'Afoot', body: 'See what’s free this weekend.', tag: 'weekend', go: '#/discover' }, 43200)) put.sent = week;
    if (Object.keys(put).length) await d.ref.set(put, { merge: true });
  }

  /* ---------- price alerts ---------- */
  const watching = [...devices].filter(([, l]) => l.some(d => d.app === 'brief' && d.on?.prices));
  if (watching.length) {
    let at; try { at = await prices(); } catch { stats.failed++; return stats; }
    const usd = p => '$' + p.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: p < 1 ? 4 : 2 });
    for (const [uid, list] of watching) {
      const alert = (await get(`users/${uid}`))?.brief?.alert || {};
      for (const d of list.filter(d => d.app === 'brief' && d.on?.prices)) {
        const told = {};
        for (const [id, a] of Object.entries(alert).slice(0, 50)) {
          const q = at.get(id), hit = !q || !a || a.ack ? '' : a.hi && q.p >= a.hi ? `hi${a.hi}` : a.lo && q.p <= a.lo ? `lo${a.lo}` : '';
          if (!hit) continue;
          const day = q.day && new Date(q.day + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }), name = id.replace('-USD', '');
          if (d.told?.[id] === hit || await tell(d, { title: `${name} is ${hit[0] === 'h' ? 'above' : 'below'} ${usd(hit[0] === 'h' ? a.hi : a.lo)}`, body: `${usd(q.p)}${day ? `, ${day} close` : ' now'}`, tag: `price-${id}`, go: `#stock-${id.replace(/[^A-Za-z0-9]/g, '_')}` }, 43200)) told[id] = hit;
        }
        if (JSON.stringify(told) !== JSON.stringify(d.told || {})) await d.ref.update({ told });
      }
    }
  }
  return stats;
}
