# Brief
Minimalist news and stock tracker app by vLin Labs: https://victor-v-lin.github.io/Brief/

- `index.html` is the whole app. `sw.js` makes it work offline.
- `scripts/update.py` collects headlines (RSS) and coin charts (Coinbase). `.github/workflows/update.yml` runs it about every 30 minutes and saves the result to the `data` branch, which the app reads. `data/` in `main` is the starting copy.
- Each update starts the next one after the wait timer on the `timer` environment (Settings > Environments). To change how often stories update, change that timer (10 minutes or more). To stop, disable the workflow under Actions.
- Current coin prices come from Coinbase in the browser. Current stock and fund prices come from Finnhub, using their own free key, which stays in their browser.
- `data/stocks.json` and `data/history.json` are a saved copy from December 29, 2026 (smaller companies December 16): company names, sectors, index membership and past prices.
- `scripts/signals.py` works out the buy signal checklist from FRED data and tests it on past days. `data/forecasts.json` holds published forecasts and is updated by hand.
- `scripts/voice.py` records the full stories in a natural voice with [Kokoro](https://github.com/hexgrad/kokoro) (Apache 2.0). `.github/workflows/voice.yml` runs it after each news update and keeps the recordings in the `voice` branch. Anything without a recording is read by the device's own voice. Only publishers in `LICENSES` are recorded.
- Sign-in uses the shared vLin Labs Firebase project. Brief keeps its data in the `brief` field of `users/{uid}`.

To add or change news sources, edit `FEEDS` at the top of `scripts/update.py`. Whole articles come only from the publishers in `OPEN`, whose licenses allow it with credit. Local stories are sorted into parts of the Bay Area by `AREAS`. Read a publisher's republishing rules before adding it there. These licenses do not cover selling the articles. Market holidays are listed in `index.html`; add 2028 before the end of 2027.

For information only, not investment advice. © 2026 vLin Labs. All rights reserved.

## Privacy

Personal content is encrypted on the person's device before it is stored (`lock.js`, the same file in every vLin Labs app). Signing in opens it, because the key is kept in the account, so never say that vLin Labs can't read it. A few people kept their own recovery code from January 2, 2027; for them that is true until they turn it off.

- Never log a key, a code or anything a person wrote.
- Keep `privacy.html` true: change it, and its date, whenever the app changes what it stores or shares.
