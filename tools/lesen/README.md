# Lesen – German reader

A reading app for German books: tap any word to see its base form, gender (der/die/das),
plural and English meaning, save words, and practise them later.

Live at: `/lesen/` on the website (`src/lesen/` → copied to `docs/lesen/` by `build.py`).

## Files

```
tools/lesen/books.json           the list of books (Project Gutenberg numbers, titles, levels, how to find chapters)
tools/lesen/build_books.py       makes the book data
tools/lesen/function_words.json  hand-written meanings for little words (der, doch, ja, schon …)
tools/lesen/cache/               downloads (not in git)
src/lesen/index.html             the app
src/lesen/books/                 the made book data: index.json, <book>/dict.json, <book>/ch<N>.json
```

## Adding a book

1. Find the book on gutenberg.org (it must be in German). Its number is in the address,
   e.g. `gutenberg.org/ebooks/22367` → `22367`.
2. Add it to `tools/lesen/books.json` (copy an existing entry).
   - `mode: "pre"` works for most books: chapter titles are short lines after a few empty lines.
   - `start` is the title of the first chapter, `stop` the text where the story ends.
3. Check how it is split:
   ```
   python3 tools/lesen/build_books.py --chapters <id>
   ```
4. Make it, then build the site:
   ```
   python3 tools/lesen/build_books.py <id>
   py build.py
   ```
5. In `src/lesen/sw.js`, raise `VERSION` (e.g. `lesen-v2`) so phones load the new list.

Only use books that are free (public domain), because the website is public.

## What the build needs

```
pip install HanTa wordfreq
pip install --no-deps german-nouns
```
and the Ding dictionary (downloaded automatically on Ubuntu/Debian, see the top of `build_books.py`).

## How it works

- HanTa (Hanover Tagger) finds the base form and word type of every word in its sentence,
  e.g. *gingen → gehen*, *Häusern → Haus*, and separable verbs (*fängt … an → anfangen*).
- Old spellings (*thun, Thür, daß*) are matched to modern ones.
- Gender and plural come from Wiktionary (german-nouns); compounds take the gender of their last part.
- English meanings come from the Ding dictionary (TU Chemnitz, GPL); the most common meanings are put first
  using English word frequencies (wordfreq).
- Saved words and reading progress stay in the browser (localStorage) on that device.
