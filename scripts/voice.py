#!/usr/bin/env python3
"""Records Brief's full stories in a natural voice: Kokoro (Apache 2.0), af_heart, the same voice as Cedar and Lambfold.

Usage: voice.py DATA_DIR OUT_DIR MODEL_DIR [MINUTES]
DATA_DIR holds news.json and full/. OUT_DIR holds the recordings so far: ID.mp3, and voice.json with
{story id: [fingerprint of its words, seconds]}. A story whose words changed is recorded again, and recordings of
stories that are gone are deleted. Stops starting new ones after MINUTES, so the rest wait for the next run.
Prints "changed=true" or "changed=false" last. Needs kokoro-onnx and ffmpeg.
"""
import glob, hashlib, json, os, re, subprocess, sys, time
from html.parser import HTMLParser

VOICE, PACE, RATE = 'af_heart', 1.0, 24000
# Publishers whose license (or public domain) covers every format, sound included, as long as the words stay the same.
# CalMatters has its own terms, which say nothing we have read about audio, so its stories use the device's voice.
LICENSES = ('CC BY', 'US government work')


class Blocks(HTMLParser):
    """The story's paragraphs, headings and list items as plain text, without footnote numbers."""
    def __init__(self):
        super().__init__()
        self.out, self.skip = [''], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('p', 'h2', 'h3', 'li', 'blockquote', 'ul', 'ol'):
            self.out.append('')
        elif tag == 'br':
            self.out[-1] += ' '
        self.skip += tag == 'sup'

    def handle_endtag(self, tag):
        if tag in ('p', 'h2', 'h3', 'li', 'blockquote', 'ul', 'ol'):
            self.out.append('')
        self.skip = max(0, self.skip - (tag == 'sup'))

    def handle_data(self, d):
        if not self.skip:
            self.out[-1] += d


def parts(story, full):
    b = Blocks()
    b.feed(full['html'])
    body = [re.sub(r'\s+', ' ', x).strip() for x in b.out]
    return [story['t'], f"By {full['by']}, {story['src']}."] + [x for x in body if re.search(r'\w', x)]


TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
SHORT = {'Gov': 'Governor', 'Sen': 'Senator', 'Sens': 'Senators', 'Rep': 'Representative', 'Reps': 'Representatives', 'Lt': 'Lieutenant', 'Gen': 'General', 'Sgt': 'Sergeant', 'Prof': 'Professor', 'Rev': 'Reverend', 'Jr': 'Junior', 'Sr': 'Senior', 'vs': 'versus', 'Inc': 'Incorporated', 'Corp': 'Corporation', 'Co': 'Company', 'No': 'Number', 'Calif': 'California', 'Dept': 'Department', 'Cal': 'California', 'Prop': 'Proposition', 'approx': 'approximately',
         'Jan': 'January', 'Feb': 'February', 'Aug': 'August', 'Sept': 'September', 'Oct': 'October', 'Nov': 'November', 'Dec': 'December', 'Dr': 'Doctor', 'Mr': 'Mister', 'Mrs': 'Missus', 'Ms': 'Miz'}
BIG = {'K': 'thousand', 'M': 'million', 'B': 'billion', 'T': 'trillion', 'bn': 'billion', 'm': 'million'}


def two(n):
    return ONES[n] if n < 20 else TENS[n // 10 - 2] + ('-' + ONES[n % 10] if n % 10 else '')


def year(y):
    a, b = divmod(y, 100)
    if 2000 <= y < 2010:
        return 'two thousand' + (' ' + ONES[b] if b else '')
    return two(a) + (' hundred' if not b else ' oh ' + ONES[b] if b < 10 else ' ' + two(b))


def decade(w):
    return re.sub('y$', 'ies', w) if w.endswith('y') else w + 's'


def say(t):
    """Writes out what a person would say. Only the sound changes; the words on the page stay as they are."""
    t = t.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"').replace('\u00a0', ' ').replace('\u00ad', '')
    t = re.sub(r'https?://(?:www\.)?([\w.-]+)\S*', r'\1', t)
    t = re.sub(r'\b(No|Co)\.(?= [\d])', lambda m: SHORT[m[1]], t)
    t = re.sub(r'\b(' + '|'.join(k for k in SHORT if k not in ('No', 'Co')) + r')\.', lambda m: SHORT[m[1]], t)

    def money(m):
        sign, n, size = {'$': 'dollar', '£': 'pound', '€': 'euro'}[m[1]], m[2], BIG.get(m[3] or '', m[3] or '') or (m[4] or '').strip()
        if size:
            return f'{n} {size} {sign}s'
        if re.search(r'\.\d\d$', n):
            a, c = n.split('.')
            return f"{a} {sign}{'' if a == '1' else 's'}" + (f' and {int(c)} ' + ('pence' if sign == 'pound' else 'cents') if int(c) else '')
        return f"{n} {sign}{'' if n == '1' else 's'}"
    t = re.sub(r'(?:US|A|C)?([$£€])(\d[\d,]*(?:\.\d+)?)(?:(K|M|B|T|bn|m)\b|[ -](thousand|million|billion|trillion))?', money, t)
    t = re.sub(r'(\d)\s*[–—-]\s*(?=[\d])', r'\1 to ', t) if not re.search(r'\d{3}-\d{4}', t) else t
    t = re.sub(r"\b'?(1[89]\d0|20[1-9]0)s\b", lambda m: re.sub(r'(\S+)$', lambda w: decade(w[1]), year(int(m[1]))), t)
    t = re.sub(r"(?<![\w.,])(?<!\d-)(1[1-9]\d\d|20\d\d)(?![\w]|,\d|\.\d|%)(?! (?:people|dollars|miles|feet|acres|homes|workers|pounds|students|jobs|times|deaths|cases|kilometers))", lambda m: year(int(m[1])), t)
    t = re.sub(r'\b(\d+)\s?°\s?([FC])\b', lambda m: f"{m[1]} degrees {'Fahrenheit' if m[2] == 'F' else 'Celsius'}", t)
    t = re.sub(r'(\d)\s?km\b', r'\1 kilometers', t)
    t = re.sub(r'(\d)\s?mph\b', r'\1 miles per hour', t)
    t = re.sub(r'(\d)\s?kg\b', r'\1 kilograms', t)
    t = re.sub(r'\b(R|D)-(?=[A-Z][a-z])', lambda m: {'R': 'Republican of ', 'D': 'Democrat of '}[m[1]], t)
    t = re.sub(r'\bAP\b', 'A.P.', re.sub(r'\b(GOP|APOD)\b', lambda m: '.'.join(m[1]) + '.', t))
    t = re.sub(r'\bUS\b', 'U.S.', re.sub(r'\bUK\b', 'U.K.', t))
    t = re.sub(r'\b((?:[A-Za-z]\.)+[A-Za-z])\.(?!$)', r'\1', t)  # No stop after "U.S." in the middle of a sentence.
    t = re.sub(r'\b([A-Z])\.(?= [A-Z])', r'\1', t)  # Nor after a middle initial.
    t = t.replace(' & ', ' and ').replace('&', ' and ').replace('…', '.').replace('...', '.')
    return re.sub(r'\s+', ' ', re.sub(r'\s*(?:—|–| - )\s*', ', ', t)).strip()


def pieces(t, most=280):
    """Whole sentences, joined up to a comfortable length, so the voice keeps its flow."""
    out = ['']
    for s in re.findall(r'.+?(?:[.!?]["\')]*(?=\s|$)|$)\s*', t):
        if out[-1] and len(out[-1]) + len(s) > most:
            out.append('')
        out[-1] += s
    return [x.strip() for x in out if re.search(r'\w', x)]


def fingerprint(story, full):
    # The app works this out too (voiceKey in index.html), so changed words never play an old recording.
    return hashlib.sha256((story['t'] + '\n' + full['by'] + '\n' + full['html']).encode()).hexdigest()[:12]


def main():
    data, out, models = sys.argv[1:4]
    stop = time.time() + 60 * float(sys.argv[4] if len(sys.argv) > 4 else 20)
    os.makedirs(out, exist_ok=True)
    try:
        index = json.load(open(f'{out}/voice.json'))
    except Exception:
        index = {}
    before, todo, want = json.dumps(index), [], set()
    for n in json.load(open(f'{data}/news.json')):
        if not n.get('f'):
            continue
        try:
            f = json.load(open(f"{data}/full/{n['id']}.json"))
        except Exception:
            continue
        if not f['lic'].startswith(LICENSES):
            continue
        want.add(n['id'])
        key = fingerprint(n, f)
        if index.get(n['id'], [''])[0] != key or not os.path.exists(f"{out}/{n['id']}.mp3"):
            index.pop(n['id'], None)
            todo.append((n, f, key))
    index = {k: v for k, v in index.items() if k in want}
    done = 0
    if todo:
        import numpy as np
        from kokoro_onnx import Kokoro
        from kokoro_onnx.tokenizer import Tokenizer
        voice, tk = Kokoro(f'{models}/kokoro-v1.0.onnx', f'{models}/voices-v1.0.bin'), Tokenizer()

        def read(t):
            p = re.sub(r'\.(?=\S)', '', tk.phonemize(say(t), 'en-us')).replace('ˈɛnvˈɪdiɚ', 'ɛnvˈɪdiə')
            a, _ = voice.create(p, voice=VOICE, speed=PACE, is_phonemes=True)
            loud = np.where(np.abs(a) > .01)[0]
            return a[max(0, loud[0] - 800):loud[-1] + 1600].astype('float32')
        for n, f, key in todo:
            if time.time() > stop:
                break
            try:
                sound, words = [], 0
                for i, p in enumerate(parts(n, f)):
                    words += len(p.split())
                    for s in pieces(p):
                        sound += [read(s), np.zeros(int(RATE * .22), 'float32')]
                    sound.append(np.zeros(int(RATE * (.55 if i < 2 else .33)), 'float32'))
                a = np.concatenate(sound)
                length = len(a) / RATE
                if not .2 < length / words < .9:  # People read about 2.5 words a second. Far from that, something broke.
                    raise ValueError('odd length')
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(RATE), '-ac', '1', '-i', '-', '-af', 'loudnorm=I=-18:TP=-2:LRA=9', '-ar', str(RATE), '-c:a', 'libmp3lame', '-b:a', '40k', f"{out}/{n['id']}.mp3"], input=a.tobytes(), check=True)
                index[n['id']] = [key, round(length)]
                done += 1
            except Exception as e:
                print('skipped', n['id'], repr(e))
    for file in glob.glob(f'{out}/*.mp3'):
        if os.path.basename(file)[:-4] not in index:
            os.remove(file)
    json.dump(index, open(f'{out}/voice.json', 'w'), separators=(',', ':'))
    print('recorded:', done, 'waiting:', len(todo) - done, 'in all:', len(index))
    print('changed=' + str(json.dumps(index) != before).lower())


if __name__ == '__main__':
    main()
