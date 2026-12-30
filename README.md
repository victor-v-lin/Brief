# Brief
Minimalist news and stock tracker app by vLin: https://victor-v-lin.github.io/Brief/

- `index.html` is the whole app. `sw.js` makes it work offline.
- `scripts/update.py` collects headlines (RSS) and coin charts (Coinbase). `.github/workflows/update.yml` runs it about every 30 minutes and saves the result to the `data` branch, which the app reads. `data/` in `main` is the starting copy.
- Stock charts and movers are TradingView widgets. Current coin prices come from Coinbase in the browser. Numbers in a person's own list come from Finnhub, using their own free key, which stays in their browser.
- `data/stocks.json` and `data/history.json` are a saved copy from December 29, 2026 (smaller companies December 16): company names, sectors, index membership and past prices.
- Sign-in uses the shared vLin Firebase project. Brief keeps its data in the `brief` field of `users/{uid}`.

To add or change news sources, edit `FEEDS` at the top of `scripts/update.py`. Market holidays are listed in `index.html`; add 2028 before the end of 2027.

For information only, not investment advice. © 2026 vLin. All rights reserved.
