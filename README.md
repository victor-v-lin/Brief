# Brief
Minimalist news and stock tracker app by vLin: https://victor-v-lin.github.io/Brief/

- `index.html` is the whole app. `sw.js` makes it work offline.
- `scripts/update.py` collects headlines (RSS) and delayed prices (Nasdaq, Yahoo Finance). `.github/workflows/update.yml` runs it about every 30 minutes and saves the result to the `data` branch, which the app reads. `data/` in `main` is the starting copy.
- Coin prices come from Coinbase in the browser.
- Sign-in uses the shared vLin Firebase project. Brief keeps its data in the `brief` field of `users/{uid}`.

To add or change news sources, edit `FEEDS` at the top of `scripts/update.py`. Market holidays are listed in both `scripts/update.py` and `index.html`; add 2028 before the end of 2027.

For information only, not investment advice. © 2026 vLin. All rights reserved.
