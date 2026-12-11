# milzner.github.io

Personal website and CV of Miriam Milzner: **[milzner.github.io](https://milzner.github.io)**

| Page | For |
|---|---|
| [`/`](https://milzner.github.io) | Short introduction |
| [`/reports/`](https://milzner.github.io/reports/) | Project reports for non-specialist readers |
| [`/cv/`](https://milzner.github.io/cv/) | CV with two views: concise industry version (default) and full academic version |
| [`/cv/#academic`](https://milzner.github.io/cv/#academic) | Direct link to the academic view |
| [`/contact/`](https://milzner.github.io/contact/) | Contact details |

Both CV views are rendered to A4 PDFs at build time (**Download PDF** button).

## How it works

All content lives in one file, [`data/cv.toml`](data/cv.toml). Each entry can be tagged
with an audience (`industry`, `academic`). A small generator,
[`build.py`](build.py), renders static HTML for every view from that file. It uses only the
Python standard library: no framework and no `node_modules`.

```
data/cv.toml   ─┐
data/reports/  ─┤
static/        ─┼─►  build.py  ─►  _site/  ─►  GitHub Pages
                │     (validates data, renders pages, sitemap)
```

- **One source of truth:** a change in `cv.toml` updates the website and both CVs.
- **Validated:** the build fails on unknown audience tags, malformed dates or missing fields.
- **Fast and accessible:** semantic HTML, only a few lines of JavaScript (CV view
  switch, print button; everything is readable without it), dark mode, skip link, visible focus states.
- **Font:** set in [ABC Areal](https://abcdinamo.com/typefaces/areal) by Dinamo, self-hosted.
  Its licence does not allow the font files in a public repository, so they live in a
  private repository and the deploy workflow copies them into `static/fonts/` (gitignored).
- **CI/CD:** GitHub Actions builds the site, checks all links with
  [lychee](https://github.com/lycheeverse/lychee) and deploys to GitHub Pages.

## Reports

Investigation reports for non-specialist readers live in `data/reports/*.toml`, one file
each. They follow a fixed structure: bottom line, findings with evidence and confidence,
pivot path, caveats, implications, and a methods section linking the code. A report with
`draft = true` is only built for local preview. It is never deployed.

To add a report, create `data/reports/<slug>.toml` (the slug becomes the URL
`/reports/<slug>/`) with the keys `load_reports()` in `build.py` requires. A filled-in
example with comments is in the git history: `git show cb73d71:data/reports/wikipedia-coordination.toml`.
The overview page `/reports/` picks it up automatically once `draft = false`.
Optional threat-report sections: `[[tactics]]` (DISARM tactics and techniques), `breakout` +
`impact` (Ben Nimmo's Breakout Scale, 1–6) and `attribution` + `attribution_confidence`.

## Local development

Requires Python ≥ 3.11. For the right font locally, put the ABC Areal `.woff2` files in
`static/fonts/`; without them the site falls back to system fonts.

```sh
python3 build.py --serve   # http://localhost:8000 (includes draft reports)
CHROME=/path/to/chrome python3 build.py --pdf   # also render the CV PDFs (CI does this)
```
