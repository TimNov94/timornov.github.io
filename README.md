# Timor Novoselsky · Photography

Portfolio website, in English and German.
Live: https://timnov94.github.io/timornov.github.io/

## How it works

```
src/        everything you edit (texts, photo lists, design)
docs/       the finished website that GitHub publishes
build.py    turns src/ into docs/
```

| To change…                         | Edit                          |
|------------------------------------|-------------------------------|
| photo titles, captions, filters    | `src/content/photos.json`     |
| gallery covers and filter names    | `src/content/galleries.json`  |
| stories                            | `src/content/stories.json`    |
| menu, buttons, short page texts    | `src/content/site.json`       |
| About, Terms, Privacy pages        | `src/pages/*.en.html` / `*.de.html` |
| colours, fonts, layout             | `src/assets/style.css`        |

Photos live only in `docs/images/<gallery>/`.

After any change, build the site:

```
py build.py
```

Do not edit the `.html` files inside `docs/` by hand: the next build replaces them.

## Adding a photo

1. Put the JPEG in `docs/images/<gallery>/` (lowercase name, hyphens, e.g. `lake-thun.jpg`).
2. Add an entry for it in `src/content/photos.json` with its tags, and a title and caption in EN and DE.
3. Run `py build.py`. It lists any photo that is in a folder but not yet on the site.

## Preview on this computer

```
py -m http.server 8765 --directory docs
```

Then open http://127.0.0.1:8765/
