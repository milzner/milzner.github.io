# milzner.github.io

Personal website and CV of Miriam Milzner: **[milzner.github.io](https://milzner.github.io)**

| Page | For |
|---|---|
| [`/`](https://milzner.github.io) | Overview and highlights |
| [`/reports/`](https://milzner.github.io/reports/) | Project reports for non-specialist readers |
| [`/cv/`](https://milzner.github.io/cv/) | CV with two views: concise industry version (default) and full academic version |
| [`/cv/#academic`](https://milzner.github.io/cv/#academic) | Direct link to the academic view |
| [`/contact/`](https://milzner.github.io/contact/) | Contact details |

Both CV views print cleanly to A4 (**Save as PDF** button).

## How it works

All content lives in one file, [`data/cv.toml`](data/cv.toml). Each entry can be tagged
with an audience (`industry`, `academic`). A small generator,
[`build.py`](build.py), renders static HTML for every view from that file. It uses only the
Python standard library: no framework and no `node_modules`.

```
data/cv.toml   ─┐
static/        ─┼─►  build.py  ─►  _site/  ─►  GitHub Pages
                │     (validates data, renders pages, sitemap)
```

- **One source of truth:** a change in `cv.toml` updates the website and both CVs.
- **Validated:** the build fails on unknown audience tags, malformed dates or missing fields.
- **Fast and accessible:** semantic HTML, only a few lines of JavaScript (CV view
  switch, print button; everything is readable without it), system fonts, dark mode, skip link, visible focus states.
- **CI/CD:** GitHub Actions builds the site, checks all links with
  [lychee](https://github.com/lycheeverse/lychee) and deploys to GitHub Pages.

## Reports

Investigation reports for non-specialist readers live in `data/reports/*.toml`, one file
each. They follow a fixed structure: bottom line, findings with evidence and confidence,
pivot path, caveats, implications, and a methods section linking the code. A report with
`draft = true` is only built for local preview. It is never deployed.

To add a report, copy an existing file in `data/reports/`, change `slug` (this becomes
the URL `/reports/<slug>/`), and fill in the fields. The overview page `/reports/` and
the home page pick it up automatically once `draft = false`.

## Local development

Requires Python ≥ 3.11.

```sh
python3 build.py --serve   # http://localhost:8000 (includes draft reports)
```
