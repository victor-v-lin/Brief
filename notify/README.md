# Notifications for the vLin Labs apps

`send.js` runs from `.github/workflows/notify.yml` and sends notifications for Say, Altar, Cedar, Lambfold, Brief and Afoot.

## Turn it on (once)
Open [Google Cloud Shell](https://shell.cloud.google.com/?project=vlin-630d0&show=terminal) with the account that owns the Firebase project, and run:

```
curl -fsSL https://raw.githubusercontent.com/victor-v-lin/Brief/main/notify/setup.sh | bash
```

It creates a `notify` account that can only use the database, and lets this repo's main branch act as it. There is no key to keep safe.

The next run makes the signing keys, publishes the public one to the `push` branch, and the setting appears in each app.
To turn it all off, disable the workflow and delete the `push` branch.

## How it works
- Each device that turned notifications on has a record in its owner's account: `users/{uid}/notify_devices`.
- Say and Altar leave a slip in `users/{uid}/notify_outbox`. The sender checks it against the real chat or prayer, tells the right people, and deletes it.
- Notifications name the person, never the message or the prayer. The log is public, so it only shows counts.
- `npm test` checks the rules.
