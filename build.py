"""
Builds the website.

    py build.py

Reads everything in src/ (texts, photo lists, design, scripts) and writes the
finished site into docs/, which is what GitHub Pages publishes.

  src/content/site.json       site name, address, menu and button texts (EN + DE)
  src/content/galleries.json  gallery covers, descriptions and filters
  src/content/photos.json     every photo: file, tags, title and caption (EN + DE)
  src/content/stories.json    the travel stories (EN + DE)
  src/pages/*.html            longer page texts (about, terms, privacy)
  src/assets/                 style.css, site.js, favicon.svg
  docs/images/<gallery>/      the photos themselves (the only copy)

Do not edit the .html files inside docs/ by hand: the next build replaces them.
"""
import datetime
import hashlib
import html
import json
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


def load(name):
    return json.loads((SRC / 'content' / name).read_text('utf-8'))


site = load('site.json')
galleries = load('galleries.json')
photos = load('photos.json')
stories = load('stories.json')
T = site['text']
YEAR = datetime.date.today().year
problems = []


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


# ---------------------------------------------------------------- addresses
def path_of(key, lang):
    """Address of a page relative to the site root, e.g. 'de/wildlife/'."""
    prefix = '' if lang == 'en' else 'de/'
    if key == 'home':
        return prefix
    if key.startswith('story:'):
        return f'{prefix}stories/{key[6:]}/'
    return f'{prefix}{key}/'


def href(root, key, lang):
    return (root + path_of(key, lang)) or './'


def depth_of(key, lang):
    return path_of(key, lang).count('/')


def fingerprint(name):
    return hashlib.md5((SRC / 'assets' / name).read_bytes()).hexdigest()[:8]


ASSET_V = {n: fingerprint(n) for n in ('style.css', 'site.js')}


# ---------------------------------------------------------------- layout
def layout(lang, key, title, description, body, root=None, share_image=None):
    t = T[lang]
    if root is None:
        root = '../' * depth_of(key, lang)
    other = 'de' if lang == 'en' else 'en'
    canonical = site['url'] + path_of(key, lang)
    share = site['url'] + 'images/' + (share_image or site['share_image'])
    full_title = title if key == 'home' else f'{title} · {site["name"]}'

    def nav_link(k, label, cls=''):
        current = ' aria-current="page"' if k == key else ''
        cls_attr = f' class="{cls}"' if cls else ''
        return f'<a href="{href(root, k, lang)}"{cls_attr}{current}>{esc(label)}</a>'

    lang_links = []
    for code in LANGS:
        current = ' aria-current="true"' if code == lang else ''
        lang_links.append(f'<a href="{href(root, key, code)}" hreflang="{code}" lang="{code}"'
                          f' title="{T[code]["lang_name"]}"{current}>{code.upper()}</a>')

    menu = '\n'.join([
        nav_link('home', t['home'], 'gap'),
        nav_link('wildlife', t['wildlife']),
        nav_link('landscapes', t['landscapes']),
        nav_link('culture', t['culture']),
        nav_link('stories', t['stories'], 'gap'),
        nav_link('about', t['about']),
        nav_link('contact', t['contact']),
    ])
    footer_nav = '\n'.join(nav_link(k, t[k]) for k in
                           ['wildlife', 'landscapes', 'culture', 'stories', 'about', 'contact'])
    ig = f'https://www.instagram.com/{site["instagram"]}/'

    return f'''<!DOCTYPE html>
<html lang="{lang}" class="no-js">
<head>
<meta charset="utf-8">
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
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@300;400;600&family=Lora:ital,wght@0,400;0,500;1,400&display=swap">
<link rel="stylesheet" href="{root}assets/style.css?v={ASSET_V['style.css']}">
<script src="{root}assets/site.js?v={ASSET_V['site.js']}" defer></script>
</head>
<body>
<a class="skip" href="#main">{esc(t['skip'])}</a>

<header class="site-header">
  <div class="header-inner">
    <a class="brand" href="{href(root, 'home', lang)}">
      <span class="brand-name">{esc(site['name'])}</span>
      <span class="brand-tag">{esc(t['tagline'])}</span>
    </a>
    <div class="header-controls">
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

<main id="main">
{body}
</main>

<footer class="site-footer">
  <p class="quote">“{esc(t['quote'])}”</p>
  <nav aria-label="Footer">
{footer_nav}
  </nav>
  <p class="small">
    <a href="{href(root, 'terms', lang)}">{esc(t['terms'])}</a> ·
    <a href="{href(root, 'privacy', lang)}">{esc(t['privacy'])}</a> ·
    <a href="{ig}" target="_blank" rel="noopener">Instagram</a>
  </p>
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


# ---------------------------------------------------------------- pieces
def gallery_card(root, lang, g):
    t = T[lang]
    cover = galleries[g]['cover']
    return f'''<a class="card" href="{href(root, g, lang)}">
  <div class="card-img">{img(root, f"{g}/{cover}", t[g])}</div>
  <h3 class="card-title">{esc(t[g])}</h3>
  <p class="card-meta">{len(photos[g])} {esc(t['photos'])}</p>
</a>'''


def story_card(root, lang, s):
    t = T[lang]
    if s.get('image'):
        picture = f'<div class="card-img">{img(root, s["image"], s["title"][lang])}</div>'
    else:
        picture = f'<div class="card-img empty" aria-hidden="true"><span>{esc(s["place"][lang])}</span></div>'
    teaser = s['text'][lang][0].split('. ')[0] + '…'
    return f'''<a class="card" href="{href(root, 'story:' + s['slug'], lang)}">
  {picture}
  <h3 class="card-title">{esc(s['title'][lang])}</h3>
  <p class="card-meta">{esc(s['place'][lang])}</p>
  <p class="card-text">{esc(teaser)}</p>
  <span class="more">{esc(t['read_story'])} →</span>
</a>'''


def slideshow(root, cls, items, lang):
    data = [{'src': f'{root}images/{g}/{p["file"]}', 'alt': p['title'][lang]} for g, p in items]
    first, second = items[0], items[1 % len(items)]
    return (f'<div class="{cls}" data-slideshow="{esc(json.dumps(data, ensure_ascii=False))}">\n'
            f'  {img(root, first[0] + "/" + first[1]["file"], first[1]["title"][lang], "fade is-active", eager=(cls == "hero"))}\n'
            f'  {img(root, second[0] + "/" + second[1]["file"], second[1]["title"][lang], "fade")}\n'
            f'</div>')


def home_items(kind):
    return [(g, p) for g in GALLERIES for p in photos[g] if p.get('home') == kind]


# ---------------------------------------------------------------- pages
def build_home(lang):
    t, root = T[lang], '../' * depth_of('home', lang)
    body = f'''{slideshow(root, 'hero', home_items('hero'), lang)}
<h1 class="visually-hidden">{esc(site['name'])} · {esc(t['tagline'])}</h1>
<p class="bio reveal">{esc(t['home_bio'])}</p>

<section class="reveal" aria-labelledby="g-title">
  <h2 class="section-title" id="g-title">{esc(t['galleries'])}</h2>
  <div class="cards">
{''.join(gallery_card(root, lang, g) for g in GALLERIES)}
  </div>
</section>

<section class="reveal" aria-labelledby="s-title">
  <h2 class="section-title" id="s-title">{esc(t['stories'])}</h2>
  <div class="cards two">
{''.join(story_card(root, lang, s) for s in stories)}
  </div>
</section>

{slideshow(root, 'tall reveal', home_items('tall'), lang)}'''
    write('home', lang, layout(lang, 'home', t['home_title'], t['home_description'], body))


def build_gallery(lang, g):
    t, root = T[lang], '../' * depth_of(g, lang)
    used = {tag for p in photos[g] for tag in p['tags']}
    for p in photos[g]:
        for tag in p['tags']:
            if tag not in {f['id'] for f in galleries[g]['filters']}:
                problems.append(f'{g}/{p["file"]}: tag "{tag}" has no filter in galleries.json')
    filters = [f for f in galleries[g]['filters'] if f['id'] in used]
    buttons = [f'<button type="button" data-filter="all" aria-pressed="true">{esc(t["all"])}</button>']
    buttons += [f'<button type="button" data-filter="{f["id"]}" aria-pressed="false">{esc(f[lang])}</button>'
                for f in filters]
    figures = []
    for n, p in enumerate(photos[g]):
        title, caption = p['title'][lang], p['caption'][lang]
        figures.append(
            f'<figure data-tags="{" ".join(p["tags"])}"><button type="button" '
            f'data-title="{esc(title)}" data-caption="{esc(caption)}">'
            f'{img(root, g + "/" + p["file"], title, eager=n < 3)}</button></figure>')
    body = f'''<h1 class="page-title">{esc(t[g])}</h1>
<nav class="filters" aria-label="{esc(t['filter_label'])}">
  {''.join(buttons) if filters else ''}
</nav>
<div class="grid">
{chr(10).join(figures)}
</div>
{lightbox(t)}'''
    cover = f'{g}/{galleries[g]["cover"]}'
    write(g, lang, layout(lang, g, t[g], galleries[g]['description'][lang], body, share_image=cover))


def lightbox(t):
    icon = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{}"/></svg>'
    return f'''<div class="lightbox" id="lightbox" role="dialog" aria-modal="true" aria-hidden="true">
  <button class="lb-btn lb-close" type="button" aria-label="{esc(t['close'])}">{icon.format('M6 6l12 12M18 6L6 18')}</button>
  <button class="lb-btn lb-full" type="button" aria-label="{esc(t['fullscreen'])}">{icon.format('M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3')}</button>
  <button class="lb-btn lb-prev" type="button" aria-label="{esc(t['prev'])}">{icon.format('M15 18l-6-6 6-6')}</button>
  <button class="lb-btn lb-next" type="button" aria-label="{esc(t['next'])}">{icon.format('M9 18l6-6-6-6')}</button>
  <figure>
    <img src="data:," alt="">
    <figcaption><div class="lb-title"></div><div class="lb-caption"></div><div class="lb-count"></div></figcaption>
  </figure>
</div>'''


def build_stories(lang):
    t, root = T[lang], '../' * depth_of('stories', lang)
    body = f'''<h1 class="page-title">{esc(t['stories'])}</h1>
<p class="page-intro">{esc(t['stories_intro'])}</p>
<div class="cards two">
{''.join(story_card(root, lang, s) for s in stories)}
</div>'''
    write('stories', lang, layout(lang, 'stories', t['stories'], t['stories_description'], body))

    for n, s in enumerate(stories):
        key = 'story:' + s['slug']
        root = '../' * depth_of(key, lang)
        photo = (f'<figure class="story-photo">{img(root, s["image"], s["title"][lang], eager=True)}</figure>'
                 if s.get('image') else '')
        paragraphs = '\n'.join(f'<p>{esc(p)}</p>' for p in s['text'][lang])
        nxt = stories[(n + 1) % len(stories)]
        next_link = '' if nxt is s else (
            f'<div class="story-next"><span class="label">{esc(t["next_story"])}</span>'
            f'<a href="{href(root, "story:" + nxt["slug"], lang)}">{esc(nxt["title"][lang])} →</a></div>')
        body = f'''<article class="story">
  <a class="story-back" href="{href(root, 'stories', lang)}">← {esc(t['all_stories'])}</a>
  <h1>{esc(s['title'][lang])}</h1>
  <p class="place">{esc(s['place'][lang])}</p>
  {photo}
  <div class="story-body">
{paragraphs}
  </div>
  {next_link}
</article>'''
        description = s['text'][lang][0].split('. ')[0] + '.'
        write(key, lang, layout(lang, key, s['title'][lang], description, body, share_image=s.get('image')))


def build_about(lang):
    t, root = T[lang], '../' * depth_of('about', lang)
    ig = site['instagram']
    body = f'''<div class="about">
  <div class="about-photo">{img(root, ABOUT_PHOTO, site['name'], eager=True)}</div>
  <div class="about-text">
    <h1>{esc(t['about_title'])}</h1>
{fragment('about', lang, root)}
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
        form = f'<p class="notice">{esc(t["form_soon"])}</p>'
    body = f'''<div class="contact">
  <h1 class="page-title">{esc(t['contact_title'])}</h1>
  <p class="page-intro">{esc(t['contact_intro'])}</p>
  {form}
  <p class="social">{esc(t['follow'])} <a href="https://www.instagram.com/{ig}/" target="_blank" rel="noopener">@{ig}</a></p>
</div>'''
    write('contact', lang, layout(lang, 'contact', t['contact'], t['contact_description'], body))


def build_text_page(lang, key):
    t, root = T[lang], '../' * depth_of(key, lang)
    body = f'''<div class="text-page">
  <h1 class="page-title">{esc(t[key])}</h1>
{fragment(key, lang, root)}
</div>'''
    write(key, lang, layout(lang, key, t[key], t[key + '_description'], body))


def build_404():
    t, base = T['en'], site['base_path']
    body = f'''<div class="text-page centered">
  <h1 class="page-title">{esc(t['notfound_title'])}</h1>
  <p>{esc(t['notfound_text'])}</p>
  <p lang="de">{esc(T['de']['notfound_text'])}</p>
  <p style="margin-top:30px"><a href="{base}">{esc(t['back_home'])}</a> · <a href="{base}de/" lang="de">{esc(T['de']['back_home'])}</a></p>
</div>'''
    page = layout('en', 'home', t['notfound_title'], t['notfound_text'], body, root=base)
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
    keys = ['home', *GALLERIES, 'stories', *('story:' + s['slug'] for s in stories),
            'about', 'contact', 'terms', 'privacy']
    urls = '\n'.join(f'  <url><loc>{site["url"]}{path_of(k, lang)}</loc></url>' for k in keys for lang in LANGS)
    (DOCS / 'sitemap.xml').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}\n</urlset>\n', 'utf-8')


# ---------------------------------------------------------------- checks
def check_photos():
    listed = set()
    for g in GALLERIES:
        for p in photos[g]:
            rel = f'{g}/{p["file"]}'
            listed.add(rel)
            if not (IMAGES / rel).exists():
                problems.append(f'photos.json lists images/{rel}, but the file is missing')
            for lang in LANGS:
                if not p['title'].get(lang):
                    problems.append(f'images/{rel}: no {lang.upper()} title')
    for s in stories:
        if s.get('image') and not (IMAGES / s['image']).exists():
            problems.append(f'story "{s["slug"]}" uses images/{s["image"]}, but the file is missing')
    unused = sorted(str(f.relative_to(IMAGES)).replace('\\', '/') for f in IMAGES.rglob('*')
                    if f.is_file() and str(f.relative_to(IMAGES)).replace('\\', '/') not in listed)
    unused = [u for u in unused if u != ABOUT_PHOTO and u not in {s.get('image') for s in stories}]
    return unused


# ---------------------------------------------------------------- main
def main():
    unused = check_photos()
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

    for lang in LANGS:
        build_home(lang)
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
    print(f'Built {pages} pages into docs/  ({sum(len(v) for v in photos.values())} photos, {len(stories)} stories)')
    for p in problems:
        print('  ! ' + p)
    if unused:
        print(f'  {len(unused)} photo(s) in docs/images are not on the site yet:')
        for u in unused:
            print('    - ' + u)


if __name__ == '__main__':
    main()
