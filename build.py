"""
Builds the website.

    py build.py

Reads everything in src/ (texts, photo lists, design, scripts) and writes the
finished site into docs/, which is what GitHub Pages publishes.

  src/content/site.json       site name, address, home-page photos, menu and button texts (EN + DE)
  src/content/galleries.json  gallery covers, descriptions and filters
  src/content/journeys.json   journeys (countries / regions): name, cover, coordinates, intro
  src/content/photos.json     every photo: file, journey, coordinates, tags, title and caption
  src/content/stories.json    the travel stories (EN + DE), with their photos
  src/pages/*.html            longer page texts (about, terms, privacy)
  src/assets/                 style.css, site.js, favicon.svg
  src/budget/                 the budget app (copied to docs/budget/ unchanged)
  src/lesen/                  the German reader app (copied to docs/lesen/ unchanged)
  docs/images/<folder>/       the photos themselves (the only copy)

Do not edit the .html files inside docs/ by hand: the next build replaces them.
"""
import datetime
import hashlib
import html
import json
import math
import random
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / 'src'
DOCS = ROOT / 'docs'
IMAGES = DOCS / 'images'
LANGS = ['en', 'de']
GALLERIES = ['wildlife', 'landscapes', 'culture']
ABOUT_PHOTO = 'landscapes/adelboden-2.jpg'  # replace with a portrait when there is one
JOURNEY_MIN_PHOTOS = 3                      # a journey appears once it has this many photos
HOME_COORDS = '46.95°N · 7.45°E'            # Bern


def load(name):
    return json.loads((SRC / 'content' / name).read_text('utf-8'))


site = load('site.json')
galleries = load('galleries.json')
photos = load('photos.json')
stories = load('stories.json')
journeys = {k: v for k, v in load('journeys.json').items() if not k.startswith('_')}
T = site['text']
YEAR = datetime.date.today().year
problems = []

# Every photo once, with its folder: used by journeys and the home page
ALL = [dict(p, gallery=g, rel=f'{g}/{p["file"]}') for g in GALLERIES for p in photos[g]]
BY_REL = {p['rel']: p for p in ALL}


def journey_photos(j):
    return [p for p in ALL if p.get('journey') == j]


def journey_stories(j):
    return [s for s in stories if s.get('journey') == j]


VISIBLE_JOURNEYS = [j for j in journeys if len(journey_photos(j)) >= JOURNEY_MIN_PHOTOS]


def esc(value):
    return html.escape(value or '', quote=True)


# ---------------------------------------------------------------- image sizes
def _exif_orientation(tiff):
    try:
        e = '<' if tiff[:2] == b'II' else '>'
        ifd = struct.unpack(e + 'I', tiff[4:8])[0]
        for k in range(struct.unpack(e + 'H', tiff[ifd:ifd + 2])[0]):
            at = ifd + 2 + k * 12
            if struct.unpack(e + 'H', tiff[at:at + 2])[0] == 0x0112:
                return struct.unpack(e + 'H', tiff[at + 8:at + 10])[0]
    except struct.error:
        pass
    return 1


_sizes = {}


def image_size(rel):
    """Width and height of a JPEG (turned upright), so the page can reserve its space."""
    if rel in _sizes:
        return _sizes[rel]
    data = (IMAGES / rel).read_bytes()
    i, orientation, size = 2, 1, None
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01, 0xFF) or 0xD0 <= marker <= 0xD7:
            i += 1 if marker == 0xFF else 2
            continue
        length = struct.unpack('>H', data[i + 2:i + 4])[0]
        segment = data[i + 4:i + 2 + length]
        if marker == 0xE1 and segment[:6] == b'Exif\0\0':
            orientation = _exif_orientation(segment[6:])
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack('>HH', segment[1:5])
            size = (w, h)
            break
        if marker == 0xDA:
            break
        i += 2 + length
    if size is None:
        size = (1600, 1067)
        problems.append(f'could not read the size of images/{rel}')
    if orientation in (5, 6, 7, 8):
        size = (size[1], size[0])
    _sizes[rel] = size
    return size


def img(root, rel, alt, cls='fade', eager=False, extra=''):
    w, h = image_size(rel)
    loading = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img class="{cls}" src="{root}images/{esc(rel)}" width="{w}" height="{h}" '
            f'alt="{esc(alt)}" {loading} decoding="async"{extra}>')


# ---------------------------------------------------------------- contour lines
def topo_svg(seed, w=480, h=320, step=6, levels=18):
    """A topographic map of an imaginary terrain, the same every time for the same seed.
    Used where a story has no photo yet, and as a quiet texture."""
    rnd = random.Random(seed)
    hills = [(rnd.uniform(-0.2, 1.2) * w, rnd.uniform(-0.2, 1.2) * h,
              rnd.uniform(55, 180), rnd.uniform(-1, 1.4)) for _ in range(8)]
    tilt = (rnd.uniform(-0.3, 0.3), rnd.uniform(-0.3, 0.3))

    def height(x, y):
        v = tilt[0] * x / w + tilt[1] * y / h
        for cx, cy, r, a in hills:
            v += a * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * r * r))
        return v

    nx, ny = w // step + 1, h // step + 1
    grid = [[height(i * step, j * step) for i in range(nx)] for j in range(ny)]
    lo, hi = min(map(min, grid)), max(map(max, grid))

    def lines_at(level):
        """Marching squares: the pieces of line where the terrain crosses this height."""
        segs = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a, b, c, d = grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]
                case = (a > level) * 8 + (b > level) * 4 + (c > level) * 2 + (d > level)
                if case in (0, 15):
                    continue
                x, y = i * step, j * step
                t = lambda p, q: (level - p) / (q - p)
                top = lambda: (x + step * t(a, b), y)
                right = lambda: (x + step, y + step * t(b, c))
                bottom = lambda: (x + step * t(d, c), y + step)
                left = lambda: (x, y + step * t(a, d))
                pairs = {1: [(left, bottom)], 2: [(bottom, right)], 3: [(left, right)], 4: [(top, right)],
                         5: [(left, top), (bottom, right)], 6: [(top, bottom)], 7: [(left, top)],
                         8: [(left, top)], 9: [(top, bottom)], 10: [(top, right), (left, bottom)],
                         11: [(top, right)], 12: [(left, right)], 13: [(bottom, right)], 14: [(left, bottom)]}
                segs += [(p(), q()) for p, q in pairs[case]]
        # Join the small pieces into long lines
        key = lambda p: (round(p[0], 3), round(p[1], 3))
        ends = {}
        for n, (p, q) in enumerate(segs):
            ends.setdefault(key(p), []).append(n)
            ends.setdefault(key(q), []).append(n)
        used, lines = [False] * len(segs), []
        for n in range(len(segs)):
            if used[n]:
                continue
            used[n] = True
            line = list(segs[n])
            for forward in (True, False):
                while True:
                    end = line[-1] if forward else line[0]
                    m = next((m for m in ends[key(end)] if not used[m]), None)
                    if m is None:
                        break
                    used[m] = True
                    p, q = segs[m]
                    other = q if key(p) == key(end) else p
                    line.append(other) if forward else line.insert(0, other)
            lines.append(line)
        return lines

    def path(line):
        """A smooth curve through the points."""
        f = lambda p: f'{p[0]:.1f} {p[1]:.1f}'
        if len(line) < 3:
            return f'M{f(line[0])}L{f(line[-1])}'
        out = [f'M{f(line[0])}']
        for p, q in zip(line[1:-1], line[2:]):
            out.append(f'Q{f(p)} {f(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2))}')
        out.append(f'L{f(line[-1])}')
        return ''.join(out)

    paths = []
    for k in range(1, levels + 1):
        d = ''.join(path(l) for l in lines_at(lo + (hi - lo) * k / (levels + 1)) if len(l) > 3)
        if d:  # every fifth line is stronger, as on a real map
            strong = k % 5 == 0
            paths.append(f'<path d="{d}" stroke-width="{1.1 if strong else 0.6}" opacity="{0.55 if strong else 0.3}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid slice">'
            f'<defs><radialGradient id="g" cx="30%" cy="25%" r="90%"><stop offset="0" stop-color="#161411"/>'
            f'<stop offset="1" stop-color="#050505"/></radialGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<g fill="none" stroke="#c19a6b" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke">'
            f'{"".join(paths)}</g></svg>')


_topos = set()


def topo_img(root, name, cls='topo'):
    """An <img> of the contour map for this name (the file is drawn once per build)."""
    if name not in _topos:
        target = DOCS / 'assets' / 'topo' / f'{name}.svg'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(topo_svg(name), 'utf-8')
        _topos.add(name)
    return f'<img class="{cls}" src="{root}assets/topo/{name}.svg" alt="" aria-hidden="true">'


# ---------------------------------------------------------------- addresses
def path_of(key, lang):
    """Address of a page relative to the site root, e.g. 'de/wildlife/'."""
    prefix = '' if lang == 'en' else 'de/'
    if key == 'home':
        return prefix
    if key.startswith('story:'):
        return f'{prefix}stories/{key[6:]}/'
    if key.startswith('journey:'):
        return f'{prefix}journeys/{key[8:]}/'
    return f'{prefix}{key}/'


def href(root, key, lang):
    return (root + path_of(key, lang)) or './'


def depth_of(key, lang):
    return path_of(key, lang).count('/')


def fingerprint(name):
    return hashlib.md5((SRC / 'assets' / name).read_bytes()).hexdigest()[:8]


ASSET_V = {n: fingerprint(n) for n in ('style.css', 'site.js')}


def count_label(lang, n, one, many):
    return f'{n} {T[lang][one] if n == 1 else T[lang][many]}'


# ---------------------------------------------------------------- layout
def csp():
    """The list of places the browser may load things from. Anything else, such as a script
    someone managed to sneak in, is refused by the visitor's browser."""
    form = '/'.join(site['form_endpoint'].split('/')[:3])  # the form service, once there is one
    return '; '.join([
        "default-src 'none'", "script-src 'self'", "img-src 'self' data:",
        "style-src 'self' https://fonts.googleapis.com", 'font-src https://fonts.gstatic.com',
        f"connect-src 'self' {form}".strip(), f"form-action 'self' {form}".strip(), "base-uri 'none'"])


def layout(lang, key, title, description, body, root=None, share_image=None, body_class=''):
    t = T[lang]
    if root is None:
        root = '../' * depth_of(key, lang)
    canonical = site['url'] + path_of(key, lang)
    share = site['url'] + 'images/' + (share_image or site['share_image'])
    full_title = title if key == 'home' else f'{title} · {site["name"]}'
    section = key.split(':')[0]
    section = {'story': 'stories', 'journey': 'journeys'}.get(section, section)

    def nav_link(k, label, cls=''):
        current = ' aria-current="page"' if k == section else ''
        cls_attr = f' class="{cls}"' if cls else ''
        return f'<a href="{href(root, k, lang)}"{cls_attr}{current}>{esc(label)}</a>'

    lang_links = []
    for code in LANGS:
        current = ' aria-current="true"' if code == lang else ''
        lang_links.append(f'<a href="{href(root, key, code)}" hreflang="{code}" lang="{code}"'
                          f' title="{T[code]["lang_name"]}"{current}>{code.upper()}</a>')

    sections = ['journeys', 'wildlife', 'landscapes', 'culture', 'stories', 'about', 'contact']
    main_nav = '\n'.join(nav_link(k, t[k]) for k in sections)
    menu = '\n'.join([nav_link('home', t['home'], 'gap'),
                      *(nav_link(k, t[k], 'gap' if k == 'stories' else '') for k in sections)])
    ig = f'https://www.instagram.com/{site["instagram"]}/'

    return f'''<!DOCTYPE html>
<html lang="{lang}" class="no-js">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp()}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{canonical}">
<link rel="alternate" hreflang="en" href="{site['url'] + path_of(key, 'en')}">
<link rel="alternate" hreflang="de" href="{site['url'] + path_of(key, 'de')}">
<link rel="alternate" hreflang="x-default" href="{site['url'] + path_of(key, 'en')}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(site['name'])}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{share}">
<meta property="og:locale" content="{'en_US' if lang == 'en' else 'de_CH'}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,300;0,400;0,600;1,300;1,400&family=Lora:ital,wght@0,400;0,500;1,400&display=swap">
<link rel="stylesheet" href="{root}assets/style.css?v={ASSET_V['style.css']}">
<script src="{root}assets/site.js?v={ASSET_V['site.js']}" defer></script>
</head>
<body class="{body_class}">
<a class="skip" href="#main">{esc(t['skip'])}</a>

<header class="site-header">
  <div class="header-inner">
    <a class="brand" href="{href(root, 'home', lang)}">
      <span class="brand-name">{esc(site['name'])}</span>
      <span class="brand-tag">{esc(t['tagline'])}</span>
    </a>
    <div class="header-controls">
      <nav class="main-nav" aria-label="{esc(t['menu'])}">
{main_nav}
      </nav>
      <nav class="lang" aria-label="Language">{lang_links[0]}<span aria-hidden="true">|</span>{lang_links[1]}</nav>
      <button class="menu-btn" type="button" aria-expanded="false" aria-controls="menu">{esc(t['menu'])}</button>
    </div>
  </div>
</header>

<div class="menu" id="menu" aria-hidden="true">
  <button class="menu-close" type="button" aria-label="{esc(t['close'])}">&times;</button>
  <nav aria-label="{esc(t['menu'])}">
{menu}
  </nav>
</div>

<div class="edge" aria-hidden="true">{esc(site['name'])} — {esc(t['home_base'])} · {HOME_COORDS}</div>

<main id="main">
{body}
</main>

<footer class="site-footer">
  <p class="quote">“{esc(t['quote'])}”</p>
  <nav aria-label="Footer">
{main_nav}
  </nav>
  <p class="small">
    <a href="{href(root, 'terms', lang)}">{esc(t['terms'])}</a> ·
    <a href="{href(root, 'privacy', lang)}">{esc(t['privacy'])}</a> ·
    <a href="{ig}" target="_blank" rel="noopener">Instagram</a>
  </p>
  <p class="coords">{esc(t['home_base'])} · {HOME_COORDS}</p>
  <p class="copy">© {YEAR} {esc(site['name'])}. {esc(t['rights'])}</p>
</footer>

<button class="to-top" type="button" aria-label="{esc(t['back_to_top'])}">
  <svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
</button>
</body>
</html>
'''


def write(key, lang, content):
    target = DOCS / path_of(key, lang) / 'index.html'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, 'utf-8')


def fragment(name, lang, root):
    return (SRC / 'pages' / f'{name}.{lang}.html').read_text('utf-8').replace('{root}', root)


# ---------------------------------------------------------------- shared pieces
def page_head(title, intro=''):
    intro_html = f'\n<p class="page-intro">{esc(intro)}</p>' if intro else ''
    return f'<h1 class="page-title">{esc(title)}</h1>{intro_html}'


def cover(root, title, rel=None, eyebrow='', sub='', short=False, topo=None):
    """The opening of every page: a full-width photo (or a contour map when there is no photo yet),
    with a small gold line, the title, and an optional line under it, all in one style."""
    picture = img(root, rel, title, 'fade', eager=True) if rel else topo_img(root, topo or 'cover')
    cls = 'cover bleed' + (' short' if short else '') + ('' if rel else ' is-topo')
    top = f'\n    <p class="coords">{esc(eyebrow)}</p>' if eyebrow else ''
    under = f'\n    <p class="cover-sub">{esc(sub)}</p>' if sub else ''
    return f'''<header class="{cls}">
  {picture}
  <div class="cover-text">{top}
    <h1>{esc(title)}</h1>{under}
  </div>
</header>'''


# The order of the "next chapter" bands. About and Contact end the visit, so they have none.
CHAPTERS = ['journeys', *GALLERIES, 'stories', 'about']


def chapter_picture(key):
    if key in GALLERIES:
        return f'{key}/{galleries[key]["cover"]}'
    return ABOUT_PHOTO if key == 'about' else site['page_covers'][key]


def next_band(root, lang, link_key, title, rel=None, topo=None, label=None):
    """The end of a page: a wide band with the next chapter's photo, like turning a page."""
    t = T[lang]
    picture = img(root, rel, title) if rel else topo_img(root, topo or 'next')
    return f'''<a class="next-chapter bleed" href="{href(root, link_key, lang)}">
  {picture}
  <span class="next-text">
    <span class="coords">{esc(label or t['next_label'])}</span>
    <span class="next-title">{esc(title)}&nbsp;<span aria-hidden="true">→</span></span>
  </span>
</a>'''


def next_chapter(root, lang, key):
    nxt = CHAPTERS[(CHAPTERS.index(key) + 1) % len(CHAPTERS)]
    if nxt == 'journeys' and not VISIBLE_JOURNEYS:
        nxt = CHAPTERS[1]
    return next_band(root, lang, nxt, T[lang][nxt], chapter_picture(nxt))


def gallery_card(root, lang, g):
    t = T[lang]
    return f'''<a class="card" href="{href(root, g, lang)}">
  <div class="card-img">{img(root, f"{g}/{galleries[g]['cover']}", t[g])}</div>
  <h3 class="card-title">{esc(t[g])}</h3>
  <p class="card-meta">{len(photos[g])} {esc(t['photos'])}</p>
</a>'''


def journey_card(root, lang, j):
    t, info = T[lang], journeys[j]
    n_photos, n_stories = len(journey_photos(j)), len(journey_stories(j))
    meta = f'{n_photos} {t["photos"]}'
    if n_stories:
        meta += ' · ' + count_label(lang, n_stories, 'story_one', 'story_many')
    rel = info.get('cover') or journey_photos(j)[0]['rel']
    return f'''<a class="journey" href="{href(root, 'journey:' + j, lang)}">
  {img(root, rel, info['name'][lang])}
  <div class="journey-text">
    <p class="coords">{esc(info.get('coords'))}</p>
    <h3>{esc(info['name'][lang])}</h3>
    <p class="journey-meta">{esc(info['region'][lang])} · {esc(meta)}</p>
  </div>
</a>'''


# Two story cards side by side, or three when the stories fill whole rows of three
STORY_CARDS = 'cards' if len(stories) % 3 == 0 else 'cards two'


def story_card(root, lang, s):
    t = T[lang]
    if s.get('cover'):
        picture = f'<div class="card-img">{img(root, s["cover"], s["title"][lang])}</div>'
    else:  # no photo yet: a contour map of the place, with its coordinates
        coords = journeys.get(s.get('journey'), {}).get('coords', '')
        picture = (f'<div class="card-img empty">{topo_img(root, s["slug"])}'
                   f'<span class="coords">{esc(coords)}</span></div>')
    teaser = s['text'][lang][0].split('. ')[0] + '…'
    return f'''<a class="card" href="{href(root, 'story:' + s['slug'], lang)}">
  {picture}
  <h3 class="card-title">{esc(s['title'][lang])}</h3>
  <p class="card-meta">{esc(s['place'][lang])}</p>
  <p class="card-text">{esc(teaser)}</p>
  <span class="more">{esc(t['read_story'])} →</span>
</a>'''


def slideshow(root, cls, rels, lang, extra=''):
    """Two stacked images that cross-fade through a list of photos (site.js does the fading)."""
    items = [BY_REL[r] for r in rels]
    data = [{'src': f'{root}images/{p["rel"]}', 'alt': p['title'][lang],
             'place': p['title'][lang], 'coords': p.get('coords', '')} for p in items]
    first, second = items[0], items[1 % len(items)]
    eager = 'hero' in cls
    return (f'<div class="{cls}" data-slideshow="{esc(json.dumps(data, ensure_ascii=False))}">\n'
            f'  {img(root, first["rel"], first["title"][lang], "fade is-active", eager=eager)}\n'
            f'  {img(root, second["rel"], second["title"][lang], "fade")}\n'
            f'{extra}</div>')


def photo_grid(root, lang, items, tag_of, eager_count=3):
    """Masonry of photos that open in the lightbox."""
    figures = []
    for n, p in enumerate(items):
        title, caption = p['title'][lang], p['caption'][lang]
        figures.append(
            f'<figure data-tags="{" ".join(tag_of(p))}"><button type="button" '
            f'data-title="{esc(title)}" data-caption="{esc(caption)}" data-coords="{esc(p.get("coords"))}">'
            f'{img(root, p["rel"], title, eager=n < eager_count)}'
            f'<span class="hover-title">{esc(title)}</span></button></figure>')
    return f'<div class="grid">\n{chr(10).join(figures)}\n</div>'


def filter_bar(lang, options):
    t = T[lang]
    if len(options) < 2:
        return ''
    buttons = [f'<button type="button" data-filter="all" aria-pressed="true">{esc(t["all"])}</button>']
    buttons += [f'<button type="button" data-filter="{fid}" aria-pressed="false">{esc(label)}</button>'
                for fid, label in options]
    return f'<nav class="filters" aria-label="{esc(t["filter_label"])}">\n  {"".join(buttons)}\n</nav>'


def lightbox(t):
    icon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{}"/></svg>'
    return f'''<div class="lightbox" id="lightbox" role="dialog" aria-modal="true" aria-hidden="true">
  <button class="lb-btn lb-close" type="button" aria-label="{esc(t['close'])}">{icon.format('M6 6l12 12M18 6L6 18')}</button>
  <button class="lb-btn lb-full" type="button" aria-label="{esc(t['fullscreen'])}">{icon.format('M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3')}</button>
  <button class="lb-btn lb-prev" type="button" aria-label="{esc(t['prev'])}">{icon.format('M15 18l-6-6 6-6')}</button>
  <button class="lb-btn lb-next" type="button" aria-label="{esc(t['next'])}">{icon.format('M9 18l6-6-6-6')}</button>
  <figure>
    <img src="data:," alt="">
    <figcaption><div class="lb-title"></div><div class="lb-caption"></div><div class="lb-coords coords"></div><div class="lb-count"></div></figcaption>
  </figure>
</div>'''


# ---------------------------------------------------------------- pages
def build_home(lang):
    t, root = T[lang], '../' * depth_of('home', lang)
    hero_text = f'''  <div class="hero-text">
    <h1>{esc(site['name'])}</h1>
    <p>{esc(t['hero_tagline'])}</p>
  </div>
  <div class="hero-place"><span class="hero-place-name"></span><span class="coords hero-place-coords"></span></div>
  <a class="hero-scroll" href="#intro" aria-label="{esc(t['scroll'])}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></a>
'''
    journeys_section = ''
    if VISIBLE_JOURNEYS:
        journeys_section = f'''<section class="reveal" aria-labelledby="j-title">
  <h2 class="section-title" id="j-title">{esc(t['journeys'])}</h2>
  <div class="journeys">
{''.join(journey_card(root, lang, j) for j in VISIBLE_JOURNEYS)}
  </div>
</section>
'''
    body = f'''{slideshow(root, 'hero bleed', site['home_hero'], lang, hero_text)}
<p class="bio reveal" id="intro">{esc(t['home_bio'])}</p>

{journeys_section}
<section class="reveal" aria-labelledby="g-title">
  <h2 class="section-title" id="g-title">{esc(t['galleries'])}</h2>
  <div class="cards">
{''.join(gallery_card(root, lang, g) for g in GALLERIES)}
  </div>
</section>

<section class="reveal" aria-labelledby="s-title">
  <h2 class="section-title" id="s-title">{esc(t['stories'])}</h2>
  <div class="{STORY_CARDS}">
{''.join(story_card(root, lang, s) for s in stories)}
  </div>
</section>

{slideshow(root, 'tall reveal', site['home_tall'], lang)}'''
    write('home', lang, layout(lang, 'home', t['home_title'], t['home_description'], body, body_class='home'))


def build_gallery(lang, g):
    t, root = T[lang], '../' * depth_of(g, lang)
    known = {f['id'] for f in galleries[g]['filters']}
    for p in photos[g]:
        for tag in p['tags']:
            if tag not in known:
                problems.append(f'{g}/{p["file"]}: tag "{tag}" has no filter in galleries.json')
    used = {tag for p in photos[g] for tag in p['tags']}
    options = [(f['id'], f[lang]) for f in galleries[g]['filters'] if f['id'] in used]
    items = [p for p in ALL if p['gallery'] == g]
    rel = chapter_picture(g)
    body = f'''{cover(root, t[g], rel, eyebrow=f"{len(items)} {t['photos']}", short=True)}
{filter_bar(lang, options)}
{photo_grid(root, lang, items, lambda p: p['tags'], eager_count=0)}
{lightbox(t)}
{next_chapter(root, lang, g)}'''
    write(g, lang, layout(lang, g, t[g], galleries[g]['description'][lang], body, share_image=rel,
                          body_class='has-cover'))


def build_journeys(lang):
    t, root = T[lang], '../' * depth_of('journeys', lang)
    rel = chapter_picture('journeys')
    eyebrow = count_label(lang, len(VISIBLE_JOURNEYS), 'journey_one', 'journey_many')
    body = f'''{cover(root, t['journeys'], rel, eyebrow=eyebrow, sub=t['journeys_intro'], short=True)}
<div class="journeys">
{''.join(journey_card(root, lang, j) for j in VISIBLE_JOURNEYS)}
</div>
{next_chapter(root, lang, 'journeys')}'''
    write('journeys', lang, layout(lang, 'journeys', t['journeys'], t['journeys_description'], body,
                                   share_image=rel, body_class='has-cover'))

    for n, j in enumerate(VISIBLE_JOURNEYS):
        info, key = journeys[j], 'journey:' + j
        root = '../' * depth_of(key, lang)
        items = journey_photos(j)
        rel = info.get('cover') or items[0]['rel']
        intro = info['intro'][lang]
        story_list = journey_stories(j)
        stories_html = ''
        if story_list:
            stories_html = f'''<section class="journey-stories">
  <h2 class="section-title">{esc(t['stories'])}</h2>
  <div class="cards two">{''.join(story_card(root, lang, s) for s in story_list)}</div>
</section>'''
        galleries_here = [g for g in GALLERIES if any(p['gallery'] == g for p in items)]
        if len(VISIBLE_JOURNEYS) > 1:  # the next journey, round and round
            nj = VISIBLE_JOURNEYS[(n + 1) % len(VISIBLE_JOURNEYS)]
            ninfo = journeys[nj]
            ending = next_band(root, lang, 'journey:' + nj, ninfo['name'][lang],
                               ninfo.get('cover') or journey_photos(nj)[0]['rel'])
        else:
            ending = next_chapter(root, lang, 'journeys')
        body = f'''{cover(root, info['name'][lang], rel, eyebrow=info.get('coords'), sub=info['region'][lang])}
{f'<p class="lead">{esc(intro)}</p>' if intro else ''}
{stories_html}
{filter_bar(lang, [(g, t[g]) for g in galleries_here])}
{photo_grid(root, lang, items, lambda p: [p['gallery']], eager_count=0)}
{lightbox(t)}
{ending}'''
        description = intro or f'{info["name"][lang]} · {info["region"][lang]}'
        write(key, lang, layout(lang, key, info['name'][lang], description, body, share_image=rel,
                                body_class='has-cover'))


def build_stories(lang):
    t, root = T[lang], '../' * depth_of('stories', lang)
    rel = chapter_picture('stories')
    eyebrow = count_label(lang, len(stories), 'story_one', 'story_many')
    body = f'''{cover(root, t['stories'], rel, eyebrow=eyebrow, sub=t['stories_intro'], short=True)}
<div class="{STORY_CARDS}">
{''.join(story_card(root, lang, s) for s in stories)}
</div>
{next_chapter(root, lang, 'stories')}'''
    write('stories', lang, layout(lang, 'stories', t['stories'], t['stories_description'], body,
                                  share_image=rel, body_class='has-cover'))

    for n, s in enumerate(stories):
        key = 'story:' + s['slug']
        root = '../' * depth_of(key, lang)
        info = journeys.get(s.get('journey'), {})
        # Opening: the story's photo, or until there is one, a contour map of the place
        head = cover(root, s['title'][lang], s.get('cover'), eyebrow=info.get('coords', ''),
                     sub=s['place'][lang], topo=s['slug'])
        back = f'<a class="story-back" href="{href(root, "stories", lang)}">← {esc(t["all_stories"])}</a>'
        # Paragraphs, with photos placed after the paragraph they name, and the quote after the second
        inserts = {}
        for ph in s.get('photos', []):
            caption = ph.get('caption', {}).get(lang, '')
            cap = f'<figcaption>{esc(caption)}</figcaption>' if caption else ''
            inserts.setdefault(ph.get('after', 1), []).append(
                f'<figure class="story-photo">{img(root, ph["file"], caption or s["title"][lang])}{cap}</figure>')
        quote = s.get('quote', {}).get(lang)
        if quote:
            inserts.setdefault(2, []).insert(0, f'<blockquote class="pull">{esc(quote)}</blockquote>')
        parts = []
        for i, p in enumerate(s['text'][lang], start=1):
            first = ' class="first"' if i == 1 else ''
            parts.append(f'<p{first}>{esc(p)}</p>')
            parts.extend(inserts.get(i, []))
        journey_link = ''
        if s.get('journey') in VISIBLE_JOURNEYS:
            journey_link = (f'<p class="story-journey"><a class="more" href="{href(root, "journey:" + s["journey"], lang)}">'
                            f'{esc(t["view_journey"])}: {esc(info["name"][lang])} →</a></p>')
        nxt = stories[(n + 1) % len(stories)]
        if nxt is s:
            ending = next_chapter(root, lang, 'stories')
        else:
            ending = next_band(root, lang, 'story:' + nxt['slug'], nxt['title'][lang], nxt.get('cover'),
                               topo=nxt['slug'], label=t['next_story'])
        body = f'''<article>
{head}
<div class="story story-body">
{back}
{chr(10).join(parts)}
{journey_link}
</div>
</article>
{ending}'''
        description = s['text'][lang][0].split('. ')[0] + '.'
        write(key, lang, layout(lang, key, s['title'][lang], description, body, share_image=s.get('cover'),
                                body_class='has-cover'))


def build_about(lang):
    t, root = T[lang], '../' * depth_of('about', lang)
    ig = site['instagram']
    body = f'''<div class="about">
  <div class="about-photo">{img(root, ABOUT_PHOTO, site['name'], eager=True)}</div>
  <div class="about-text">
    <p class="coords">{esc(t['home_base'])} · {HOME_COORDS}</p>
    <h1>{esc(t['about_title'])}</h1>
{fragment('about', lang, root)}
    <p class="about-cta">{esc(t['about_cta'])} <a class="more" href="{href(root, 'contact', lang)}">{esc(t['contact_title'])} →</a></p>
    <p class="social">{esc(t['follow'])} <a href="https://www.instagram.com/{ig}/" target="_blank" rel="noopener">@{ig}</a></p>
  </div>
</div>'''
    write('about', lang, layout(lang, 'about', t['about'], t['about_description'], body, share_image=ABOUT_PHOTO))


def build_contact(lang):
    t, root = T[lang], '../' * depth_of('contact', lang)
    ig = site['instagram']
    if site['form_endpoint']:
        def field(name, label, kind='input', typ='text', auto=''):
            auto_attr = f' autocomplete="{auto}"' if auto else ''
            control = (f'<textarea id="f-{name}" name="{name}" rows="5" required></textarea>' if kind == 'textarea'
                       else f'<input id="f-{name}" name="{name}" type="{typ}" required{auto_attr}>')
            return f'<div class="field"><label class="label" for="f-{name}">{esc(label)}</label>{control}</div>'
        form = f'''<form action="{esc(site['form_endpoint'])}" method="POST" data-endpoint="{esc(site['form_endpoint'])}"
      data-sending="{esc(t['form_sending'])}" data-sent="{esc(t['form_sent'])}" data-error="{esc(t['form_error'])}">
  {field('name', t['form_name'], auto='name')}
  {field('email', t['form_email'], typ='email', auto='email')}
  {field('subject', t['form_subject'])}
  {field('message', t['form_message'], 'textarea')}
  <input class="hp" type="text" name="_gotcha" tabindex="-1" autocomplete="off" aria-hidden="true">
  <button class="send" type="submit">{esc(t['form_send'])}</button>
  <p class="form-status" role="status" aria-live="polite"></p>
</form>'''
    else:
        form = '' if site.get('email') else f'<p class="notice">{esc(t["form_soon"])}</p>'
    if site.get('email'):
        form = f'<p class="contact-email"><a href="mailto:{esc(site["email"])}">{esc(site["email"])}</a></p>\n  {form}'
    rel = chapter_picture('contact')
    body = f'''{cover(root, t['contact_title'], rel, eyebrow=f"{t['home_base']} · {HOME_COORDS}", short=True)}
<div class="contact">
  <p class="lead">{esc(t['contact_intro'])}</p>
  {form}
  <p class="social">{esc(t['follow'])} <a href="https://www.instagram.com/{ig}/" target="_blank" rel="noopener">@{ig}</a></p>
</div>'''
    write('contact', lang, layout(lang, 'contact', t['contact'], t['contact_description'], body,
                                  share_image=rel, body_class='has-cover'))


def build_text_page(lang, key):
    t, root = T[lang], '../' * depth_of(key, lang)
    body = f'''<div class="text-page">
  {page_head(t[key])}
{fragment(key, lang, root)}
</div>'''
    write(key, lang, layout(lang, key, t[key], t[key + '_description'], body))


def build_404():
    t, base = T['en'], site['base_path']
    body = f'''<div class="text-page centered">
  {page_head(t['notfound_title'])}
  <p>{esc(t['notfound_text'])}</p>
  <p lang="de">{esc(T['de']['notfound_text'])}</p>
  <p class="back-links"><a href="{base}">{esc(t['back_home'])}</a> · <a href="{base}de/" lang="de">{esc(T['de']['back_home'])}</a></p>
</div>'''
    page = layout('en', '404', t['notfound_title'], t['notfound_text'], body, root=base)
    (DOCS / '404.html').write_text(page.replace('<head>', '<head>\n<meta name="robots" content="noindex">', 1), 'utf-8')


OLD_ADDRESSES = {  # the old site's pages, so old links and Google results keep working
    'index-de.html': 'de/', 'shipping.html': 'contact/', 'shipping-de.html': 'de/contact/',
    **{f'{k}.html': f'{k}/' for k in ['wildlife', 'landscapes', 'culture', 'stories', 'about', 'contact', 'terms', 'privacy']},
    **{f'{k}-de.html': f'de/{k}/' for k in ['wildlife', 'landscapes', 'culture', 'stories', 'about', 'contact', 'terms', 'privacy']},
}


def build_redirects():
    for old, new in OLD_ADDRESSES.items():
        (DOCS / old).write_text(
            f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{esc(site["name"])}</title>'
            f'<meta name="robots" content="noindex"><link rel="canonical" href="{site["url"]}{new}">'
            f'<meta http-equiv="refresh" content="0; url={new}"></head>'
            f'<body><a href="{new}">{site["url"]}{new}</a></body></html>\n', 'utf-8')


def build_sitemap():
    keys = ['home', 'journeys', *('journey:' + j for j in VISIBLE_JOURNEYS), *GALLERIES,
            'stories', *('story:' + s['slug'] for s in stories), 'about', 'contact', 'terms', 'privacy']
    urls = '\n'.join(f'  <url><loc>{site["url"]}{path_of(k, lang)}</loc></url>' for k in keys for lang in LANGS)
    (DOCS / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n', 'utf-8')


# ---------------------------------------------------------------- checks
def check_content():
    listed = {p['rel'] for p in ALL}
    for p in ALL:
        if not (IMAGES / p['rel']).exists():
            problems.append(f'photos.json lists images/{p["rel"]}, but the file is missing')
        if p.get('journey') and p['journey'] not in journeys:
            problems.append(f'images/{p["rel"]}: journey "{p["journey"]}" is not in journeys.json')
        for lang in LANGS:
            if not p['title'].get(lang):
                problems.append(f'images/{p["rel"]}: no {lang.upper()} title')
    used_elsewhere = {ABOUT_PHOTO}
    for s in stories:
        for rel in [s.get('cover')] + [ph['file'] for ph in s.get('photos', [])]:
            if rel:
                used_elsewhere.add(rel)
                if not (IMAGES / rel).exists():
                    problems.append(f'story "{s["slug"]}" uses images/{rel}, but the file is missing')
    for j, info in journeys.items():
        if info.get('cover'):
            used_elsewhere.add(info['cover'])
            if not (IMAGES / info['cover']).exists():
                problems.append(f'journey "{j}" cover images/{info["cover"]} is missing')
    for rel in site['home_hero'] + site['home_tall']:
        if rel not in BY_REL:
            problems.append(f'site.json home photo {rel} is not in photos.json, so it is missing')
    files = {str(f.relative_to(IMAGES)).replace('\\', '/') for f in IMAGES.rglob('*') if f.is_file()}
    return sorted(files - listed - used_elsewhere)


# ---------------------------------------------------------------- main
def main():
    unused = check_content()
    if any('missing' in p for p in problems):
        print('\n'.join('  ! ' + p for p in problems))
        sys.exit('Build stopped: fix the problems above first.')

    # Remove the previous build, but never the photos
    for item in DOCS.iterdir() if DOCS.exists() else []:
        if item.name == 'images':
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    (DOCS / 'assets').mkdir(parents=True, exist_ok=True)
    for name in ('style.css', 'site.js', 'favicon.svg'):
        shutil.copy2(SRC / 'assets' / name, DOCS / 'assets' / name)
    (DOCS / '.nojekyll').write_text('', 'utf-8')  # tell GitHub to publish the files as they are
    shutil.copytree(SRC / 'budget', DOCS / 'budget')  # the budget app, copied as it is (not in the sitemap)
    shutil.copytree(SRC / 'lesen', DOCS / 'lesen')    # the German reader app (books made by tools/lesen/build_books.py)

    for lang in LANGS:
        build_home(lang)
        build_journeys(lang)
        for g in GALLERIES:
            build_gallery(lang, g)
        build_stories(lang)
        build_about(lang)
        build_contact(lang)
        build_text_page(lang, 'terms')
        build_text_page(lang, 'privacy')
    build_404()
    build_redirects()
    build_sitemap()

    pages = len(list(DOCS.rglob('index.html')))
    print(f'Built {pages} pages into docs/  ({len(ALL)} photos, {len(stories)} stories, '
          f'journeys shown: {", ".join(VISIBLE_JOURNEYS) or "none"})')
    hidden = [j for j in journeys if j not in VISIBLE_JOURNEYS]
    if hidden:
        print(f'  journeys waiting for photos (need {JOURNEY_MIN_PHOTOS}+): {", ".join(hidden)}')
    for p in problems:
        print('  ! ' + p)
    if unused:
        print(f'  {len(unused)} photo(s) in docs/images are not on the site yet:')
        for u in unused:
            print('    - ' + u)


if __name__ == '__main__':
    main()
