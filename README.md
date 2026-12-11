# milzner.github.io

My personal website: **[milzner.github.io](https://milzner.github.io)**. It has a short intro, my CV (industry and academic versions, each also as a PDF), reports on my research and contact details.

## How it works

The content lives in two places:

- [`data/cv.toml`](data/cv.toml) holds everything about me. Entries tagged `audience = ["industry"]` or `["academic"]` appear in only one CV; untagged entries appear in both.
- `data/reports/*.toml` holds the reports, one file each.

[`build.py`](build.py) turns these into static HTML in `_site/`, using only the Python standard library. On every push to `main`, GitHub Actions builds the site, renders the CV PDFs with headless Chrome, checks all links and deploys to GitHub Pages. If the data is invalid or a link is broken, nothing is deployed.

## Run it locally

Requires Python 3.11 or newer.

```sh
python3 build.py --serve                        # preview at http://localhost:8000, including draft reports
CHROME=/path/to/chrome python3 build.py --pdf   # also render the CV PDFs
```

## Add a report

Create `data/reports/<slug>.toml`; it is published at `/reports/<slug>/`. `load_reports()` in `build.py` lists the required keys. A commented example is in the git history: `git show cb73d71:data/reports/wikipedia-coordination.toml`.

Optional sections: `[[tactics]]` (DISARM tactics and techniques), `breakout` and `impact` (Breakout Scale, 1–6), `attribution` and `attribution_confidence`.

While a report has `draft = true`, it appears only in the local preview. Set `draft = false` to publish it.

## Font

The site is set in [ABC Areal](https://abcdinamo.com/typefaces/areal) by Dinamo. Its licence does not allow the font files in a public repository, so they live in a private one and the deploy workflow copies them into `static/fonts/` (gitignored). Locally, the site falls back to system fonts unless you put the `.woff2` files there yourself.
