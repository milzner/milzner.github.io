#!/usr/bin/env python3
"""Build the static site from data/cv.toml.

Standard library only (Python >= 3.11). Output goes to _site/.

    python3 build.py            # build (published content only)
    python3 build.py --serve    # build incl. draft reports and preview on http://localhost:8000
"""

from __future__ import annotations

import json
import shutil
import sys
import tomllib
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "cv.toml"
STATIC = ROOT / "static"
OUT = ROOT / "_site"
SITE_URL = "https://milzner.github.io"
AUDIENCES = {"industry", "academic"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


# --------------------------------------------------------------------------
# Data helpers
# --------------------------------------------------------------------------

class DataError(ValueError):
    pass


def validate(cv: dict) -> None:
    """Fail the build early on inconsistent data instead of shipping it."""
    errors = []
    for section, entries in cv.items():
        if not isinstance(entries, list):
            continue
        for i, entry in enumerate(entries):
            bad = set(entry.get("audience", [])) - AUDIENCES
            if bad:
                errors.append(f"{section}[{i}]: unknown audience {sorted(bad)}")
            for key in ("start", "end", "date"):
                value = entry.get(key)
                if value and value != "present" and not _is_month(value) and section != "teaching":
                    errors.append(f"{section}[{i}].{key}: expected YYYY-MM, got {value!r}")
    for i, pub in enumerate(cv.get("publications", [])):
        if pub.get("status") not in {"published", "accepted", "submitted", "wip"}:
            errors.append(f"publications[{i}]: invalid status {pub.get('status')!r}")
    for i, proj in enumerate(cv.get("projects", [])):
        if proj.get("status") not in {"published", "accepted", "ongoing"}:
            errors.append(f"projects[{i}]: invalid status {proj.get('status')!r}")
    for i, exp in enumerate(cv.get("experience", [])):
        aud = exp.get("audience", AUDIENCES)
        if "industry" in aud and not exp.get("industry"):
            errors.append(f"experience[{i}] ({exp['org']}): shown in industry CV but has no `industry` bullets")
    if errors:
        raise DataError("Invalid data/cv.toml:\n  " + "\n  ".join(errors))


def _is_month(value: str) -> bool:
    parts = value.split("-")
    return len(parts) == 2 and parts[0].isdigit() and len(parts[0]) == 4 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12


def for_audience(entries: list[dict], audience: str) -> list[dict]:
    return [e for e in entries if audience in e.get("audience", AUDIENCES)]


def month(value: str) -> str:
    if value == "present":
        return "present"
    if not _is_month(value):
        return value
    y, m = value.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def span(entry: dict) -> str:
    return f"{month(entry['start'])} – {month(entry['end'])}"


def e(text: str) -> str:
    """Escape and normalise whitespace from multi-line TOML strings."""
    return escape(" ".join(str(text).split()))


def authors(text: str) -> str:
    return e(text).replace("Milzner, M.", "<strong>Milzner, M.</strong>")


# --------------------------------------------------------------------------
# Components
# --------------------------------------------------------------------------

def section(title: str, body: str, id_: str | None = None) -> str:
    anchor = f' id="{id_}"' if id_ else ""
    return f'<section{anchor}><h2>{escape(title)}</h2>{body}</section>'


def links_html(links: list[dict], cls: str = "links") -> str:
    if not links:
        return ""
    items = "".join(f'<li><a href="{escape(l["url"])}">{escape(l["label"])}</a></li>' for l in links)
    return f'<ul class="{cls}">{items}</ul>'


def contact_line(profile: dict) -> str:
    links = [{"label": profile["email"], "url": f"mailto:{profile['email']}"}] + profile.get("links", [])
    return links_html(links, "contact")


STATUS_LABEL = {"published": "Published", "accepted": "Accepted", "ongoing": "Ongoing"}


def project_meta(p: dict) -> str:
    venue = f" · {e(p['venue'])}" if p.get("venue") else ""
    return f'<span class="status status-{p["status"]}">{STATUS_LABEL[p["status"]]}</span>{venue}'


def project_cards(projects: list[dict]) -> str:
    cards = []
    for p in projects:
        tags = "".join(f"<li>{escape(t)}</li>" for t in p.get("tags", []))
        cards.append(
            f'<article class="card"><p class="meta">{project_meta(p)}</p><h3>{e(p["title"])}</h3>'
            f'<p>{e(p.get("short") or p["summary"])}</p>'
            f'<ul class="tags" aria-label="Topics">{tags}</ul>{links_html(p.get("links", []))}</article>'
        )
    return f'<div class="cards">{"".join(cards)}</div>'


def project_list(projects: list[dict]) -> str:
    items = "".join(
        f'<li><strong>{e(p["title"])}</strong> <span class="muted">({STATUS_LABEL[p["status"]].lower()}'
        f'{", " + e(p["venue"]) if p.get("venue") else ""})</span>. {e(p["summary"])}'
        f'{" " + e(p["findings"]) if p.get("findings") else ""}</li>'
        for p in projects
    )
    return f'<ul class="bullets">{items}</ul>'


def publication(pub: dict) -> str:
    venue = f' <em>{e(pub["venue"])}</em>' if pub.get("venue") else ""
    details = f', {e(pub["details"])}' if pub.get("details") else ""
    doi = (
        f' <a href="https://doi.org/{escape(pub["doi"])}">doi:{escape(pub["doi"])}</a>'
        if pub.get("doi") else ""
    )
    return (
        f'<li>{authors(pub["authors"])} ({e(pub["year"])}). '
        f'{e(pub["title"])}.{venue}{details}.{doi}</li>'
    )


def publications(pubs: list[dict], numbered: bool = False) -> str:
    tag = "ol reversed" if numbered else "ul"
    close = "ol" if numbered else "ul"
    return f'<{tag} class="refs">{"".join(publication(p) for p in pubs)}</{close}>'


def experience(entries: list[dict], audience: str) -> str:
    rows = []
    for x in entries:
        unit = f'<p class="muted">{e(x["unit"])}</p>' if x.get("unit") else ""
        if audience == "industry":
            body = '<ul class="bullets">' + "".join(f"<li>{e(b)}</li>" for b in x["industry"]) + "</ul>"
        else:
            body = f'<p>{e(x["academic"])}</p>' if x.get("academic") else ""
        rows.append(
            f'<div class="entry"><div class="entry-head"><h3>{e(x["role"])} · {e(x["org"])}, {e(x["location"])}</h3>'
            f'<span class="date">{span(x)}</span></div>{unit}{body}</div>'
        )
    return "".join(rows)


def education(entries: list[dict]) -> str:
    return "".join(
        f'<div class="entry"><div class="entry-head"><h3>{e(x["degree"])}, {e(x["field"])}</h3>'
        f'<span class="date">{span(x)}</span></div><p class="muted">{e(x["institution"])}</p></div>'
        for x in entries
    )


def skills(groups: list[dict], languages: list[dict]) -> str:
    rows = "".join(
        f'<dt>{e(g["group"])}</dt><dd>{" · ".join(e(i) for i in g["items"])}</dd>' for g in groups
    )
    langs = " · ".join(f'{e(l["name"])} ({e(l["level"])})' for l in languages)
    return f'<dl class="skills">{rows}<dt>Languages</dt><dd>{langs}</dd></dl>'


def dated_list(entries: list[dict], detail_key: str) -> str:
    items = "".join(
        f'<li><span class="date">{escape(month(x["date"]))}</span>'
        f'<span><strong>{e(x["title"])}</strong><br><span class="muted">{e(x[detail_key])}</span></span></li>'
        for x in entries
    )
    return f'<ul class="dated">{items}</ul>'


ROLE_LABEL = {"presenting": "Presenting author", "co-author": "Co-author", "chair": "Panel chair"}


def talks(entries: list[dict]) -> str:
    items = []
    for t in entries:
        with_ = f' (with {e(t["with"])})' if t.get("with") else ""
        items.append(
            f'<li>{e(t["title"])}. <em>{ROLE_LABEL[t["role"]]}</em>, {e(t["event"])}, '
            f'{month(t["date"])}{with_}.</li>'
        )
    return f'<ol reversed class="refs">{"".join(items)}</ol>'


# --------------------------------------------------------------------------
# Page layout
# --------------------------------------------------------------------------

NAV = [("/", "Home"), ("/reports/", "Reports"), ("/cv/", "CV"), ("/contact/", "Contact")]


def current_nav(path: str) -> str:
    """The nav entry for a path: the longest matching prefix (so /reports/x/ marks Reports)."""
    matches = [href for href, _ in NAV if path == href or (href != "/" and path.startswith(href))]
    return max(matches, key=len) if matches else ""


def page(*, path: str, title: str, description: str, body: str, profile: dict,
         jsonld: dict | None = None, noindex: bool = False) -> str:
    current = ' aria-current="page"'
    nav = "".join(
        f'<a href="{href}"{current if href == current_nav(path) else ""}>{label}</a>' for href, label in NAV
    )
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    year = date.today().year
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{SITE_URL}{path}">
<meta property="og:type" content="profile">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{SITE_URL}{path}">
{f'<meta property="og:image" content="{SITE_URL}{escape(profile["photo"])}">' if profile.get("photo") else ""}
<meta name="color-scheme" content="light dark">
{'<meta name="robots" content="noindex">' if noindex else ""}
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/style.css">
{ld}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="/">{escape(profile["name"])}</a>
    <nav aria-label="Main">{nav}</nav>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <p>© {year} {escape(profile["name"])} · Built from a single data file with a small Python generator ·
  <a href="https://github.com/milzner/milzner.github.io">Source</a></p>
</footer>
</body>
</html>
"""


CV_VIEWS = [("industry", "Industry"), ("academic", "Academic")]

# Switches between the CV views without reloading. Without JavaScript both views
# are simply shown one after the other. /cv/#academic opens the academic view;
# a hash pointing inside a view (e.g. #publications) opens that view.
CV_SWITCH_JS = """<script>
(() => {
  const tabs = [...document.querySelectorAll('.cv-switch [role="tab"]')];
  const panels = [...document.querySelectorAll('.cv-panel')];
  const show = (hash, scroll) => {
    const el = hash && document.getElementById(hash);
    const panel = (el && el.closest('.cv-panel')) || panels[0];
    panels.forEach(p => { p.hidden = p !== panel; });
    tabs.forEach(t => {
      const on = t.getAttribute('aria-controls') === panel.id;
      t.setAttribute('aria-selected', on);
      t.tabIndex = on ? 0 : -1;
    });
    if (scroll && el && el !== panel) el.scrollIntoView();
  };
  tabs.forEach(t => t.addEventListener('click', ev => {
    ev.preventDefault();
    const id = t.getAttribute('aria-controls');
    history.replaceState(null, '', id === panels[0].id ? location.pathname : '#' + id);
    show(id, false);
  }));
  addEventListener('hashchange', () => show(location.hash.slice(1), true));
  show(location.hash.slice(1), true);
})();
</script>"""


def cv_header(profile: dict) -> str:
    tabs = "".join(
        f'<a role="tab" id="tab-{key}" href="#{key}" aria-controls="{key}" '
        f'aria-selected="{"true" if i == 0 else "false"}">{label}</a>'
        for i, (key, label) in enumerate(CV_VIEWS)
    )
    return f"""
<header class="cv-header">
  <h1>{escape(profile["name"])}</h1>
  <p class="headline">{e(profile["headline_home"])}</p>
  <p class="muted">{escape(profile["location"])}</p>
  {contact_line(profile)}
  <div class="actions no-print">
    <div class="cv-switch" role="tablist" aria-label="CV version">{tabs}</div>
    <button type="button" class="secondary" onclick="window.print()">Save as PDF</button>
  </div>
</header>"""


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

CONFIDENCE = {
    "high": "Multiple independent indicators agree; alternative explanations are unlikely.",
    "moderate": "Indicators agree, but plausible alternative explanations remain.",
    "low": "Based on few or weak indicators; treat as a lead, not a conclusion.",
}


def load_reports() -> list[dict]:
    reports = []
    for path in sorted((ROOT / "data" / "reports").glob("*.toml")):
        r = tomllib.loads(path.read_text(encoding="utf-8"))
        required = ["slug", "date", "title", "subtitle", "summary", "bottom_line", "confidence",
                    "key_findings", "scope", "findings", "steps", "caveats", "implications",
                    "methods", "repo", "ethics"]
        missing = [k for k in required if k not in r]
        if missing:
            raise DataError(f"{path.name}: missing top-level keys {missing} "
                            "(plain keys must come before [[findings]] / [[steps]])")
        levels = [r.get("confidence")] + [f.get("confidence") for f in r.get("findings", [])]
        bad = [lvl for lvl in levels if lvl not in CONFIDENCE]
        if bad:
            raise DataError(f"{path.name}: invalid confidence level(s) {bad}")
        if not _is_month(r.get("date", "")):
            raise DataError(f"{path.name}: date must be YYYY-MM")
        reports.append(r)
    return sorted(reports, key=lambda r: r["date"], reverse=True)


def confidence_badge(level: str) -> str:
    return f'<span class="confidence confidence-{level}" title="{escape(CONFIDENCE[level])}">{level.capitalize()} confidence</span>'


def report_cards(reports: list[dict]) -> str:
    def label(r: dict) -> str:
        return ('<span class="status status-ongoing">Draft</span>' if r.get("draft")
                else '<span class="status status-published">Report</span>')
    cards = "".join(
        f'<article class="card"><p class="meta">{label(r)} · {month(r["date"])}</p>'
        f'<h3><a href="/reports/{escape(r["slug"])}/">{e(r["title"])}</a></h3><p>{e(r["summary"])}</p></article>'
        for r in reports
    )
    return f'<div class="cards">{cards}</div>'


def reports_index(reports: list[dict], profile: dict) -> str:
    listing = report_cards(reports) if reports else '<p class="muted">The first report is in progress.</p>'
    body = f"""
<header class="report-header">
  <h1>Project reports</h1>
  <p class="headline">Investigations written for readers outside academia: what I found, how I found it, and how confident I am. Each report links to its code and methods.</p>
</header>
<section>{listing}</section>"""
    return page(path="/reports/", title=f"Project reports: {profile['name']}",
                description=f"Investigation reports by {profile['name']} on coordination and manipulation online.",
                body=body, profile=profile)


def report_page(r: dict, profile: dict) -> str:
    bullets = lambda items: '<ul class="bullets">' + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>"
    findings = "".join(
        f'<div class="finding"><div class="entry-head"><h3>{e(f["title"])}</h3>{confidence_badge(f["confidence"])}</div>'
        f'<p>{e(f["text"])}</p><p class="evidence"><strong>Evidence:</strong> {e(f["evidence"])}</p></div>'
        for f in r["findings"]
    )
    steps = '<ol class="steps">' + "".join(
        f'<li><strong>{e(s["title"])}.</strong> {e(s["text"])}</li>' for s in r["steps"]
    ) + "</ol>"
    legend = "".join(f"<dt>{lvl.capitalize()}</dt><dd>{escape(text)}</dd>" for lvl, text in CONFIDENCE.items())
    draft = '<p class="draft-banner">Draft: not linked from the site and hidden from search engines.</p>' if r.get("draft") else ""
    body = f"""
<article class="report">
{draft}
<header class="report-header">
  <p class="meta">Report · {month(r["date"])} · {escape(profile["name"])}</p>
  <h1>{e(r["title"])}</h1>
  <p class="headline">{e(r["subtitle"])}</p>
  <p class="report-links"><a href="{escape(r["repo"])}">Code &amp; methods on GitHub →</a> · <a href="#methods">Method summary</a></p>
</header>
<section class="bluf">
  <h2>Bottom line</h2>
  <p>{e(r["bottom_line"])}</p>
  <p>{confidence_badge(r["confidence"])}</p>
  {bullets(r["key_findings"])}
</section>
{section("Scope", f'<p>{e(r["scope"])}</p>')}
{section("What I found", findings)}
{section("How I found it", steps)}
{section("What this does and does not show", bullets(r["caveats"]))}
{section("Implications", bullets(r["implications"]))}
<section class="methods" id="methods">
  <h2>For technical readers</h2>
  <p>{e(r["methods"])}</p>
  <p><a class="button secondary" href="{escape(r["repo"])}">Code, data pipeline &amp; evaluation on GitHub</a></p>
  <p class="muted">{e(r["ethics"])}</p>
  <dl class="legend"><dt class="legend-title">Confidence levels</dt>{legend}</dl>
</section>
</article>"""
    return page(path=f"/reports/{r['slug']}/", title=f"{' '.join(r['title'].split())}: {profile['name']}",
                description=" ".join(r["summary"].split()), body=body, profile=profile, noindex=r.get("draft", False))


def contact(profile: dict) -> str:
    body = f"""
<header class="report-header">
  <h1>Contact</h1>
  <p class="headline">I am happy to talk about research, collaborations and roles in trust &amp; safety, information integrity and data science.</p>
</header>
<section>
  <p class="contact-mail"><a href="mailto:{escape(profile["email"])}">{escape(profile["email"])}</a></p>
  {links_html(profile.get("links", []), "contact")}
  <p class="muted">Based in {escape(profile["location"])}.</p>
</section>"""
    return page(path="/contact/", title=f"Contact: {profile['name']}",
                description=f"How to reach {profile['name']}.", body=body, profile=profile)


def home(cv: dict, reports: list[dict]) -> str:
    p = cv["profile"]
    intro = "".join(f"<p>{e(par)}</p>" for par in p["intro"])
    photo = (
        f'<img class="portrait" src="{escape(p["photo"])}" alt="{escape(p["photo_alt"])}" width="640" height="640">'
        if p.get("photo") else ""
    )
    body = f"""
<section class="hero">
  {photo}
  <div>
    <h1>{escape(p["name"])}</h1>
    <p class="headline">{e(p["headline_home"])}</p>
  </div>
</section>
<section class="intro">
  {intro}
</section>
{section("Highlights", project_cards(for_audience(cv["projects"], "industry")), "work")}
{section("Reports", report_cards(reports), "reports") if reports else ""}
"""
    jsonld = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": p["name"],
        "url": SITE_URL,
        "image": f"{SITE_URL}{p['photo']}" if p.get("photo") else None,
        "email": f"mailto:{p['email']}",
        "jobTitle": "Research Associate",
        "worksFor": {"@type": "Organization", "name": "Weizenbaum Institute"},
        "alumniOf": [{"@type": "CollegeOrUniversity", "name": x["institution"]} for x in cv["education"]],
        "sameAs": [l["url"] for l in p.get("links", [])],
    }
    return page(path="/", title=p["name"], description=" ".join(p["headline_home"].split()),
                body=body, profile=p, jsonld=jsonld)


def cv_industry(cv: dict) -> str:
    p, a = cv["profile"], "industry"
    pubs = cv["publications"]
    n_peer = sum(1 for x in pubs if x["status"] in {"published", "accepted"})
    n_talks = len(cv["talks"])
    featured = [x for x in pubs if x.get("featured")]
    engagement = "".join(f"<li>{e(x['title'])}: <span class='muted'>{e(x['kind'])}</span></li>" for x in cv["transfer"])
    return f"""
{section("Skills", skills(cv["skills"], cv["languages"]))}
{section("Experience", experience(for_audience(cv["experience"], a), a))}
{section("Highlights", project_list(for_audience(cv["projects"], a)))}
{section("Leadership & service", '<ul class="bullets">' + "".join(f"<li>{e(s['text'])}</li>" for s in cv["service"]) + "</ul>")}
{section("Education", education(cv["education"]))}
{section("Selected publications", f'<p class="muted">{n_peer} peer-reviewed articles · {n_talks} conference talks · <a href="#academic">full list in the academic CV</a></p>' + publications(featured))}
{section("Public engagement", f'<ul class="bullets">{engagement}</ul>')}"""


def cv_academic(cv: dict) -> str:
    p, a = cv["profile"], "academic"
    pubs = cv["publications"]
    published = [x for x in pubs if x["status"] in {"published", "accepted"}]
    progress = [x for x in pubs if x["status"] in {"submitted", "wip"}]
    exp = for_audience(cv["experience"], a)
    teaching = "".join(
        f'<div class="entry"><div class="entry-head"><h3>{e(t["title"])}</h3><span class="date">{e(t["date"])}</span></div>'
        f'<p class="muted">{e(t["details"])}</p></div>' for t in cv["teaching"]
    )
    return f"""
{section("Education", education(cv["education"]))}
{section("Experience", experience(exp, a))}
{section("Publications", publications(published, numbered=True), "publications")}
{section("Work in progress", publications(progress, numbered=True))}
{section("Conference and workshop presentations", talks(cv["talks"]), "talks")}
{section("Transfer", dated_list(cv["transfer"], "kind"))}
{section("Teaching", teaching)}
{section("Training", dated_list(cv["training"], "details"))}
{section("Academic community", '<ul class="bullets">' + "".join(f"<li>{e(s['text'])}</li>" for s in cv["service"]) + "</ul>")}
{section("Skills", skills(cv["skills"], cv["languages"]))}"""


def cv_page(cv: dict) -> str:
    p = cv["profile"]
    views = {"industry": cv_industry(cv), "academic": cv_academic(cv)}
    panels = "".join(
        f'<div class="cv-panel" id="{key}" role="tabpanel" aria-labelledby="tab-{key}">{views[key]}</div>'
        for key, _ in CV_VIEWS
    )
    body = f"""
<article class="cv">
{cv_header(p)}
{panels}
</article>
{CV_SWITCH_JS}"""
    return page(path="/cv/", title=f"{p['name']}: CV",
                description=f"CV of {p['name']}, industry and academic versions. {' '.join(p['headline_home'].split())}",
                body=body, profile=p)


def redirect(target: str) -> str:
    """A tiny page that forwards an old URL to its new place."""
    url = f"{SITE_URL}{target}"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Moved</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{url}">
<meta http-equiv="refresh" content="0; url={target}"></head>
<body><p>This page has moved to <a href="{target}">{url}</a>.</p></body></html>
"""


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------

def build(include_drafts: bool = False) -> None:
    cv = tomllib.loads(DATA.read_text(encoding="utf-8"))
    validate(cv)
    # Talks and transfer newest first, regardless of order in the data file.
    for key in ("talks", "transfer", "training"):
        cv[key].sort(key=lambda x: x["date"], reverse=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(STATIC, OUT)

    reports = load_reports()
    published = [r for r in reports if not r.get("draft")]

    pages = {
        "index.html": home(cv, published),
        "cv/index.html": cv_page(cv),
        "contact/index.html": contact(cv["profile"]),
    }
    # Old URLs that forward to their new place (not listed in the sitemap).
    redirects = {"cv/academic/index.html": redirect("/cv/#academic")}
    for r in published:
        pages[f"reports/{r['slug']}/index.html"] = report_page(r, cv["profile"])
    # The overview lists published reports; local previews also show drafts (marked "Draft").
    pages["reports/index.html"] = reports_index(reports if include_drafts else published, cv["profile"])
    # Drafts only exist in local previews, never in the deployed site.
    drafts = {
        f"reports/{r['slug']}/index.html": report_page(r, cv["profile"])
        for r in reports if r.get("draft") and include_drafts
    }

    for rel, html in {**pages, **drafts, **redirects}.items():
        target = OUT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
    for rel in drafts:
        print(f"  draft (not linked): /{rel.removesuffix('index.html')}")

    urls = "".join(f"<url><loc>{SITE_URL}/{rel.removesuffix('index.html')}</loc></url>" for rel in pages)
    (OUT / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
        encoding="utf-8",
    )
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    print(f"Built {len(pages)} pages into {OUT.relative_to(ROOT)}/")


def serve() -> None:
    import functools
    import http.server

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=OUT)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler) as httpd:
        print("Serving on http://localhost:8000 (Ctrl+C to stop)")
        httpd.serve_forever()


if __name__ == "__main__":
    try:
        build(include_drafts="--serve" in sys.argv or "--drafts" in sys.argv)
    except DataError as err:
        sys.exit(str(err))
    if "--serve" in sys.argv:
        serve()
