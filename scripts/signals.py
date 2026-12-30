#!/usr/bin/env python3
"""Works out the market checklist behind Brief's signal page and writes signals.json.

Daily figures come from FRED, the St. Louis Fed's public database: S&P 500 and Nasdaq-100 closes, the VIX (Cboe),
the 10-year minus 3-month Treasury gap, and the Chicago Fed's financial conditions index. Only results are
saved, not the index levels themselves.

The same rules are run over every past day, so the page can show how days with today's reading turned out.
"""
import bisect, csv, datetime as D, io, json, os

FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id='
YEAR = 252


def series(get, name):
    rows = csv.reader(io.StringIO(get(FRED + name).decode()))
    next(rows)
    out = [(d, float(v)) for d, v in rows if v not in ('.', '')]
    if len(out) < 300:
        raise ValueError(f'{name}: only {len(out)} rows')
    return out


def before(dates, vals, day):
    i = bisect.bisect_right(dates, day) - 1
    return vals[i] if i >= 0 else None


def mark(v, good, bad):
    """+1 good sign, -1 warning, 0 neutral. good and bad are the limits, in either order."""
    if v is None:
        return 0
    return (1 if v >= good else -1 if v <= bad else 0) if good > bad else (1 if v <= good else -1 if v >= bad else 0)


def reading(total):
    return 'Favorable' if total >= 4 else 'Unfavorable' if total <= -1 else 'Mixed'


def rsi(p, n=14):
    out, up, dn = [None] * len(p), 0, 0
    for i in range(1, len(p)):
        ch = p[i] - p[i - 1]
        g, l = max(ch, 0), max(-ch, 0)
        if i <= n:
            up += g / n
            dn += l / n
        else:
            up, dn = (up * (n - 1) + g) / n, (dn * (n - 1) + l) / n
        if i >= n:
            out[i] = 100 - 100 / (1 + up / dn) if dn else 100
    return out


def quant(s, q):
    k = (len(s) - 1) * q
    a = int(k)
    return s[a] + (s[min(a + 1, len(s) - 1)] - s[a]) * (k - a)


def summary(r):
    s = sorted(r)
    return {'n': len(s), 'up': round(100 * sum(x > 0 for x in s) / len(s)), 'mid': round(quant(s, .5), 1), 'lo': round(quant(s, .1), 1), 'hi': round(quant(s, .9), 1)}


def index(prices, vix, curve, nfci):
    dates, p = [d for d, _ in prices], [v for _, v in prices]
    total = [0]
    for v in p:
        total.append(total[-1] + v)
    avg = lambda i, n: (total[i + 1] - total[i + 1 - n]) / n
    r, days = rsi(p), []
    for i in range(YEAR, len(p)):
        long, mid = avg(i, 200), avg(i, 50)
        week_ago = (D.date.fromisoformat(dates[i]) - D.timedelta(days=7)).isoformat()  # that index comes out a few days late
        v = {'trend': 100 * (p[i] / long - 1), 'cross': 100 * (mid / long - 1), 'year': 100 * (p[i] / p[i - YEAR] - 1), 'rsi': r[i],
             'vix': before(*vix, dates[i]), 'curve': before(*curve, dates[i]), 'nfci': before(*nfci, week_ago)}
        m = {'trend': mark(v['trend'], 2, -2), 'cross': mark(v['cross'], .5, -.5), 'year': mark(v['year'], 3, -3), 'rsi': mark(v['rsi'], 30, 70),
             'vix': mark(v['vix'], 20, 28), 'curve': mark(v['curve'], .1, -.1), 'nfci': mark(v['nfci'], -.2, .1)}
        days.append((i, v, m, sum(m.values())))
    i, v, m, score = days[-1]
    now = reading(score)
    ahead = [(reading(t), 100 * (p[k + YEAR] / p[k] - 1)) for k, _, _, t in days if k + YEAR < len(p)]
    same = [x for w, x in ahead if w == now]
    w = lambda x: 'above' if x >= 0 else 'below'
    text = {'trend': f"{abs(v['trend']):.1f}% {w(v['trend'])} its 200-day average", 'cross': f"50-day average is {abs(v['cross']):.1f}% {w(v['cross'])} the 200-day",
            'year': f"{'Up' if v['year'] >= 0 else 'Down'} {abs(v['year']):.0f}% over 12 months", 'rsi': f"{v['rsi']:.0f} out of 100. Over 70 is a fast run-up, under 30 a sharp drop",
            'vix': f"VIX at {v['vix']:.0f}. Under 20 is calm, over 28 is fearful", 'curve': f"10-year Treasury pays {abs(v['curve']):.2f} points {'more' if v['curve'] >= 0 else 'less'} than the 3-month",
            'nfci': f"{'Easier' if v['nfci'] < 0 else 'Tighter'} than average ({v['nfci']:+.2f})"}
    peak = max(p[-YEAR:])
    return {'day': dates[-1], 'reading': now, 'score': score, 'good': sum(x > 0 for x in m.values()), 'warn': sum(x < 0 for x in m.values()),
            'checks': [{'k': k, 'm': m[k], 't': text[k]} for k in m], 'high': round(100 * (p[-1] / peak - 1), 1),
            'since': dates[YEAR][:4], 'same': summary(same) if len(same) >= 120 else None, 'all': summary([x for _, x in ahead])}, p[-1]


def run(get, load, write):
    split = lambda s: ([d for d, _ in s], [v for _, v in s])
    vix, curve, nfci = (split(series(get, n)) for n in ('VIXCLS', 'T10Y3M', 'NFCI'))
    sp, sp_now = index(series(get, 'SP500'), vix, curve, nfci)
    nd, nd_now = index(series(get, 'NASDAQ100'), vix, curve, nfci)
    f = load('forecasts.json', None)
    if f:
        gain = lambda v, now: round(100 * (v / now - 1), 1)
        sp['views'] = {'as': f['collected'], 'list': [{'by': x['by'], 'u': x['u'], 'v': x['v'], 'g': gain(x['v'], sp_now)} for x in f['sp']],
                       'avg': {**f['spAll'], 'g': gain(f['spAll']['avg'], sp_now)}}
        nd['views'] = {'as': f['collected'], 'list': [{'by': x['by'], 'u': x['u'], 'v': x['v'], 'g': gain(x['v'], nd_now)} for x in f['ndx']]}
    write('signals.json', {'sp': sp, 'ndx': nd})
    print('signals', {k: (x['day'], x['reading'], x['score'], x['same'], x['all']) for k, x in (('sp', sp), ('ndx', nd))})
