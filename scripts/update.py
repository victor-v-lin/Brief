#!/usr/bin/env python3
"""Refreshes Brief's data files: news.json, assets.json, stocks.json, history.json, meta.json.

Usage: update.py OUT_DIR   (OUT_DIR already holds the last good copy of each file)
Every source may fail on its own. A failed source keeps its last good data.
Uses only the Python standard library.
"""
import csv, datetime as D, email.utils, hashlib, html, io, json, os, re, sys, time, traceback
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

OUT = sys.argv[1] if len(sys.argv) > 1 else 'data'
NY = ZoneInfo('America/New_York')
UTC = D.timezone.utc
BASE = D.date(2025, 12, 1)  # Day 0 in every price history. The page uses the same date.
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36'
HOLIDAYS = {'2026-12-25', '2027-01-01', '2027-01-18', '2027-02-15', '2027-03-26', '2027-05-31', '2027-06-18', '2027-07-05', '2027-09-06', '2027-11-25', '2027-12-24'}

FEEDS = {
    'world': [('NPR', 'https://feeds.npr.org/1004/rss.xml'), ('BBC', 'https://feeds.bbci.co.uk/news/world/rss.xml')],
    'us': [('NPR', 'https://feeds.npr.org/1003/rss.xml'), ('PBS NewsHour', 'https://www.pbs.org/newshour/feeds/rss/headlines')],
    'business': [('CNBC', 'https://www.cnbc.com/id/100003114/device/rss/rss.html'), ('NPR', 'https://feeds.npr.org/1006/rss.xml')],
    'bay': [('KQED', 'https://ww2.kqed.org/news/feed/'), ('SFGATE', 'https://www.sfgate.com/bayarea/feed/Bay-Area-News-429.php')],
    'tech': [('Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'), ('The Verge', 'https://www.theverge.com/rss/index.xml')],
    'science': [('NPR', 'https://feeds.npr.org/1007/rss.xml'), ('Phys.org', 'https://phys.org/rss-feed/breaking/')],
    'health': [('NPR', 'https://feeds.npr.org/1128/rss.xml'), ('KFF Health News', 'https://kffhealthnews.org/feed/')],
    'sports': [('ESPN', 'https://www.espn.com/espn/rss/news'), ('BBC Sport', 'https://feeds.bbci.co.uk/sport/rss.xml')],
    'crypto': [('CoinDesk', 'https://www.coindesk.com/arc/outboundfeeds/rss/'), ('Cointelegraph', 'https://cointelegraph.com/rss')],
}
PER_TOPIC, MAX_AGE = 8, 5 * 86400

ASSETS = [
    ('^GSPC', 'S&P 500', 'index'), ('^IXIC', 'Nasdaq Composite', 'index'), ('^DJI', 'Dow Jones', 'index'), ('^RUT', 'Russell 2000', 'index'), ('^VIX', 'Volatility (VIX)', 'index'),
    ('SPY', 'SPDR S&P 500 ETF', 'fund'), ('VOO', 'Vanguard S&P 500 ETF', 'fund'), ('QQQ', 'Invesco QQQ (Nasdaq-100)', 'fund'), ('VTI', 'Vanguard Total Stock Market', 'fund'), ('VGT', 'Vanguard Information Technology', 'fund'), ('DIA', 'SPDR Dow Jones ETF', 'fund'), ('IWM', 'iShares Russell 2000 ETF', 'fund'), ('GLD', 'SPDR Gold Shares', 'fund'),
    ('BTC-USD', 'Bitcoin', 'crypto'), ('ETH-USD', 'Ethereum', 'crypto'), ('SOL-USD', 'Solana', 'crypto'), ('XRP-USD', 'XRP', 'crypto'), ('DOGE-USD', 'Dogecoin', 'crypto')]
DOW = set('AAPL AMGN AMZN AXP BA CAT CRM CSCO CVX DIS GOOGL GS HD HON IBM JNJ JPM KO MCD MMM MRK MSFT NKE NVDA PG SHW TRV UNH V WMT'.split())
SECTORS = {'Information Technology': 0, 'Technology': 0, 'Communication Services': 1, 'Telecommunications': 1, 'Consumer Discretionary': 2, 'Consumer Staples': 3, 'Health Care': 4, 'Financials': 5, 'Finance': 5, 'Industrials': 6, 'Energy': 7, 'Materials': 8, 'Basic Materials': 8, 'Utilities': 9, 'Real Estate': 10}
NAMES = {'GOOGL': 'Alphabet Class A', 'GOOG': 'Alphabet Class C', 'BRK/B': 'Berkshire Hathaway', 'TSM': 'Taiwan Semiconductor', 'T': 'AT&T', 'JPM': 'JPMorgan Chase', 'XOM': 'ExxonMobil', 'SPCX': 'SpaceX', 'ANT': 'Anthropic'}
NOT_STOCK = re.compile(r'warrant|preferred|\bunits?\b|notes due|debenture|zones|\d%|1/\d+|rights|depositary shares.*(interest|represent.*series)', re.I)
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


def is_open_day(d):
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def session(now):
    """The trading day that the latest US prices belong to, and whether it has ended."""
    n = now.astimezone(NY)
    if is_open_day(n.date()) and n.hour * 60 + n.minute >= 9 * 60 + 45:
        return n.date(), n.hour * 60 + n.minute >= 16 * 60 + 20
    d = n.date() - D.timedelta(days=1)
    while not is_open_day(d):
        d -= D.timedelta(days=1)
    return d, True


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


# ---------- prices ----------
def spark(symbols, rng='1y', interval='1d'):
    url = 'https://query1.finance.yahoo.com/v7/finance/spark?' + urllib.parse.urlencode({'symbols': ','.join(symbols), 'range': rng, 'interval': interval}, safe=',')
    out = {}
    for r in json.loads(get(url))['spark']['result'] or []:
        x = (r.get('response') or [None])[0]
        if not x or not x.get('timestamp'):
            continue
        m, pts = x['meta'], []
        for ts, c in zip(x['timestamp'], x['indicators']['quote'][0].get('close') or []):
            if c:
                pts.append((D.datetime.fromtimestamp(ts + (m.get('gmtoffset') or 0), UTC).date(), c))
        if pts:
            out[r['symbol']] = (m, pts)
    return out


def num(p):
    return float(f'{p:.6g}')


def thin(pts, today):
    """Daily points for three months, weekly before that. Flat list: day number, price, day number, price…"""
    by = {(d - BASE).days: p for d, p in pts if d >= BASE and (today - d).days <= 372}
    days, edge, out, last = sorted(by), (today - BASE).days - 92, [], -99
    for k in days:
        if k >= edge or k - last >= 7:
            out += [k, num(by[k])]
            last = k
    return out


def assets(day, now):
    old = {r[0]: r for r in load('assets.json', [])}
    got = spark([a[0] for a in ASSETS])
    if '^GSPC' not in got:
        raise RuntimeError('no index prices')
    rows = []
    for s, n, k in ASSETS:
        if s in got:
            m, pts = got[s]
            p = m['regularMarketPrice']
            c = m.get('regularMarketChangePercent')
            if c is None:
                prev = [v for d, v in pts if d < pts[-1][0]]
                c = 100 * (p / prev[-1] - 1) if prev else 0
            rows.append([s, n, k, p, round(c, 2), thin(pts, now.astimezone(NY).date())])
        elif s in old:
            rows.append(old[s])
    write('assets.json', rows)


def money(s):
    s = re.sub(r'[$,%]', '', s or '')
    try:
        return float(s)
    except ValueError:
        return 0.0


def tidy(n):
    n = re.sub(r'\(.*?\)', '', n)
    n = re.split(r'\s+(Class [A-Z]\b|Common (Stock|Share)|Ordinary Share|American Depositary|Capital Stock|Subordinate|Registered|New York Registry|ADS|ADR|Sponsored|Unsponsored|Depositary|Voting|Limited Voting)', n)[0]
    return re.sub(r',? (Inc\.?|Incorporated|Corporation|Corp\.?|N\.V\.|PBC|plc\.?|PLC|p\.l\.c\.|Ltd\.?|Limited|S\.A\.?|Company|Co\.)$', '', n.strip(' ,')).strip(' ,')


def stocks():
    old = {r[0]: r for r in load('stocks.json', [])}
    try:
        sp = {r['Symbol'].replace('.', '/'): r for r in csv.DictReader(io.StringIO(get('https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv').decode()))}
        if len(sp) < 450:
            raise ValueError(len(sp))
    except Exception as e:
        print('S&P list failed, keeping the last one', repr(e))
        sp = {r[0].replace('.', '/'): {'Security': r[1], 'GICS Sector': None} for r in old.values() if r[7] & 1}
    rows, seen = [], set()
    for ex in ('nasdaq', 'nyse'):
        data = json.loads(get(f'https://api.nasdaq.com/api/screener/stocks?tableonly=false&limit=25&exchange={ex}&download=true'))['data']['rows']
        print(f'stocks {ex}: {len(data)}')
        for r in data:
            s, cap, p = r['symbol'].strip(), money(r['marketCap']) / 1e9, money(r['lastsale'])
            if s in seen or not p or '^' in s or s == 'BRK/A' or NOT_STOCK.search(r['name']) or (cap < 2 and s not in sp):
                continue
            seen.add(s)
            sym = s.replace('/', '.')
            sector = SECTORS.get(sp[s]['GICS Sector'] if s in sp and sp[s]['GICS Sector'] else r['sector'], old.get(sym, [11] * 8)[6])
            rows.append([sym, NAMES.get(s) or (sp[s]['Security'] if s in sp else tidy(r['name'])), round(p, 2 if p >= 1 else 4), round(money(r['pctchange']), 2), round(cap, 1), int(money(r['volume']) / 1000), sector, (s in sp) | (s in DOW) << 1 | (ex == 'nasdaq') << 2])
    if len(rows) < 1000:
        raise RuntimeError(f'only {len(rows)} stocks')
    rows.sort(key=lambda r: -r[4])
    for r in rows[:150]:
        r[7] |= 8  # the largest companies, used for movers
    write('stocks.json', rows)


def history(day):
    """Once a day after the close: a fresh year of prices. Where Yahoo has none, today's close is added to what we have."""
    rows, old, out = load('stocks.json', []), {r[0]: r[1] for r in load('history.json', [])}, []
    got, syms, fails = {}, [r[0] for r in rows], 0
    for i in range(0, len(syms), 20):
        part = {s.replace('.', '-'): s for s in syms[i:i + 20]}
        try:
            for y, (_, pts) in spark(list(part)).items():
                if y in part:
                    got[part[y]] = thin(pts, day)
        except Exception as e:
            fails += 1
            print('history batch failed', repr(e))
            if fails >= 5 and not got:
                break
        time.sleep(.4)
    k = (day - BASE).days
    for r in rows:
        s, p, c = r[0], r[2], r[3]
        h = got.get(s)
        if not h:
            h = list(old.get(s, []))
            while h and h[-2] >= k:
                del h[-2:]
            if h and k - h[-2] <= 4:  # a split shows as a gap between the last close and the one implied by today's change
                q = p / (1 + c / 100) / h[-1]
                if q < .7 or q > 1.6:
                    h = [v if i % 2 == 0 else num(v * q) for i, v in enumerate(h)]
            h += [k, num(p)]
        out.append([s, h])
    print(f'history: {len(got)} of {len(rows)} from Yahoo')
    write('history.json', out)


def main():
    now = D.datetime.now(UTC)
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    day, closed = session(now)
    meta, bad = load('meta.json', {}), []

    def step(name, fn, *a):
        try:
            fn(*a)
            return True
        except Exception:
            bad.append(name)
            traceback.print_exc()
            return False

    if step('news', news, now):
        meta['news'] = stamp
    # Outside trading hours, stock prices only need one good run after the close.
    done = meta.get('closed') and meta.get('stocks') == meta.get('rest') == day.isoformat()
    if step('assets', assets, day, now):
        meta.update(assets=day.isoformat(), crypto=stamp)
    if not done and step('stocks', stocks):
        meta.update(stocks=day.isoformat(), rest=day.isoformat(), at=stamp, closed=closed)
    if closed and meta.get('rest') == day.isoformat() and meta.get('history') != day.isoformat() + 'c' and step('history', history, day):
        meta['history'] = day.isoformat() + 'c'
    write('meta.json', meta)
    print('meta', meta, 'failed:', bad or 'none')
    if len(bad) >= 3:
        sys.exit(1)


if __name__ == '__main__':
    main()
