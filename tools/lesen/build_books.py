"""
Builds the books for the reader app (src/lesen/books/).

    python3 tools/lesen/build_books.py            # all books
    python3 tools/lesen/build_books.py grimm      # only some books
    python3 tools/lesen/build_books.py --chapters # only show how the books are split, write nothing

What it does, for every book in tools/lesen/books.json:
  1. downloads the plain text from Project Gutenberg (kept in tools/lesen/cache/)
  2. cuts it into chapters and paragraphs and cleans it up
  3. finds the base form of every word (gingen -> gehen, Häuser -> Haus), also
     separable verbs (fängt ... an -> anfangen), with the HanTa tagger
  4. looks up gender, plural and English meaning in the Ding dictionary
     (German-English, GPL) and in the german-nouns list (Wiktionary)
  5. writes src/lesen/books/<id>/dict.json + ch<N>.json and src/lesen/books/index.json

Needs (once):
    pip install HanTa german-nouns
    (german-nouns may need: pip install --no-deps german-nouns)
    the Ding dictionary: on Ubuntu/Debian it is downloaded automatically
    (apt-get download trans-de-en); otherwise put the file 'de-en' from
    https://dict.tu-chemnitz.de into tools/lesen/cache/de-en.txt
Afterwards run  py build.py  to copy the app into docs/.
"""
import csv
import json
import re
import subprocess
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CACHE = HERE / 'cache'
OUT = ROOT / 'src' / 'lesen' / 'books'
CONFIG = json.loads((HERE / 'books.json').read_text('utf-8'))
MAX_PART_WORDS = 3000   # longer chapters are cut into parts of about this size
MIN_CHAPTER_WORDS = 40  # shorter "chapters" are joined to the next one

# ---------------------------------------------------------------- download

def gutenberg_text(num):
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f'pg{num}.txt'
    if not f.exists():
        url = f'https://www.gutenberg.org/cache/epub/{num}/pg{num}.txt'
        print('  downloading', url)
        with urllib.request.urlopen(url, timeout=60) as r:
            f.write_bytes(r.read())
        time.sleep(1)
    return f.read_text('utf-8')


def ding_file():
    f = CACHE / 'de-en.txt'
    if f.exists():
        return f
    CACHE.mkdir(exist_ok=True)
    print('  downloading the Ding dictionary (apt-get download trans-de-en)')
    subprocess.run(['apt-get', 'download', 'trans-de-en'], cwd=CACHE, check=True)
    deb = sorted(CACHE.glob('trans-de-en_*.deb'))[-1]
    subprocess.run(['dpkg-deb', '-x', str(deb), str(CACHE / 'ding')], check=True)
    (CACHE / 'ding' / 'usr' / 'share' / 'trans' / 'de-en').rename(f)
    return f

# ---------------------------------------------------------------- splitting

def body(txt):
    txt = txt.replace('\r', '').lstrip('﻿')
    s = re.search(r'\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n', txt)
    e = re.search(r'\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG', txt)
    return txt[s.end() if s else 0: e.start() if e else len(txt)]


def blocks(t):
    """[(empty lines before, block text)]"""
    out, pre = [], 0
    for chunk in re.split(r'(\n\s*\n)', t):
        if not chunk.strip():
            pre += chunk.count('\n') - 1
            continue
        out.append((pre, chunk.strip('\n')))
        pre = 0
    return out


ILLUS = re.compile(r'^\[(Illustration|Abbildung)[^\]]*\]$', re.S)
SCENE = re.compile(r'^[\s*·.]+$')


def short_title(b):
    lines = b.strip().split('\n')
    return len(lines) <= 3 and all(len(l.strip()) < 70 for l in lines)


def one_line(b):
    return '\n' not in b.strip() and len(b.strip()) < 90


def split_book(book):
    bl = blocks(body(gutenberg_text(book['gutenberg'])))
    mode = book['mode']
    stop = book.get('stop')
    if stop:
        for i in range(len(bl) - 1, -1, -1):
            if bl[i][1].strip().startswith(stop):
                cut = i
                break
        else:
            sys.exit(f'{book["id"]}: stop text "{stop}" not found')
        # stop at the first match after the start of the story
        firsts = [i for i, (_, b) in enumerate(bl) if b.strip().startswith(stop)]
        start_i = 0
        if book.get('start'):
            start_i = next((i for i, (_, b) in enumerate(bl) if b.strip() == book['start']), 0)
        later = [i for i in firsts if i > start_i]
        bl = bl[:later[0] if later else cut]

    heads = []  # indexes of title blocks
    if mode == 'pre':
        mp = book.get('min_pre', 3)
        heads = [i for i, (pre, b) in enumerate(bl) if pre >= mp and one_line(b)
                 and not ILLUS.match(b.strip()) and not SCENE.match(b)]
    elif mode == 'illus':
        heads = [i + 1 for i, (pre, b) in enumerate(bl[:-1])
                 if b.strip() == '[Illustration]' and short_title(bl[i + 1][1])]
    elif mode == 'numbered':
        heads = [i for i, (pre, b) in enumerate(bl) if b.strip() == book['start']]
        heads += [i for i, (pre, b) in enumerate(bl) if re.fullmatch(r'\d+\.', b.strip()) and i > heads[0]]
    elif mode == 'single':
        first = next(i for i, (_, b) in enumerate(bl) if len(b) > 300)
        heads = [first - 1]

    if book.get('start') and mode != 'single':
        first = next((i for i in heads if bl[i][1].strip() == book['start']), None)
        if first is None:
            sys.exit(f'{book["id"]}: start title "{book["start"]}" not found among {[bl[i][1].strip() for i in heads][:20]}')
        heads = [i for i in heads if i >= first]

    chapters = []
    for n, h in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(bl)
        if mode == 'single':
            title = book['title']
        elif mode == 'numbered':
            title = f'Kapitel {n + 1}'
        else:
            title = re.sub(r'\s+', ' ', bl[h][1].strip())
        title = book.get('titles', {}).get(title, title)
        title = clean_inline(title).rstrip('.').strip()
        paras = [p for p in (clean_block(b) for _, b in bl[h + 1:end]) if p]
        if paras and len(paras[0].split()) <= 4 and not re.search(r'[.!?:»"„]', paras[0]):
            paras = paras[1:]  # the author's name under the title
        if title in book.get('drop', []):
            continue
        if paras:
            chapters.append({'title': title, 'paras': paras})

    merged = [ch for ch in chapters if words(ch) >= MIN_CHAPTER_WORDS]  # leaves out notes like "here stood ..."
    if mode == 'numbered':
        for n, ch in enumerate(merged):
            ch['title'] = f'Kapitel {n + 1}'
    return [part for ch in merged for part in cut_parts(ch)]


def words(ch):
    return sum(len(p.split()) for p in ch['paras'])


def cut_parts(ch):
    total = words(ch)
    n = round(total / MAX_PART_WORDS)
    if total <= MAX_PART_WORDS * 1.3 or n < 2:
        return [ch]
    size = total / n
    parts, cur, count = [], [], 0
    for p in ch['paras']:
        cur.append(p)
        count += len(p.split())
        if count >= size * (len(parts) + 1) and len(parts) < n - 1:
            parts.append(cur)
            cur = []
    if cur:
        parts.append(cur)
    return [{'title': f'{ch["title"]} ({i + 1}/{len(parts)})', 'paras': p} for i, p in enumerate(parts)]


def clean_inline(s):
    s = re.sub(r'\[(Illustration|Abbildung)[^\]]*\]', '', s)
    s = re.sub(r'\[S\. ?\d+\]', '', s)          # page numbers
    s = re.sub(r'\s*\[(Fußnote|Anmerkung)[^\]]*\]', '', s)  # footnotes in the text
    s = re.sub(r'\[\d+\]|\(\d+\)', '', s)        # footnote marks
    s = re.sub(r'[~_#]([^~_#\n]+)[~_#]', r'\1', s)  # spaced / italic marks
    s = s.replace('·', ' ').replace(' -- ', ' – ').replace('--', '–')
    s = re.sub(r'[ \t]+', ' ', s)
    return s.strip()


def clean_block(b):
    if ILLUS.match(b.strip()):
        return ''
    if SCENE.match(b):
        return '⁂'
    if re.match(r'^(Fußnote|Fußnoten:|Anmerkung)', b.strip()):
        return ''
    lines = b.split('\n')
    verse = len(lines) > 1 and all(l.startswith('  ') or not l.strip() for l in lines)
    if verse:
        return '\n'.join(clean_inline(l) for l in lines if l.strip())
    return clean_inline(' '.join(l.strip() for l in lines))

# ---------------------------------------------------------------- dictionary

BRACKETS = re.compile(r'\{[^}]*\}|\([^)]*\)|\[[^\]]*\]|<[^>]*>| /[^/]+/')
OBJECTS = re.compile(r'^(?:(?:\(?(?:etw|jdn|jdm|jds|sb|sth)\.\)?(?:/(?:etw|jdn|jdm|jds)\.)*|sich|\(sich\))\s+)+')
BAD_TAGS = ('[fig.]', '[übtr.]', '[slang]', '[obs.]', '[veraltet]', '[vulg.]', '[pej.]', '[humor.]', '[rare]',
            '[Ös.]', '[Schw.]', '[Süddt.]', '[Norddt.]', '[Mittelwestdt.]', '[Westdt.]', '[Ostdt.]', '[BW]', '[Bayr.]',
            '[poet.]', '[archaic]', '[dialect]', '[Austr.]', '[Sc.]', '[Ir.]', '[NZ]', '[Can.]', '[ugs.]', '[coll.]', '[geh.]')
FINE_TAGS = ('[soc.]', '[Br.]', '[Am.]', '[relig.]', '[zool.]', '[bot.]', '[ornith.]', '[cook.]', '[agr.]')
TAG = re.compile(r'\[[^\]]+\]')


def headwords(seg):
    """'jdn. kennen; gehen {vi}' -> ['kennen', 'gehen']"""
    out = []
    for part in seg.split(';'):
        w = OBJECTS.sub('', BRACKETS.sub('', part).strip()).strip()
        if w and not w.startswith('-'):
            out.append(w)
    return out


def english_score(sense):
    """How common the English words of a meaning are (wordfreq Zipf scale, about 1-7)."""
    from wordfreq import zipf_frequency
    s = re.sub(r'\([^)]*\)|\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\bsb\.|\bsth\.|’s', ' ', sense.split(';')[0])
    ws = [w for w in re.findall(r"[A-Za-z]+", s) if w.lower() not in ('to', 'a', 'an', 'the', 'of', 'oneself')]
    if not ws:
        return 3.0
    return sum(zipf_frequency(w, 'en') for w in ws) / len(ws)


def load_ding():
    index = defaultdict(list)   # headword -> [(position in the head, entry)]
    known = set()               # every German word in the dictionary (lowercase)
    forms = {}                  # verb form -> infinitive, from the conjugation lists
    for no, line in enumerate(ding_file().read_text('utf-8').splitlines()):
        if line.startswith('#') or ' :: ' not in line:
            continue
        de, en = line.split(' :: ', 1)
        dsegs = [s.strip() for s in de.split(' | ')]
        esegs = [s.strip() for s in en.split(' | ')]
        for w in re.findall(r'[A-Za-zÄÖÜäöüß]+', de):
            known.add(w.lower())
        head = dsegs[0]
        hw = headwords(head)
        marks = ' '.join(re.findall(r'\{([^}]*)\}', head))
        tags = TAG.findall(head.split(';')[0]) + TAG.findall(esegs[0].split(';')[0])
        gender = next((g for g in ('m', 'f', 'n') if re.search(r'\{' + g + r'\}', head)), None)
        plural = None
        if gender and len(dsegs) > 1 and '{pl}' in dsegs[1]:
            plural = (headwords(dsegs[1].split(';')[0]) or [None])[0]
        verb = bool(re.search(r'\{v[tir]?\}', head)) or esegs[0].startswith('to ')
        verbforms = None
        if verb and len(dsegs) >= 4 and len(hw) == 1 and ' ' not in hw[0]:
            pp = headwords(dsegs[2])[:1]
            past = next((s for s in dsegs if s.startswith('ich/er/sie ') and 'würde' not in s), None)
            perf = next((s for s in dsegs if s.startswith('er/sie ist/war') or s.startswith('er/sie hat/hatte')), None)
            if pp and past and ' ' not in pp[0]:
                past = OBJECTS.sub('', past.replace('ich/er/sie ', '').split(';')[0].strip())
                aux = 'ist' if perf and 'ist/war' in perf else 'hat'
                verbforms = f'{past} · {aux} {pp[0]}'
                inf = hw[0]
                forms.setdefault(pp[0].lower(), inf)
                forms.setdefault(headwords(dsegs[1])[0].lower() if headwords(dsegs[1]) else '', inf)
                for s in dsegs:
                    m = re.match(r'^(?:ich/er/sie|er/sie|ich|du|wir/sie) (\S+)$', OBJECTS.sub('', s.split(';')[0].strip()))
                    if m and m.group(1).islower():
                        forms.setdefault(m.group(1).lower(), inf)
        e = {'ez': english_score(esegs[0]), 'hw': hw, 'marks': marks, 'tags': tags, 'gender': gender, 'plural': plural,
             'en': esegs[0], 'nsub': len(dsegs), 'verb': verb, 'vforms': verbforms}
        for pos, w in enumerate(hw):
            e2 = dict(e, order=len(index[w]))
            index[w].append((pos, e2))
    forms.pop('', None)
    return index, known, forms


def load_nouns():
    """Nouns from Wiktionary: lemma -> gender, plural; and every case form -> lemma."""
    import german_nouns
    path = Path(list(german_nouns.__path__)[0]) / 'nouns.csv'
    nouns, nforms = {}, {}
    with open(path, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            lemma = r['lemma']
            if not lemma or 'Substantiv' not in r['pos'] or 'Gebundenes' in r['pos']:
                continue
            g = r['genus'] or r['genus 1']
            pl = r['nominativ plural'] or r['nominativ plural 1'] or None
            if lemma not in nouns or (not nouns[lemma]['g'] and g in ('m', 'f', 'n')):
                nouns[lemma] = {'g': g if g in ('m', 'f', 'n') else None, 'pl': pl}
            for k, v in r.items():
                if v and k.split(' ')[0] in ('nominativ', 'genitiv', 'dativ', 'akkusativ'):
                    nforms.setdefault(v, lemma)
    return nouns, nforms


def clean_en(s):
    s = re.sub(r'\{[^}]*\}|<[^>]*>|\[[^\]]*\]', '', s)
    s = re.sub(r'\s+', ' ', s).replace(' ,', ',').strip(' ;,')
    return s


def entry_score(pos_in_head, e, want):
    sc = (-1.5 * pos_in_head + min(e['nsub'], 8) * 0.25 - min(e['order'], 6) * 0.4
          + (1 if len(e['hw']) == 1 else 0) + 1.5 * (e['ez'] - 4))
    if e['vforms'] or e['plural']:
        sc += 1  # the main entry of a verb or noun lists its forms
    for t in e['tags']:
        if t in BAD_TAGS:
            sc -= 5
        elif t not in FINE_TAGS:
            sc -= 2
    if want == 'noun':
        sc += 5 if e['gender'] else -6
    elif want == 'verb':
        sc += 5 if e['verb'] else -6
    elif want == 'adj':
        sc += 3 if 'adj' in e['marks'] else (-3 if e['gender'] or e['verb'] else 0)
    elif want == 'adv':
        sc += 3 if 'adv' in e['marks'] else (-3 if e['gender'] or e['verb'] else 0)
    elif want in ('prep', 'conj', 'pron', 'part'):
        sc += -3 if e['gender'] or e['verb'] else 0
    return sc


class Dictionary:
    def __init__(self):
        print('loading dictionaries …')
        self.index, self.known, self.forms = load_ding()
        self.nouns, self.nforms = load_nouns()
        self.known |= {n.lower() for n in self.nforms}
        self.overrides = json.loads((HERE / 'function_words.json').read_text('utf-8'))
        self.cache = {}

    def has(self, w):
        return w in self.index or w in self.nouns

    def candidates(self, lemma, want):
        found = self.index.get(lemma)
        if not found and want != 'noun':
            found = self.index.get(lemma.lower())
        if not found:
            found = self.index.get(lemma[:1].upper() + lemma[1:])
        if not found:
            return []
        return sorted(found, key=lambda pe: -entry_score(pe[0], pe[1], want))

    def lookup(self, lemma, want, surface=''):
        key = (lemma, want, surface if want in ('adj', 'other', 'noun') else '')
        if key not in self.cache:
            self.cache[key] = self._lookup(lemma, want, surface)
        return self.cache[key]

    def override(self, lemma, want):
        ov = self.overrides.get(f'{lemma}|{want}')
        if not ov and want not in ('noun', 'verb', 'name'):
            ov = self.overrides.get(lemma) or self.overrides.get(lemma.lower())
        return ov

    def senses(self, cands):
        out = []
        best = entry_score(*cands[0][:1], cands[0][1], self._want) if cands else 0
        for n, (pos, e) in enumerate(cands[:4]):
            if n and entry_score(pos, e, self._want) < best - 2.5:
                break
            for s in re.sub(r'\{[^}]*\}|<[^>]*>', '', e['en']).split(';'):
                s = clean_en(s)
                if len(s) > 45:
                    continue
                if s and s not in out and len(out) < (3 if n == 0 else 4):
                    out.append(s)
            if len(out) >= 3:
                break
        return out

    def _lookup(self, lemma, want, surface):
        ov = self.override(lemma, want)
        if ov:
            return {'c': want, 'l': lemma} | ov
        if want in ('noun', 'name') and lemma not in self.nouns:
            modern = modernize_parts(lemma, self.known)
            if modern != lemma and modern in self.nouns:   # Schloß -> Schloss
                return dict(self.lookup(modern, 'noun'), l=modern)
        self._want = want
        out = {'l': lemma, 'c': want}
        cands = self.candidates(lemma, want)
        if not cands:   # old spelling: blaß -> blass, Thür -> Tür
            m = modernize(lemma, self.known)
            if m != lemma:
                cands = self.candidates(m, want)
        if not cands and want in ('adj', 'other') and surface:
            # participles used as adjectives: suchend -> suchen, gefaltet -> falten
            low = surface.lower()
            stem = re.sub(r'(e|en|er|es|em)$', '', low) if low not in self.forms else low
            inf = self.forms.get(stem) or (stem[:-1] if stem.endswith('end') and self.has(stem[:-1]) else None)
            if inf and self.candidates(inf, 'verb'):
                v = self.lookup(inf, 'verb')
                return dict(v, c='adj', x=f'von {inf}')
        senses = self.senses(cands) if cands else []
        if senses:
            out['t'] = '; '.join(senses)
        top = cands[0][1] if cands else None
        if want == 'verb' and cands:
            vf = next((e['vforms'] for _, e in cands if e['vforms']), None)
            if vf:
                out['v'] = vf
        if want == 'noun':
            n = self.nouns.get(lemma) or self.nouns.get(modernize(lemma, self.known))
            g = (n or {}).get('g') or (top and top['gender'])
            pl = (n or {}).get('pl') or (top and top['plural'])
            if not senses or not g:
                comp = self.compound(lemma) or self.compound(modernize_parts(lemma, self.known))
                if comp:
                    head_lemma, parts = comp
                    hn = self.nouns.get(head_lemma) or {}
                    g = g or hn.get('g')
                    if not pl and hn.get('pl') and lemma.endswith(head_lemma.lower()):
                        pl = lemma[:-len(head_lemma)] + hn['pl'].lower()
                    if not senses:
                        bits = [self.short(p) for p in parts]
                        if all(bits):
                            out['t'] = ' + '.join(bits)
                            out['x'] = ' + '.join(parts)
            if g:
                out['g'] = g
            if pl and pl not in ('—', '-', lemma):
                out['p'] = pl
        return out

    def short(self, w):
        for want in ('noun', 'verb', 'adj', 'adv'):
            c = self.candidates(w, want)
            if c:
                return re.sub(r'^to ', '', clean_en(c[0][1]['en'].split(';')[0]))
        return ''

    def compound(self, word):
        """Handschuh -> ('Schuh', ['Hand', 'Schuh']): the gender comes from the last part."""
        for i in range(2, len(word) - 2):
            head = word[i:].capitalize()
            if head in self.nouns and len(head) >= 3 and head in self.index:
                first = word[:i]
                for f in (first, first[:-1] if first.endswith(('s', 'n', 'e')) else None, first + 'en'):
                    if not f or len(f) < 2:
                        continue
                    if f.capitalize() in self.nouns and f.capitalize() in self.index:
                        return head, [f.capitalize(), head]
                    if f.lower() in self.index:
                        return head, [f.lower(), head]
        return None

# ---------------------------------------------------------------- words

WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿſ]+")
STTS = {
    'NN': 'noun', 'NNA': 'noun', 'NNI': 'noun', 'NE': 'name', 'ADJ': 'adj', 'ADJA': 'adj', 'ADJD': 'adj',
    'ADV': 'adv', 'PAV': 'adv', 'PROAV': 'adv',
    'APPR': 'prep', 'APPRART': 'prep', 'APPO': 'prep', 'APZR': 'prep', 'ART': 'art',
    'CARD': 'num', 'KON': 'conj', 'KOKOM': 'conj', 'KOUS': 'conj', 'KOUI': 'conj',
    'PPER': 'pron', 'PPOSAT': 'pron', 'PPOSS': 'pron', 'PRF': 'pron', 'PDS': 'pron', 'PDAT': 'pron',
    'PIS': 'pron', 'PIAT': 'pron', 'PIDAT': 'pron', 'PRELS': 'pron', 'PRELAT': 'pron', 'PWS': 'pron',
    'PWAT': 'pron', 'PWAV': 'adv', 'PTKNEG': 'part', 'PTKZU': 'part', 'PTKA': 'part', 'PTKANT': 'part',
    'PTKVZ': 'verb', 'ITJ': 'interj',
}


def word_class(tag):
    if tag.startswith('V'):
        return 'verb'
    return STTS.get(tag.split('(')[0], 'other')


VARIANTS = [('th', 't'), ('Th', 'T'), ('ß', 'ss'), ('ey', 'ei'), ('y', 'i'), ('C', 'K'), ('c', 'k'), ('C', 'Z'), ('c', 'z'),
            ('ieen', 'ien'), ('iren', 'ieren'), ('irt', 'iert'), ('iret', 'ieret')]


def modernize(w, known):
    """Old spellings (thun, Thür, daß, seyn) -> modern ones, if the modern one is a known word."""
    if w.lower() in known or len(w) < 3:
        return w
    tries = [w]
    for a, b in VARIANTS:
        tries += [t.replace(a, b) for t in tries if a in t]
    for t in tries[1:]:
        if t.lower() in known:
            return t
    return w


def modernize_parts(w, known):
    """Nußkern -> Nusskern (old spelling inside compounds)"""
    if re.search(r'[aeiouäöü]ß([^aeiouäöü]|$)', w) and not re.search(r'(au|ei|eu|ie|ä|ö|ü|aa|oo)ß', w):
        return w.replace('ß', 'ss')
    return w.replace('th', 't').replace('Th', 'T')


def tag_paragraph(text, tagger, known, norm_cache):
    toks = [(m.start(), m.group()) for m in re.finditer(r"[A-Za-zÀ-ÖØ-öø-ÿſ]+|[^\sA-Za-zÀ-ÖØ-öø-ÿſ]", text)]
    out = []
    sent = []

    def flush():
        if not sent:
            return
        norm = []
        for _, w in sent:
            if w not in norm_cache:
                norm_cache[w] = modernize(w, known) if WORD.fullmatch(w) else w
            norm.append(norm_cache[w])
        tags = tagger.tag_sent(norm, taglevel=1)
        out.append([(s, w, n, lemma, tag) for (s, w), n, (_, lemma, tag) in zip(sent, norm, tags)])
        sent.clear()

    for s, w in toks:
        sent.append((s, w))
        if w in '.!?;:':
            flush()
    flush()
    return out




def analyse_sentence(sent, dic):
    """-> list of (start, length, lemma, class) for every word, with separable verbs joined."""
    res = []
    verb = None  # position in res of the finite verb of the current clause
    for k, (start, w, norm, lemma, tag) in enumerate(sent):
        if not WORD.fullmatch(w):
            continue
        cls = word_class(tag)
        if not lemma or lemma == '--':
            lemma = norm
        prev = sent[k - 1][1] if k else ''
        first = not any(WORD.fullmatch(x[1]) for x in sent[:k]) or prev in ':»«„“"'
        if w[:1].isupper() and not first and cls not in ('noun', 'name') and w in dic.nforms:
            lemma, cls, tag = dic.nforms[w], 'noun', 'NN'   # "Magd" is a noun, not a form of "mögen"
        if w in ('s', 'S') and prev in "'’":
            lemma, cls = 'es', 'pron'
        elif cls == 'noun' and norm.lower() in dic.overrides and not dic.has(norm):
            lemma, cls = norm.lower(), 'adv'   # "Ja", "Nein" at the start of a sentence
        elif cls == 'noun' and not dic.has(lemma):
            lemma = dic.nforms.get(norm) or dic.nforms.get(norm.capitalize()) or lemma
        elif cls == 'verb' and not tag.startswith('PTKVZ') and not dic.candidates(lemma, 'verb'):
            lemma = dic.forms.get(norm.lower(), lemma)
        if tag.startswith('PTKVZ') and verb is not None:
            vstart, vlen, vlemma, vcls = res[verb]
            joined = lemma.lower() + vlemma
            if dic.candidates(joined, 'verb'):
                res[verb] = (vstart, vlen, joined, 'verb')
                res.append((start, len(w), joined, 'verb'))
                continue
        if tag.startswith('PTKVZ'):
            cls = 'adv'
        if cls == 'adj' and lemma[:1].isupper() and not tag.startswith('NN'):
            lemma = lemma.lower()
        res.append((start, len(w), lemma, cls))
        if re.match(r'^VV\((FIN|IMP)', tag):
            verb = len(res) - 1
    return res

# ---------------------------------------------------------------- main


def build_book(book, dic, tagger, only_split=False):
    chapters = split_book(book)
    total = sum(words(c) for c in chapters)
    print(f'{book["id"]}: {len(chapters)} chapters, {total} words')
    if only_split:
        for c in chapters:
            print(f'    {words(c):6d}  {c["title"]}   | {c["paras"][0][:60]!r}')
        return None

    entries, ids = [], {}
    norm_cache = {}
    freq = Counter()
    surfaces = {}
    bdir = OUT / book['id']
    bdir.mkdir(parents=True, exist_ok=True)
    for old in bdir.glob('ch*.json'):
        old.unlink()
    chapter_info = []
    for n, ch in enumerate(chapters):
        paras = []
        for p in ch['paras']:
            flat = []
            for sent in tag_paragraph(p, tagger, dic.known, norm_cache):
                for start, length, lemma, cls in analyse_sentence(sent, dic):
                    key = (lemma, cls)
                    if key not in ids:
                        ids[key] = len(entries)
                        entries.append(key)
                    freq[key] += 1
                    surfaces.setdefault(key, p[start:start + length])
                    flat += [start, length, ids[key]]
            paras.append([p, flat])
        (bdir / f'ch{n}.json').write_text(json.dumps({'t': ch['title'], 'p': paras}, ensure_ascii=False, separators=(',', ':')), 'utf-8')
        chapter_info.append({'t': ch['title'], 'w': words(ch)})

    out = []
    for lemma, cls in entries:
        want = cls if cls in ('noun', 'verb', 'adj', 'adv') else cls
        if cls == 'name':
            e = {'l': lemma, 'c': 'name'}
            ov = dic.overrides.get(lemma.lower())
            if ov and lemma.lower() != lemma:
                e = {'c': 'pron', 'l': lemma.lower()} | ov
            elif dic.candidates(modernize(lemma, dic.known), 'noun') and modernize(lemma, dic.known) in dic.nouns:
                e = dict(dic.lookup(modernize(lemma, dic.known), 'noun'), c='noun', l=lemma)
            elif dic.candidates(lemma, 'noun') and lemma in dic.nouns:
                e = dict(dic.lookup(lemma, 'noun'), c='noun')
        else:
            e = dic.lookup(lemma, want, surfaces[(lemma, cls)])
        out.append(e)
    (bdir / 'dict.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), 'utf-8')
    missing = [(l, c) for (l, c), e in zip(entries, out) if 't' not in e and c not in ('name', 'num')]
    print(f'    {len(entries)} words in the dictionary, {len(missing)} without translation '
          f'({sum(freq[k] for k in missing) / max(1, sum(freq.values())):.1%} of the text)')
    return {k: book[k] for k in ('id', 'title', 'author', 'level', 'about')} | {'chapters': chapter_info, 'words': total}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    only_split = '--chapters' in sys.argv
    books = [b for b in CONFIG['books'] if not args or b['id'] in args]
    dic = tagger = None
    if not only_split:
        from HanTa import HanoverTagger as ht
        dic = Dictionary()
        tagger = ht.HanoverTagger('morphmodel_ger.pgz')
    index_file = OUT / 'index.json'
    index = {b['id']: b for b in json.loads(index_file.read_text('utf-8'))} if index_file.exists() else {}
    for book in books:
        info = build_book(book, dic, tagger, only_split)
        if info:
            index[book['id']] = info
    if not only_split:
        order = [b['id'] for b in CONFIG['books']]
        OUT.mkdir(parents=True, exist_ok=True)
        index_file.write_text(json.dumps([index[i] for i in order if i in index], ensure_ascii=False, indent=1), 'utf-8')
        print('written to', OUT.relative_to(ROOT))


if __name__ == '__main__':
    main()
