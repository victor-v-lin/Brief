# Notifications for the vLin Labs apps

`send.js` runs from `.github/workflows/notify.yml` and sends notifications for Say, Altar, Cedar, Lambfold and Brief.

## Turn it on (once)
1. Google Cloud console, project `vlin-630d0`, IAM & Admin > Service Accounts > Create. Name it `notify` and give it one role: **Cloud Datastore User**.
2. Open it > Keys > Add key > JSON. A file downloads.
3. This repo > Settings > Secrets and variables > Actions > New repository secret. Name: `FIREBASE_SERVICE_ACCOUNT`. Value: everything in the file. Then delete the file.

The next run makes the signing keys, publishes the public one to the `push` branch, and the setting appears in each app.
To turn it all off, disable the workflow and delete the `push` branch.

## How it works
- Each device that turned notifications on has a record in its owner's account: `users/{uid}/notify_devices`.
- Say and Altar leave a slip in `users/{uid}/notify_outbox`. The sender checks it against the real chat or prayer, tells the right people, and deletes it.
- Notifications name the person, never the message or the prayer. The log is public, so it only shows counts.
- `npm test` checks the rules.
