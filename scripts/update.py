#!/usr/bin/env python3
"""Refreshes Brief's news.json and the coin charts in assets.json, and notes the time in meta.json.

Usage: update.py OUT_DIR   (OUT_DIR already holds the last good copy of each file)
Every source may fail on its own. A failed source keeps its last good data.
Uses only the Python standard library.
"""
import datetime as D, email.utils, hashlib, html, json, os, re, sys, time, traceback
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET

OUT = sys.argv[1] if len(sys.argv) > 1 else 'data'
UTC = D.timezone.utc
BASE = D.date(2025, 12, 1)  # Day 0 in every price history. The page uses the same date.
UA = 'Brief news reader (+https://github.com/victor-v-lin/Brief)'

FEEDS = {
    'world': [('BBC', 'https://feeds.bbci.co.uk/news/world/rss.xml'), ('NPR', 'https://feeds.npr.org/1004/rss.xml')],
    'us': [('PBS NewsHour', 'https://www.pbs.org/newshour/feeds/rss/headlines'), ('NPR', 'https://feeds.npr.org/1003/rss.xml')],
    'business': [('CNBC', 'https://www.cnbc.com/id/100003114/device/rss/rss.html'), ('NPR', 'https://feeds.npr.org/1006/rss.xml')],
    'bay': [('KQED', 'https://ww2.kqed.org/news/feed/'), ('SFGATE', 'https://www.sfgate.com/bayarea/feed/Bay-Area-News-429.php')],
    'tech': [('Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'), ('The Verge', 'https://www.theverge.com/rss/index.xml')],
    'science': [('NPR', 'https://feeds.npr.org/1007/rss.xml'), ('Phys.org', 'https://phys.org/rss-feed/breaking/')],
    'health': [('NPR', 'https://feeds.npr.org/1128/rss.xml'), ('KFF Health News', 'https://kffhealthnews.org/feed/')],
    'sports': [('CBS Sports', 'https://www.cbssports.com/rss/headlines/'), ('BBC Sport', 'https://feeds.bbci.co.uk/sport/rss.xml')],
    'crypto': [('Cointelegraph', 'https://cointelegraph.com/rss'), ('Decrypt', 'https://decrypt.co/feed')],
}
PER_TOPIC, MAX_AGE = 8, 5 * 86400

COINS = ['BTC-USD', 'ETH-USD', 'SOL-USD', 'XRP-USD', 'DOGE-USD']
MENTIONS = {r'Apple(?! (pie|cider))|iPhone': 'AAPL', r'Microsoft': 'MSFT', r'Nvidia': 'NVDA', r'Amazon(?! (rain|basin|river))': 'AMZN', r'Google|Alphabet|Waymo': 'GOOGL', r'Meta(?=[’\'s ,.])|Facebook|Instagram': 'META', r'Tesla': 'TSLA', r'SpaceX': 'SPCX', r'Netflix': 'NFLX', r'Micron': 'MU', r'Intel(?! (officials|agenc))\b': 'INTC', r'AMD': 'AMD', r'Broadcom': 'AVGO', r'Boeing': 'BA', r'Disney': 'DIS', r'Walmart': 'WMT', r'Costco': 'COST', r'JPMorgan': 'JPM', r'Eli Lilly': 'LLY', r'Pfizer': 'PFE', r'Uber': 'UBER', r'Coinbase': 'COIN', r'Palantir': 'PLTR', r'Oracle': 'ORCL', r'Bitcoin|BTC': 'BTC-USD', r'Ethereum|Ether|ETH': 'ETH-USD', r'S&P 500': '^GSPC', r'Nasdaq': '^IXIC', r'\bDow\b': '^DJI'}


def get(url, tries=2, timeout=40):
    for i in range(tries):
        try:
            q = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*', 'Accept-Language': 'en-US,en;q=0.9'})
            with urllib.request.urlopen(q, timeout=timeout) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3)


def path(f):
    return os.path.join(OUT, f)


def load(f, default):
    try:
        with open(path(f), encoding='utf-8') as h:
            return json.load(h)
    except Exception:
        return default


def write(f, data):
    """One record per line keeps the files readable. Replaced in one step, so a crash never leaves half a file."""
    dump = lambda x: json.dumps(x, separators=(',', ':'), ensure_ascii=False)
    text = '[\n' + ',\n'.join(map(dump, data)) + '\n]\n' if isinstance(data, list) else dump(data) + '\n'
    with open(path(f) + '.tmp', 'w', encoding='utf-8') as h:
        h.write(text)
    os.replace(path(f) + '.tmp', path(f))


# ---------- news ----------
def plain(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(s or '')))).strip()


def short(s, limit=220):
    s = re.sub(r'(The post .* appeared first on .*|Read full article|Comments|\[…\]|\[\.\.\.\])$', '', s).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    end = max(cut.rfind('. '), cut.rfind('? '), cut.rfind('! '))
    return cut[:end + 1] if end > 60 else cut[:cut.rfind(' ')].rstrip(',;:') + '…'


def parse_feed(data, src, topic, now):
    out = []
    for it in ET.fromstring(data).iter():
        if it.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        f = {}
        for c in it:
            k = c.tag.split('}')[-1]
            if k == 'link':
                v = (c.text or '').strip() or (c.get('href', '') if c.get('rel', 'alternate') == 'alternate' else '')
            else:
                v = c.text or ''
            if v and k not in f:
                f[k] = v
        t, u = plain(f.get('title')), (f.get('link') or '').strip()
        s = short(plain(f.get('description') or f.get('summary') or f.get('content')))
        raw = (f.get('pubDate') or f.get('published') or f.get('updated') or f.get('date') or '').strip()
        try:
            d = email.utils.parsedate_to_datetime(raw)
        except Exception:
            try:
                d = D.datetime.fromisoformat(raw.replace('Z', '+00:00'))
            except Exception:
                continue
        if not d.tzinfo:
            d = d.replace(tzinfo=UTC)
        u = re.sub(r'^http://', 'https://', u)
        p = urllib.parse.urlsplit(u)
        if p.netloc.endswith(('bbc.co.uk', 'bbc.com', 'coindesk.com', 'cointelegraph.com', 'espn.com')):
            u = urllib.parse.urlunsplit(p._replace(query='', fragment=''))
        age = (now - d).total_seconds()
        if not t or not s or s.lower() == t.lower() or p.scheme != 'https' or not -3600 < age < MAX_AGE:
            continue
        k = list(dict.fromkeys(v for r, v in MENTIONS.items() if re.search(r'\b(?:' + r + r')', t + ' . ' + s)))[:3]
        out.append({'id': hashlib.sha1(u.encode()).hexdigest()[:10], 'c': topic, 't': t[:160], 's': s, 'src': src, 'u': u, 'd': min(d, now).astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'), 'k': k})
    return out


def news(now):
    topics, good, seen = {}, 0, set()
    old = load('news.json', [])
    for topic, feeds in FEEDS.items():
        lists = []
        for src, url in feeds:
            try:
                lists.append(parse_feed(get(url), src, topic, now))
                print(f'news {topic} {src}: {len(lists[-1])}')
            except Exception as e:
                print(f'news {topic} {src}: failed, {e!r}')
        got = []
        for i in range(max(map(len, lists), default=0)):  # take turns between publishers, keeping each one's own order
            for l in lists:
                if i < len(l) and l[i]['u'] not in seen and l[i]['t'].lower() not in seen and len(got) < PER_TOPIC:
                    seen.update((l[i]['u'], l[i]['t'].lower()))
                    got.append(l[i])
        good += bool(got)
        topics[topic] = got or [n for n in old if n['c'] == topic]
    if not good:
        raise RuntimeError('no feed worked')
    write('news.json', [l[i] for i in range(PER_TOPIC) for l in topics.values() if i < len(l)])


# ---------- coins (Coinbase's public market data) ----------
def num(p):
    return float(f'{p:.6g}')


def thin(pts, today):
    """Daily points for three months, weekly before that. Flat list: day number, price, day number, price…"""
    by = {(d - BASE).days: p for d, p in pts if d >= BASE and (today - d).days <= 372}
    edge, out, last = (today - BASE).days - 92, [], -99
    for k in sorted(by):
        if k >= edge or k - last >= 7:
            out += [k, num(by[k])]
            last = k
    return out


def coins(now):
    rows, good = load('assets.json', []), 0
    for r in rows:
        if r[0] not in COINS:
            continue
        try:
            pts = []
            for back in (372, 180):  # Coinbase gives up to 300 days at a time
                q = urllib.parse.urlencode({'granularity': 86400, 'start': (now - D.timedelta(days=back)).strftime('%Y-%m-%dT00:00:00Z'), 'end': (now - D.timedelta(days=back - 192 if back > 180 else 0)).strftime('%Y-%m-%dT%H:%M:%SZ')})
                pts += [(D.datetime.fromtimestamp(c[0], UTC).date(), c[4]) for c in json.loads(get(f'https://api.exchange.coinbase.com/products/{r[0]}/candles?{q}'))]
                time.sleep(.3)
            by = dict(pts)
            days = sorted(by)
            r[3], r[4], r[5] = by[days[-1]], round(100 * (by[days[-1]] / by[days[-2]] - 1), 2), thin(pts, now.date())
            good += 1
        except Exception as e:
            print('coin', r[0], repr(e))
    if not good:
        raise RuntimeError('no coin prices')
    print('coins:', good)
    write('assets.json', rows)


def main():
    now = D.datetime.now(UTC)
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    meta, bad = load('meta.json', {}), []
    for name, fn in (('news', news), ('crypto', coins)):
        try:
            fn(now)
            meta[name] = stamp
        except Exception:
            bad.append(name)
            traceback.print_exc()
    write('meta.json', meta)
    print('meta', meta, 'failed:', bad or 'none')
    if len(bad) == 2:
        sys.exit(1)


if __name__ == '__main__':
    main()
