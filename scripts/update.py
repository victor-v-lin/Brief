#!/usr/bin/env python3
"""Refreshes Brief's news.json and the coin charts in assets.json, and notes the time in meta.json.

Usage: update.py OUT_DIR   (OUT_DIR already holds the last good copy of each file)
Every source may fail on its own. A failed source keeps its last good data.
Uses only the Python standard library.
"""
import datetime as D, email.utils, glob, hashlib, html, json, os, re, sys, time, traceback
from html.parser import HTMLParser
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET

import signals

OUT = sys.argv[1] if len(sys.argv) > 1 else 'data'
UTC = D.timezone.utc
BASE = D.date(2025, 12, 1)  # Day 0 in every price history. The page uses the same date.
UA = 'Brief news reader (+https://github.com/victor-v-lin/Brief)'

FEEDS = {
    'world': [('BBC', 'https://feeds.bbci.co.uk/news/world/rss.xml'), ('NPR', 'https://feeds.npr.org/1004/rss.xml')],
    'us': [('PBS NewsHour', 'https://www.pbs.org/newshour/feeds/rss/headlines'), ('NPR', 'https://feeds.npr.org/1003/rss.xml')],
    'business': [('CNBC', 'https://www.cnbc.com/id/100003114/device/rss/rss.html'), ('NPR', 'https://feeds.npr.org/1006/rss.xml')],
    'bay': [('KQED', 'https://ww2.kqed.org/news/feed/'), ('Tri-City Voice', 'https://tricityvoice.com/feed/'), ('CBS Bay Area', 'https://www.cbsnews.com/sanfrancisco/latest/rss/local-news'), ('SFGATE', 'https://www.sfgate.com/bayarea/feed/Bay-Area-News-429.php'), ('NBC Bay Area', 'https://www.nbcbayarea.com/news/local/feed/'), ('San José Spotlight', 'https://sanjosespotlight.com/feed/'), ('Berkeleyside', 'https://www.berkeleyside.org/feed/')],
    'tech': [('Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'), ('The Verge', 'https://www.theverge.com/rss/index.xml')],
    'science': [('NPR', 'https://feeds.npr.org/1007/rss.xml'), ('Phys.org', 'https://phys.org/rss-feed/breaking/')],
    'health': [('NPR', 'https://feeds.npr.org/1128/rss.xml'), ('CBS News', 'https://www.cbsnews.com/latest/rss/health')],
    'sports': [('CBS Sports', 'https://www.cbssports.com/rss/headlines/'), ('BBC Sport', 'https://feeds.bbci.co.uk/sport/rss.xml')],
    'crypto': [('Cointelegraph', 'https://cointelegraph.com/rss'), ('Decrypt', 'https://decrypt.co/feed')],
}
PER_TOPIC, MAX_AGE = 14, 5 * 86400
LIMIT = {'bay': 36}  # more room for local news
AGE = {'Tri-City Voice': 9 * 86400}  # a weekly paper
# Which part of the Bay Area a local story is about. The app lists the reader's own area first.
AREAS = {
    'tri': r'Fremont|Newark|Union City|Tri-Cit(y|ies)|Hayward|Milpitas|Niles',
    'east': r'Oakland|Berkeley|Alameda|Richmond(?! District)|Contra Costa|Concord|Walnut Creek|San Leandro|Livermore|Pleasanton|Dublin|San Ramon|Danville|Antioch|Oakley|Pittsburg|Martinez|Emeryville|Castro Valley|East Bay|Fremont|Newark|Union City|Hayward',
    'south': r'San Jos[eé]|Santa Clara|Sunnyvale|Cupertino|Mountain View|Palo Alto|Stanford|Gilroy|Morgan Hill|Los Gatos|South Bay|Silicon Valley|Milpitas',
    'sf': r'San Francisco(?! Bay)|SFO|Daly City|San Mateo|Redwood City|Burlingame|Pacifica|Half Moon Bay|Menlo Park|Peninsula',
    'north': r'Marin|Sonoma|Napa|Santa Rosa|Petaluma|Vallejo|Solano|San Rafael|Novato|Healdsburg|Vacaville|Fairfield|North Bay',
}
HOME = {'Tri-City Voice': 'tri', 'San José Spotlight': 'south', 'Berkeleyside': 'east'}
ADS = re.compile(r'promo code|bonus bets?|bonus code|sportsbook|betting (picks|odds)|best bets|DraftKings|FanDuel|BetMGM|coupon', re.I)

# Publishers whose license lets others show the whole article, with credit. Do not add one here without
# reading its republishing rules. ProPublica, for example, does not allow automatic republishing.
#   KFF Health News  CC BY-NC-ND, feeds welcome    https://kffhealthnews.org/syndication/
#   The Conversation CC BY-ND, counter required    https://theconversation.com/republishing-guidelines
#   Stateline        CC BY-NC-ND                   https://stateline.org/republishing-guidelines
#   NASA             US government work            https://www.usa.gov/government-copyright
#   Futurity         CC BY                         https://www.futurity.org/about/
#   Global Voices    CC BY                         https://globalvoices.org/about/global-voices-attribution-policy/
#   CalMatters       own terms, no ads sold against a story, newsletter link required; commentary is left out
#                    https://calmatters.org/about/republish/
ND, NCND, BY, BY4, US = ('CC BY-ND 4.0', 'https://creativecommons.org/licenses/by-nd/4.0/'), ('CC BY-NC-ND 4.0', 'https://creativecommons.org/licenses/by-nc-nd/4.0/'), ('CC BY 3.0', 'https://creativecommons.org/licenses/by/3.0/'), ('CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'), ('US government work', 'https://www.usa.gov/government-copyright')
CALM = ('CalMatters’ republishing terms', 'https://calmatters.org/about/republish/')
OPEN = {
    'world': [('Global Voices', 'https://globalvoices.org/feed/', BY), ('The Conversation', 'https://theconversation.com/global/articles.atom', ND)],
    'us': [('CalMatters', 'https://calmatters.org/feed/', CALM), ('Stateline', 'https://stateline.org/feed/', NCND), ('The Conversation', 'https://theconversation.com/us/politics/articles.atom', ND)],
    'business': [('The Conversation', 'https://theconversation.com/us/business/articles.atom', ND)],
    'tech': [('The Conversation', 'https://theconversation.com/us/technology/articles.atom', ND)],
    'science': [('NASA', 'https://www.nasa.gov/news-release/feed/', US), ('Futurity', 'https://www.futurity.org/feed/', BY4), ('The Conversation', 'https://theconversation.com/us/environment/articles.atom', ND)],
    'health': [('KFF Health News', 'https://kffhealthnews.org/feed/', NCND), ('The Conversation', 'https://theconversation.com/us/health/articles.atom', ND)],
}
OPEN_MAX, OPEN_AGE = 4, 16 * 86400
# Stories that these publishers only carry for someone else are not theirs to share.
NOT_THEIRS = re.compile(r'all rights reserved|(re)?published (here )?(with permission|under (a|an) (content|media|partnership))|(story|article|piece|post|report) (was|is|has been) (first |originally |co-)*(re)?(published|produced|appeared) (first )?(by|on|in|at|from|with) (?!KFF|The Conversation|Stateline|Global Voices|CalMatters)|originally appeared (on|in|at) (?!KFF|The Conversation|Stateline|Global Voices|CalMatters)|Associated Press|partnership (that includes|with) ', re.I)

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


def short(s, limit=480):
    s = re.sub(r'(The post .* appeared first on .*|Read full article|Comments|\[…\]|\[\.\.\.\])$', '', s).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    end = max(cut.rfind('. '), cut.rfind('? '), cut.rfind('! '))
    return cut[:end + 1] if end > 60 else cut[:cut.rfind(' ')].rstrip(',;:') + '…'


class Clean(HTMLParser):
    """Rebuilds an article from plain text and a few safe tags. The words stay as published; pictures and embeds are left out."""
    KEEP = {'p': 'p', 'h1': 'h2', 'h2': 'h2', 'h3': 'h3', 'h4': 'h3', 'ul': 'ul', 'ol': 'ol', 'li': 'li', 'blockquote': 'blockquote', 'strong': 'b', 'b': 'b', 'em': 'i', 'i': 'i', 'br': 'br', 'a': 'a', 'sup': 'sup', 'sub': 'sub'}
    SKIP = {'figure', 'figcaption', 'script', 'style', 'svg', 'noscript', 'form', 'button', 'aside', 'table', 'video', 'audio', 'object', 'iframe', 'select', 'template'}
    EMBED = {'iframe', 'table', 'video', 'audio', 'object'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.open, self.skip, self.gaps, self.counter = [], [], [], 0, ''

    def handle_starttag(self, t, a):
        a = dict(a)
        if t in self.EMBED:
            self.gaps += 1
        if t == 'img' and re.match(r'https://counter\.theconversation\.com/content/\d+/count\.gif', a.get('src') or ''):
            self.counter = a['src']
        if t in self.SKIP:
            self.skip.append(t)
        elif not self.skip and t in self.KEEP:
            k = self.KEEP[t]
            if k == 'br':
                self.out.append('<br>')
                return
            href = (a.get('href') or '').strip()
            if k == 'a' and not re.match(r'https?://', href):
                k = ''
            self.open.append((t, k))
            if k:
                self.out.append(f'<a href="{html.escape(href)}">' if k == 'a' else f'<{k}>')

    def handle_endtag(self, t):
        if self.skip:
            if t in self.skip:
                while self.skip.pop() != t:
                    pass
        elif any(o == t for o, _ in self.open):
            while True:
                o, k = self.open.pop()
                if k:
                    self.out.append(f'</{k}>')
                if o == t:
                    break

    def handle_data(self, d):
        if not self.skip:
            self.out.append(html.escape(d, quote=False))

    def result(self):
        self.close()
        while self.open:
            k = self.open.pop()[1]
            if k:
                self.out.append(f'</{k}>')
        s = ''.join(self.out).replace('\xa0', ' ')
        for _ in range(3):
            s = re.sub(r'<(p|h2|h3|li|b|i|a|ul|ol|blockquote)(?: [^>]*)?>\s*</\1>', '', s)
        return re.sub(r'\s+', ' ', s).strip()


WHY = []  # shown in the job's log


def full_story(f, item, lic):
    c = Clean()
    c.feed(f.get('encoded') or f.get('content') or '')
    body = c.result()
    text = plain(body)
    WHY.append('short' if len(text) < 1200 else 'not theirs' if NOT_THEIRS.search(text) else 'cut off' if re.search(r'(…|\[…\]|\.\.\.)$', text) else 'no counter' if item['src'] == 'The Conversation' and not c.counter else 'ok')
    if len(text) < 1200 or NOT_THEIRS.search(text) or re.search(r'(…|\[…\]|\.\.\.)$', text):
        return None
    if item['src'] == 'CalMatters' and '/commentary/' in item['u']:
        return None  # opinion pieces need a different credit line
    if item['src'] == 'The Conversation' and not c.counter:
        return None  # their counter is a condition of republishing
    by = plain(f.get('creator') or f.get('author_name') or '') if item['src'] != 'NASA' else 'NASA'
    if not by:
        return None
    return {'id': item['id'], 'by': by[:300], 'html': body, 'gaps': c.gaps, 'lic': lic[0], 'licurl': lic[1], 'counter': c.counter, 'min': max(1, round(len(text.split()) / 220))}


def parse_feed(data, src, topic, now, lic=None):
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
            if k == 'author':
                names = [n.text for n in c if n.tag.split('}')[-1] == 'name' and n.text]
                f['author_name'] = ', '.join(filter(None, [f.get('author_name')] + names))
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
        if not t or not s or s.lower() == t.lower() or p.scheme != 'https' or not -3600 < age < (OPEN_AGE if lic else AGE.get(src, MAX_AGE)) or ADS.search(t):
            continue
        k = list(dict.fromkeys(v for r, v in MENTIONS.items() if re.search(r'\b(?:' + r + r')', t + ' . ' + s)))[:3]
        item = {'id': hashlib.sha1(u.encode()).hexdigest()[:10], 'c': topic, 't': t[:160], 's': s, 'src': src, 'u': u, 'd': min(d, now).astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'), 'k': k}
        if topic == 'bay':
            item['a'] = [a for a, r in AREAS.items() if re.search(r'\b(?:' + r + r')\b', t + ' . ' + s)] or ([HOME[src]] if src in HOME else [])
        if lic:
            item['full'] = full_story(f, item, lic)
            if not item['full']:
                continue
        out.append(item)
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
        # Whole articles come after the first few headlines, so breaking news still leads.
        whole = []
        for src, url, lic in OPEN.get(topic, []):
            try:
                found = parse_feed(get(url), src, topic, now, lic)
                print(f'full {topic} {src}: {len(found)}', {w: WHY.count(w) for w in set(WHY)})
                WHY.clear()
                whole.append(found[:3 if src == 'The Conversation' else OPEN_MAX])  # a selection, never everything
            except Exception as e:
                print(f'full {topic} {src}: failed, {e!r}')
        whole = [l[i] for i in range(OPEN_MAX) for l in whole if i < len(l) and l[i]['u'] not in seen][:7]
        for w in whole:
            seen.update((w['u'], w['t'].lower()))
        got = []
        for i in range(max(map(len, lists), default=0)):  # take turns between publishers, keeping each one's own order
            for l in lists:
                if i < len(l) and l[i]['u'] not in seen and l[i]['t'].lower() not in seen and len(got) < LIMIT.get(topic, PER_TOPIC) - len(whole):
                    seen.update((l[i]['u'], l[i]['t'].lower()))
                    got.append(l[i])
        for i, w in enumerate(whole):
            got.insert(min(len(got), 2 + 2 * i), w)
        good += bool(got)
        topics[topic] = got or [n for n in old if n['c'] == topic]
    if not good:
        raise RuntimeError('no feed worked')
    rows = [l[i] for i in range(max(map(len, topics.values()))) for l in topics.values() if i < len(l)]
    os.makedirs(path('full'), exist_ok=True)
    for n in rows:
        if n.get('full'):
            f = n.pop('full')
            n['f'] = f['min']  # minutes to read; also marks that a whole article is available
            write(f"full/{n['id']}.json", f)
    keep = {n['id'] for n in rows if n.get('f')}
    for old_file in glob.glob(path('full/*.json')):
        if os.path.basename(old_file)[:-5] not in keep:
            os.remove(old_file)
    write('news.json', rows)
    print('stories:', len(rows), 'whole:', len(keep))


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
    for name, fn in (('news', news), ('crypto', coins), ('signals', lambda _: signals.run(get, load, write))):
        try:
            fn(now)
            meta[name] = stamp
        except Exception:
            bad.append(name)
            traceback.print_exc()
    write('meta.json', meta)
    print('meta', meta, 'failed:', bad or 'none')
    if len(bad) >= 2:
        sys.exit(1)


if __name__ == '__main__':
    main()
