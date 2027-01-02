import test from 'node:test';
import assert from 'node:assert/strict';
import { run, due, validDevice } from './notify.js';

// A small stand-in for the database.
function fake(data) {
  let clock = 1; const at = new Map(Object.keys(data).map(k => [k, clock++]));
  const snap = p => ({ exists: p in data, data: () => structuredClone(data[p]), ref: ref(p), createTime: { toMillis: () => NOW - 6e4 }, updateTime: at.get(p) });
  const ref = p => { const s = p.split('/'); return { path: p, id: s.at(-1), parent: { id: s.at(-2), parent: s.length > 2 ? { id: s.at(-3) } : null }, get: async () => snap(p),
    delete: async o => { if (o?.lastUpdateTime && o.lastUpdateTime !== at.get(p)) throw Error('changed'); delete data[p]; }, set: async v => { data[p] = { ...data[p], ...v }; at.set(p, clock++); }, update: async v => { data[p] = { ...data[p], ...v }; at.set(p, clock++); } }; };
  return { data, touch: p => at.set(p, clock++), doc: ref, collectionGroup: n => ({ get: async () => ({ docs: Object.keys(data).filter(p => p.split('/').at(-2) === n).map(snap) }) }),
    collection: c => ({ where: (f, _, v) => ({ get: async () => ({ docs: Object.keys(data).filter(p => p.startsWith(c + '/') && data[p][f].includes(v)).map(snap) }) }) }) };
}
const NOW = Date.parse('2027-01-02T04:10:00Z'); // 8:10 pm on Jan 1 in Los Angeles
const dev = (app, on, more = {}) => ({ app, on, endpoint: `https://web.push.apple.com/${app}`, p256dh: 'x', auth: 'y', tz: 'America/Los_Angeles', ...more });
const go = async (db, extra = {}) => { const out = []; const stats = await run({ db, now: NOW, prices: async () => new Map(), push: async (s, p) => { out.push([s.endpoint, p.title, p.body, p.go]); }, ...extra }); return { out, stats }; };

test('a new message reaches the other person, once', async () => {
  const db = fake({ 'users/b/notify_devices/1': dev('say', { messages: true }), 'users/a/notify_devices/1': dev('say', { messages: true }), 'apps/say/people/a': { name: 'Ann' },
    'apps/say/chats/a__b': { members: ['a', 'b'], state: 'on', last: { from: 'a', text: 'secret', at: NOW - 5000 } }, 'users/a/notify_outbox/m': { app: 'say', kind: 'message', chat: 'a__b' } });
  const { out } = await go(db); assert.deepEqual(out.map(o => o.slice(1, 3)), [['Ann', 'Sent you a message']]); assert.ok(!JSON.stringify(out).includes('secret'));
  assert.equal((await go(db)).out.length, 0);
});
test('false slips tell nobody', async () => {
  const chat = { members: ['a', 'b'], state: 'on', last: { from: 'a', at: NOW - 5000 } };
  const db = fake({ 'users/b/notify_devices/1': dev('say', { messages: true }), 'users/b/notify_devices/2': dev('altar', { prayers: true }), 'apps/say/chats/a__b': chat, 'prayers/p': { authorUid: 'b', comments: [], createdAt: NOW },
    'users/x/notify_outbox/1': { app: 'say', kind: 'message', chat: 'a__b' }, 'users/x/notify_outbox/2': { app: 'altar', kind: 'comment', id: 'p' }, 'users/x/notify_outbox/3': { app: 'altar', kind: 'prayer', id: 'p' },
    'users/x/notify_outbox/4': { app: 'say', kind: 'message', chat: '../../users/b' }, 'users/x/notify_outbox/5': { app: 'constructor' }, 'users/x/notify_outbox/6': { app: 'say', kind: 'message', chat: {} } });
  const { out } = await go(db); assert.equal(out.length, 0); assert.ok(!Object.keys(db.data).some(k => k.includes('outbox')));
});
test('blocked, read, old and switched-off messages stay quiet', async () => {
  for (const [chat, on, priv] of [[{ state: 'blocked' }, true], [{ seen: { b: NOW } }, true], [{ last: { from: 'a', at: NOW - 2 * 864e5 } }, true], [{}, false], [{}, true, { read: { a__b: NOW } }]]) {
    const db = fake({ 'users/b/notify_devices/1': dev('say', { messages: on }), ...(priv ? { 'apps/say/users/b': priv } : {}), 'apps/say/chats/a__b': { members: ['a', 'b'], state: 'on', last: { from: 'a', at: NOW - 5000 }, ...chat }, 'users/a/notify_outbox/m': { app: 'say', kind: 'message', chat: 'a__b' } });
    assert.equal((await go(db)).out.length, 0);
  }
});
test('a muted chat stays quiet until the mute ends', async () => {
  for (const [mute, n] of [[{ a__b: 9e15 }, 0], [{ a__b: NOW + 36e5 }, 0], [{ a__b: NOW - 1000 }, 0], [{ a__b: NOW - 6000 }, 1], [{ a__b: 0 }, 1], [{ other: 9e15 }, 1], [{ a__b: 'x' }, 1]]) {
    const db = fake({ 'users/b/notify_devices/1': dev('say', { messages: true }), 'apps/say/users/b': { mute }, 'apps/say/chats/a__b': { members: ['a', 'b'], state: 'on', last: { from: 'a', at: NOW - 5000 } }, 'users/a/notify_outbox/m': { app: 'say', kind: 'message', chat: 'a__b' } });
    assert.equal((await go(db)).out.length, n);
  }
});
test('prayers go to friends only, without the prayer itself', async () => {
  const db = fake({ 'friendships/a__b': { members: ['a', 'b'] }, 'users/b/notify_devices/1': dev('altar', { prayers: true }), 'users/c/notify_devices/1': dev('altar', { prayers: true }), 'users_public/a': { displayName: 'Ann' },
    'prayers/p': { authorUid: 'a', title: 'private', createdAt: NOW - 1000, comments: [] }, 'users/a/notify_outbox/p': { app: 'altar', kind: 'prayer', id: 'p' } });
  const { out } = await go(db); assert.deepEqual(out, [['https://web.push.apple.com/altar', 'Ann', 'Shared a prayer request', '#/prayer/p']]);
});
test('a prayer for a group reaches only the friends in it', async () => {
  for (const kind of ['prayer', 'update']) {
    const db = fake({ 'friendships/a__b': { members: ['a', 'b'] }, 'friendships/a__c': { members: ['a', 'c'] }, 'users/b/notify_devices/1': dev('altar', { prayers: true }), 'users/c/notify_devices/1': { ...dev('altar', { prayers: true }), endpoint: 'https://web.push.apple.com/c' }, 'users/d/notify_devices/1': { ...dev('altar', { prayers: true }), endpoint: 'https://web.push.apple.com/d' },
      'circle_prayers/p': { authorUid: 'a', circle: 'g1', to: ['b', 'd'], title: 'private', createdAt: NOW - 1000, updates: [{ at: NOW - 500 }], comments: [] }, 'users/a/notify_outbox/p': { app: 'altar', kind, id: 'p' } });
    assert.deepEqual((await go(db)).out.map(o => o[0]), ['https://web.push.apple.com/altar']); // c is not in the group, d is not a friend
  }
});
test('an encouragement goes to the author', async () => {
  const db = fake({ 'friendships/a__b': { members: ['a', 'b'] }, 'users/a/notify_devices/1': dev('altar', { prayers: true }), 'prayers/p': { authorUid: 'a', createdAt: 1, comments: [{ authorUid: 'b', createdAt: NOW - 1000 }] }, 'users/b/notify_outbox/p': { app: 'altar', kind: 'comment', id: 'p' } });
  assert.equal((await go(db)).out[0][2], 'Left you an encouragement');
});
test('daily reminder: once, on local time, in the right language', async () => {
  const db = fake({ 'users/b/notify_devices/1': dev('lambfold', { daily: true }, { time: '19:30', lang: 'zh' }) });
  const { out } = await go(db); assert.match(out[0][2], /故事時間/); assert.equal((await go(db)).out.length, 0);
  const d = t => due({ app: 'cedar', on: { daily: true }, tz: 'America/Los_Angeles', time: t }, NOW);
  assert.equal(d('20:30'), ''); assert.equal(d('20:00'), '2027-01-01 20:00'); assert.equal(d('16:00'), ''); assert.equal(d('99:00'), '');
  assert.equal(due({ app: 'cedar', on: { daily: true }, tz: 'Nope/Zone', time: '20:00' }, NOW), '');
});
test('price alerts: once until the price comes back', async () => {
  const db = fake({ 'users/b/notify_devices/1': dev('brief', { prices: true }), 'users/b': { brief: { alert: { VTI: { hi: 360 }, 'BTC-USD': { lo: 40000 } } } } });
  const at = p => ({ prices: async () => new Map([['VTI', { p, day: '2026-12-29' }], ['BTC-USD', { p: 48000, day: '' }]]) });
  assert.deepEqual((await go(db, at(362.76))).out[0].slice(1), ['VTI is above $360.00', '$362.76, Dec 29 close', '#stock-VTI']);
  assert.equal((await go(db, at(363))).out.length, 0); assert.equal((await go(db, at(350))).out.length, 0); assert.equal((await go(db, at(361))).out.length, 1);
});
test('dead and strange addresses', async () => {
  const db = fake({ 'users/b/notify_devices/1': dev('cedar', { daily: true }, { time: '20:00' }), 'users/b/notify_devices/2': dev('cedar', { daily: true }, { time: '20:00', endpoint: 'https://169.254.169.254/x' }) });
  const { stats } = await go(db, { push: async () => { throw Object.assign(Error(), { statusCode: 410 }); } }); assert.equal(stats.gone, 1); assert.ok(!('users/b/notify_devices/1' in db.data));
  for (const e of ['http://web.push.apple.com/a', 'https://web.push.apple.com.evil.com/a', 'https://evilpush.apple.com/', 'https://web.push.apple.com:8080/a', 'x']) assert.equal(validDevice(dev('say', {}, { endpoint: e })), false);
  assert.ok(validDevice(dev('say', {}, { endpoint: 'https://fcm.googleapis.com/fcm/send/a' })));
});
test('Afoot reminders: only the time is known, each goes out once, and none when switched off', async () => {
  const soon = NOW + 2e5, later = NOW + 36e5, old = NOW - 2e7, missed = NOW - 36e5;
  const db = fake({ 'users/b/notify_devices/1': dev('afoot', { plans: true, weekend: true }, { due: [old, missed, soon, later].join(',') }), 'users/c/notify_devices/1': dev('afoot', { plans: false }, { due: String(soon) }) });
  const sent = [], push = async (s, p) => { sent.push(p); };
  await go(db, { push }); assert.deepEqual(sent.map(p => p.at), [missed, soon]); assert.equal(sent[0].go, '#/plan');
  await go(db, { push }); assert.equal(sent.length, 2);
  await go(db, { push, now: later }); assert.deepEqual(sent.map(p => p.at), [missed, soon, later]);
  for (const due of ['', 'x,NaN', undefined, {}, '1e999']) assert.equal((await go(fake({ 'users/b/notify_devices/1': dev('afoot', { plans: true }, { due }) }))).out.length, 0);
});
test('Afoot weekend ideas: Thursday evening, once', async () => {
  const db = fake({ 'users/b/notify_devices/1': dev('afoot', { weekend: true }) }), thu = Date.parse('2027-01-08T02:10:00Z'); // 6:10 pm on Thursday, Jan 7
  assert.equal((await go(db)).out.length, 0); assert.equal((await go(db, { now: thu - 9e5 })).out.length, 0);
  assert.equal((await go(db, { now: thu })).out.length, 1); assert.equal((await go(db, { now: thu + 6e5 })).out.length, 0); assert.equal((await go(db, { now: thu + 7 * 864e5 })).out.length, 1);
});
