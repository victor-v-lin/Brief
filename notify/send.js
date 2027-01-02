// Starts the sender: node send.js. Needs FIREBASE_SERVICE_ACCOUNT. The log is public, so it only ever prints counts.
import { appendFileSync } from 'node:fs';
import { Firestore } from '@google-cloud/firestore';
import webpush from 'web-push';
import { run } from './notify.js';

const account = JSON.parse(process.env.FIREBASE_SERVICE_ACCOUNT);
const db = new Firestore({ projectId: account.project_id, credentials: { client_email: account.client_email, private_key: account.private_key } });

// The signing keys are made once and kept where no app can read them: the database rules allow nobody into notify_private.
async function keys() {
  const ref = db.doc('notify_private/keys');
  try { await ref.create(webpush.generateVAPIDKeys()); } catch (e) { if (e.code !== 6) throw e; } // 6: already there
  return (await ref.get()).data();
}

try {
  const { publicKey, privateKey } = await keys();
  const push = (sub, payload, ttl, topic) => webpush.sendNotification(sub, JSON.stringify(payload), {
    vapidDetails: { subject: 'mailto:vlin.labs@gmail.com', publicKey, privateKey }, TTL: ttl, urgency: 'high', timeout: 10000, ...(topic ? { topic } : {})
  });
  const prices = async () => {
    const at = 'https://raw.githubusercontent.com/victor-v-lin/Brief/data/';
    const [meta, assets, stocks] = await Promise.all(['meta', 'assets', 'stocks'].map(async f => { const r = await fetch(`${at}${f}.json`); if (!r.ok) throw Error('prices'); return r.json(); }));
    return new Map([...assets.map(([id, , kind, p]) => [id, { p, day: kind === 'crypto' ? '' : meta.assets }]), ...stocks.map(a => [a[0], { p: a[2], day: a[7] & 8 ? meta.stocks : meta.rest }])]);
  };
  console.log(JSON.stringify(await run({ db, push, prices, now: Date.now() })));
  if (process.env.GITHUB_OUTPUT) appendFileSync(process.env.GITHUB_OUTPUT, `key=${publicKey}\n`);
} catch (e) {
  console.error('Notifications failed:', e.code ?? e.name); // Never the message: it could hold someone's details.
  process.exit(1);
}
