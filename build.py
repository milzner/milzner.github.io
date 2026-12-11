#!/usr/bin/env python3
"""Build the static site from data/cv.toml.

Standard library only (Python >= 3.11). Output goes to _site/.

    python3 build.py            # build (published content only)
    python3 build.py --serve    # build incl. draft reports and preview on http://localhost:8000
"""

import hashlib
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
# Changes with the stylesheet's content, so browsers fetch a new version instead of a cached one.
CSS_VERSION = hashlib.sha256((STATIC / "style.css").read_bytes()).hexdigest()[:10]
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


def bullets(items: list[str]) -> str:
    return '<ul class="bullets">' + "".join(f"<li>{e(i)}</li>" for i in items) + "</ul>"


# --------------------------------------------------------------------------
# Components
# --------------------------------------------------------------------------

def section(title: str, body: str, id_: str | None = None, cls: str = "") -> str:
    """A content block: mono label on the left, content on the right."""
    anchor = f' id="{id_}"' if id_ else ""
    return (f'<section class="block {cls}"{anchor}><h2>{escape(title)}</h2>'
            f'<div class="block-body">{body}</div></section>')


def page_title(title: str, profile: dict) -> str:
    """Page title as a path: 'Miriam Milzner / Title' (only the name in print)."""
    return (f'<h1 class="crumb"><a href="/">{escape(profile["name"])}<span class="sep"> /</span></a> '
            f'<span class="crumb-title">{escape(title)}</span></h1>')


def info(items: list[tuple[str, str]]) -> str:
    """A row of small labelled facts; values are HTML."""
    cells = "".join(f"<div><dt>{escape(k)}</dt><dd>{v}</dd></div>" for k, v in items)
    return f'<dl class="info">{cells}</dl>'


def entry(when: str, head: str, rest: str = "") -> str:
    """A dated row: date on the left, heading and details on the right."""
    return f'<div class="entry"><span class="date">{when}</span><div><h3>{head}</h3>{rest}</div></div>'


def links_html(links: list[dict], cls: str = "links") -> str:
    if not links:
        return ""
    items = "".join(f'<li><a href="{escape(l["url"])}">{escape(l["label"])}</a></li>' for l in links)
    return f'<ul class="{cls}">{items}</ul>'


def mail_link(profile: dict) -> str:
    return f'<a href="mailto:{escape(profile["email"])}">{escape(profile["email"])}</a>'


def link_list(profile: dict) -> str:
    return " · ".join(f'<a href="{escape(l["url"])}">{escape(l["label"])}</a>' for l in profile.get("links", []))


STATUS_LABEL = {"published": "Published", "accepted": "Accepted", "ongoing": "Ongoing"}


def project_meta(p: dict) -> str:
    venue = f" · {e(p['venue'])}" if p.get("venue") else ""
    return f'<span class="status status-{p["status"]}">{STATUS_LABEL[p["status"]]}</span>{venue}'


def project_list(projects: list[dict]) -> str:
    items = "".join(
        f'<article class="work"><p class="work-meta">{project_meta(p)}</p><h3>{e(p["title"])}</h3>'
        f'<p>{e(p["summary"])}{" " + e(p["findings"]) if p.get("findings") else ""}</p>'
        f'{links_html(p.get("links", []))}</article>'
        for p in projects
    )
    return f'<div class="works">{items}</div>'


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
            body = bullets(x["industry"])
        else:
            body = f'<p>{e(x["academic"])}</p>' if x.get("academic") else ""
        rows.append(entry(span(x), f'{e(x["role"])} · {e(x["org"])}, {e(x["location"])}', unit + body))
    return "".join(rows)


def education(entries: list[dict]) -> str:
    return "".join(
        entry(span(x), f'{e(x["degree"])}, {e(x["field"])}', f'<p class="muted">{e(x["institution"])}</p>')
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

NAV = [("/reports/", "Reports"), ("/cv/", "CV"), ("/contact/", "Contact")]  # the name links home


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
<link rel="stylesheet" href="/style.css?v={CSS_VERSION}">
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
  <span>© {year} {escape(profile["name"])}</span>
  <span>Set in ABC Areal · <a href="https://github.com/milzner/milzner.github.io">Source</a></span>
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


def cv_header(cv: dict) -> str:
    profile, job = cv["profile"], cv["experience"][0]  # current position
    tabs = "".join(
        f'<a role="tab" id="tab-{key}" href="#{key}" aria-controls="{key}" '
        f'aria-selected="{"true" if i == 0 else "false"}">{label}</a>'
        for i, (key, label) in enumerate(CV_VIEWS)
    )
    return f"""
<header class="page-header cv-header">
  {page_title("Curriculum Vitae", profile)}
  <p class="lede">{e(profile["headline_home"])}</p>
  <div class="actions no-print">
    <div class="cv-switch" role="tablist" aria-label="CV version">{tabs}</div>
    <button type="button" class="secondary" onclick="window.print()">Save as PDF ↓</button>
  </div>
  {info([("Now", f'{e(job["role"])}, {e(job["org"])}'), ("Location", escape(profile["location"])),
         ("Email", mail_link(profile)), ("Elsewhere", link_list(profile))])}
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


def confidence_badge(level: str, suffix: str = " confidence") -> str:
    return f'<span class="confidence confidence-{level}" title="{escape(CONFIDENCE[level])}">{level.capitalize()}{suffix}</span>'


def confidence_legend() -> str:
    pills = "".join(f"<li>{confidence_badge(lvl, '')} {escape(text)}</li>" for lvl, text in CONFIDENCE.items())
    return f'<ul class="legend" aria-label="Confidence levels">{pills}</ul>'


def report_table(reports: list[dict]) -> str:
    rows = []
    for r in reports:
        draft = ' <span class="status status-ongoing">Draft</span>' if r.get("draft") else ""
        rows.append(
            f'<tr><td><a href="/reports/{escape(r["slug"])}/">{e(r["title"])}</a>{draft}'
            f'<span class="muted">{e(r["summary"])}</span></td>'
            f'<td>{confidence_badge(r["confidence"], "")}</td><td class="date">{month(r["date"])}</td></tr>'
        )
    return ('<div class="table-wrap"><table class="index"><thead><tr><th>Report</th><th>Confidence</th>'
            f'<th>Date</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>{confidence_legend()}')


def reports_index(reports: list[dict], profile: dict) -> str:
    listing = report_table(reports) if reports else '<p class="notice">The first report is in progress.</p>'
    body = f"""
<header class="page-header">
  {page_title("Reports", profile)}
  <p class="lede">Investigations written for readers outside academia: what I found, how I found it, and how confident I am. Each report links to its code and methods.</p>
</header>
{listing}"""
    return page(path="/reports/", title=f"Project reports: {profile['name']}",
                description=f"Investigation reports by {profile['name']} on coordination and manipulation online.",
                body=body, profile=profile)


def report_page(r: dict, profile: dict) -> str:
    findings = "".join(
        f'<div class="finding"><div class="finding-head"><h3>{e(f["title"])}</h3>{confidence_badge(f["confidence"])}</div>'
        f'<p>{e(f["text"])}</p><p class="evidence">Evidence: {e(f["evidence"])}</p></div>'
        for f in r["findings"]
    )
    steps = '<ol class="steps">' + "".join(
        f'<li><strong>{e(s["title"])}</strong><span>{e(s["text"])}</span></li>' for s in r["steps"]
    ) + "</ol>"
    draft = '<p class="notice">Draft: not linked from the site and hidden from search engines.</p>' if r.get("draft") else ""
    methods = f"""<p>{e(r["methods"])}</p>
  <p><a class="button secondary" href="{escape(r["repo"])}">Code, data pipeline &amp; evaluation on GitHub</a></p>
  <p class="muted">{e(r["ethics"])}</p>
  {confidence_legend()}"""
    body = f"""
<article class="report">
{draft}
<header class="page-header report-header">
  <p class="crumb-parent"><a href="/reports/">Reports /</a></p>
  <h1>{e(r["title"])}</h1>
  <p class="lede">{e(r["subtitle"])}</p>
  {info([("Published", month(r["date"])), ("Author", escape(profile["name"])),
         ("Overall confidence", confidence_badge(r["confidence"], "")),
         ("Code & methods", f'<a href="{escape(r["repo"])}">GitHub →</a> · <a href="#methods">Summary</a>')])}
</header>
<section class="block bluf">
  <h2>Bottom line</h2>
  <div class="block-body">
    <p class="bluf-text">{e(r["bottom_line"])}</p>
    {bullets(r["key_findings"])}
  </div>
</section>
{section("Scope", f'<p>{e(r["scope"])}</p>')}
{section("What I found", findings)}
{section("How I found it", steps)}
{section("What this does and does not show", bullets(r["caveats"]))}
{section("Implications", bullets(r["implications"]))}
{section("For technical readers", methods, "methods")}
</article>"""
    return page(path=f"/reports/{r['slug']}/", title=f"{' '.join(r['title'].split())}: {profile['name']}",
                description=" ".join(r["summary"].split()), body=body, profile=profile, noindex=r.get("draft", False))


def contact(profile: dict) -> str:
    body = f"""
<header class="page-header">
  {page_title("Contact", profile)}
  <p class="lede">I am happy to talk about research, collaborations and roles in trust &amp; safety, information integrity and data science.</p>
</header>
<p class="contact-mail"><a href="mailto:{escape(profile["email"])}">{escape(profile["email"])} <span aria-hidden="true">↗</span></a></p>
{info([("Based in", escape(profile["location"])), ("Elsewhere", link_list(profile)),
       ("CV", '<a href="/cv/">Industry</a> · <a href="/cv/#academic">Academic</a>')])}"""
    return page(path="/contact/", title=f"Contact: {profile['name']}",
                description=f"How to reach {profile['name']}.", body=body, profile=profile)


def home(cv: dict) -> str:
    p = cv["profile"]
    intro = "".join(f"<p>{e(par)}</p>" for par in p["intro"])
    headline = e(p["headline_home"])
    if p.get("highlight"):
        mark = e(p["highlight"])
        if mark not in headline:
            raise DataError(f"profile.highlight {p['highlight']!r} does not occur in headline_home")
        headline = headline.replace(mark, f"<mark>{mark}</mark>", 1)
    photo = (
        f'<img class="portrait" src="{escape(p["photo"])}" alt="{escape(p["photo_alt"])}" width="640" height="640">'
        if p.get("photo") else ""
    )
    body = f"""
<section class="home">
  <div class="intro">
    <h1 class="visually-hidden">{escape(p["name"])}</h1>
    <p>{escape(p["name"])} is a {headline}.</p>
    {intro}
    <p class="actions">
      <a class="button accent" href="/cv/">Read the CV</a>
      <a class="button secondary" href="/reports/">Reports</a>
      <a class="button secondary" href="/contact/">Get in touch</a>
    </p>
  </div>
  {photo}
</section>
"""
    job = cv["experience"][0]  # current position
    jsonld = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": p["name"],
        "url": SITE_URL,
        "image": f"{SITE_URL}{p['photo']}" if p.get("photo") else None,
        "email": f"mailto:{p['email']}",
        "jobTitle": job["role"],
        "worksFor": {"@type": "Organization", "name": job["org"]},
        "alumniOf": [{"@type": "CollegeOrUniversity", "name": x["institution"]} for x in cv["education"]],
        "sameAs": [l["url"] for l in p.get("links", [])],
    }
    return page(path="/", title=p["name"], description=" ".join(p["headline_home"].split()),
                body=body, profile=p, jsonld=jsonld)


def cv_industry(cv: dict) -> str:
    a = "industry"
    pubs = cv["publications"]
    n_peer = sum(1 for x in pubs if x["status"] in {"published", "accepted"})
    n_talks = len(cv["talks"])
    featured = [x for x in pubs if x.get("featured")]
    engagement = "".join(f"<li>{e(x['title'])}: <span class='muted'>{e(x['kind'])}</span></li>" for x in cv["transfer"])
    return f"""
{section("Skills", skills(cv["skills"], cv["languages"]))}
{section("Experience", experience(for_audience(cv["experience"], a), a))}
{section("Highlights", project_list(for_audience(cv["projects"], a)))}
{section("Leadership & service", bullets([s["text"] for s in cv["service"]]))}
{section("Education", education(cv["education"]))}
{section("Selected publications", f'<p class="muted">{n_peer} peer-reviewed articles · {n_talks} conference talks · <a href="#academic">full list in the academic CV</a></p>' + publications(featured))}
{section("Public engagement", f'<ul class="bullets">{engagement}</ul>')}"""


def cv_academic(cv: dict) -> str:
    a = "academic"
    pubs = cv["publications"]
    published = [x for x in pubs if x["status"] in {"published", "accepted"}]
    progress = [x for x in pubs if x["status"] in {"submitted", "wip"}]
    exp = for_audience(cv["experience"], a)
    teaching = "".join(
        entry(e(t["date"]), e(t["title"]), f'<p class="muted">{e(t["details"])}</p>') for t in cv["teaching"]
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
{section("Academic community", bullets([s["text"] for s in cv["service"]]))}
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
{cv_header(cv)}
{panels}
</article>
{CV_SWITCH_JS}"""
    return page(path="/cv/", title=f"{p['name']}: CV",
                description=f"CV of {p['name']}, industry and academic versions. {' '.join(p['headline_home'].split())}",
                body=body, profile=p)


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------

def build(include_drafts: bool = False) -> None:
    cv = tomllib.loads(DATA.read_text(encoding="utf-8"))
    validate(cv)
    # Talks, transfer and training newest first, regardless of order in the data file.
    for key in ("talks", "transfer", "training"):
        cv[key].sort(key=lambda x: x["date"], reverse=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(STATIC, OUT)

    reports = load_reports()
    published = [r for r in reports if not r.get("draft")]

    pages = {
        "index.html": home(cv),
        "cv/index.html": cv_page(cv),
        "contact/index.html": contact(cv["profile"]),
    }
    for r in published:
        pages[f"reports/{r['slug']}/index.html"] = report_page(r, cv["profile"])
    # The overview lists published reports; local previews also show drafts (marked "Draft").
    pages["reports/index.html"] = reports_index(reports if include_drafts else published, cv["profile"])
    # Drafts only exist in local previews, never in the deployed site.
    drafts = {
        f"reports/{r['slug']}/index.html": report_page(r, cv["profile"])
        for r in reports if r.get("draft") and include_drafts
    }

    for rel, html in {**pages, **drafts}.items():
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
        build(include_drafts="--serve" in sys.argv)
    except DataError as err:
        sys.exit(str(err))
    if "--serve" in sys.argv:
        serve()
