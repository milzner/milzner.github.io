#!/usr/bin/env python3
"""Build the static site from data/cv.toml.

Standard library only (Python >= 3.11). Output goes to _site/.

    python3 build.py            # build (published content only)
    python3 build.py --pdf      # build and render both CVs to PDF (needs Chrome; path via $CHROME)
    python3 build.py --serve    # build incl. draft reports and preview on http://localhost:8000
"""

import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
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
    for i, exp in enumerate(cv.get("experience", [])):
        aud = exp.get("audience", AUDIENCES)
        if "industry" in aud and "industry" not in exp:
            errors.append(f"experience[{i}] ({exp.get('org', exp['role'])}): shown in industry CV but has no `industry` key")
    if errors:
        raise DataError("Invalid data/cv.toml:\n  " + "\n  ".join(errors))


def _is_month(value: str) -> bool:
    parts = value.split("-")
    return len(parts) == 2 and parts[0].isdigit() and len(parts[0]) == 4 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12


def for_audience(entries: list[dict], audience: str) -> list[dict]:
    return [e for e in entries if audience in e.get("audience", AUDIENCES)]


def month(value: str) -> str:
    """'2026-06' -> '06.2026'; 'present' stays."""
    if value == "present":
        return value
    y, m = value.split("-")
    return f"{m}.{y}"


def span(entry: dict) -> str:
    return f"{month(entry['start'])} – {month(entry['end'])}"


def plain(text: str) -> str:
    """Collapse the whitespace of multi-line TOML strings."""
    return " ".join(str(text).split())


def e(text: str) -> str:
    """Plain text, escaped for HTML."""
    return escape(plain(text))


def current_job(cv: dict) -> dict:
    return cv["experience"][0]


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
    classes = f"block {cls}".strip()
    return (f'<section class="{classes}"{anchor}><h2>{escape(title)}</h2>'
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
    title = f"<h3>{head}</h3>" if head else ""
    return f'<div class="entry"><span class="date">{when}</span><div>{title}{rest}</div></div>'


def mail_link(profile: dict, label: str = "") -> str:
    """A mailto link showing the address, or `label` (HTML) if given."""
    return f'<a href="mailto:{escape(profile["email"])}">{label or escape(profile["email"])}</a>'


def link_list(links: list[dict]) -> str:
    return " · ".join(f'<a href="{escape(l["url"])}">{escape(l["label"])}</a>' for l in links)


def project(p: dict) -> str:
    """Like an experience entry: short title on the left, summary on the right."""
    # Small outlined pills; one without `url` (not online yet) is a placeholder.
    pills = "".join(
        f'<a class="paper" href="{escape(l["url"])}">{escape(l["label"])}</a>' if l.get("url")
        else f'<span class="paper">{escape(l["label"])}</span>'
        for l in p.get("links", [])
    )
    links = f'<p class="links">{pills}</p>' if pills else ""
    return entry(e(p["title"]), "", f'<p>{e(p["summary"])}</p>{links}')


def project_list(projects: list[dict]) -> str:
    return f'<div class="works">{"".join(project(p) for p in projects)}</div>'


def publication(pub: dict) -> str:
    """Year on the left; title, then authors and source in grey."""
    details = f', {e(pub["details"])}' if pub.get("details") else ""
    source = [
        authors(pub["authors"]),
        f'<em>{e(pub["venue"])}</em>{details}' if pub.get("venue") else "",
        e(pub["note"]) if pub.get("note") else "",
        f'<a href="https://doi.org/{escape(pub["doi"])}">doi:{escape(pub["doi"])}</a>' if pub.get("doi") else "",
    ]
    return entry(e(pub["year"]), e(pub["title"]), f'<p class="muted">{" · ".join(x for x in source if x)}</p>')


def publications(pubs: list[dict]) -> str:
    return f'<div class="list">{"".join(publication(p) for p in pubs)}</div>'


def experience(entries: list[dict], audience: str) -> str:
    rows = []
    for x in entries:
        unit = f'<p class="muted">{e(x["unit"])}</p>' if x.get("unit") else ""
        if audience == "industry":
            body = bullets(x["industry"]) if x["industry"] else ""  # `industry = []`: title only
        else:
            body = f'<p>{e(x["academic"])}</p>' if x.get("academic") else ""
        where = ", ".join(e(x[k]) for k in ("org", "location") if x.get(k))
        head = f'{e(x["role"])} · {where}' if where else e(x["role"])
        rows.append(entry(span(x), head, unit + body))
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


def service(entries: list[dict]) -> str:
    """Role (and dates) on the left, what it involves on the right."""
    return "".join(
        entry(e(x["role"]) + (f"<br>{span(x)}" if x.get("start") else ""), "", f'<p>{e(x["text"])}</p>')
        for x in entries
    )


def dated_list(entries: list[dict], detail_key: str) -> str:
    rows = "".join(
        entry(month(x["date"]), e(x["title"]), f'<p class="muted">{e(x[detail_key])}</p>') for x in entries
    )
    return f'<div class="list">{rows}</div>'


ROLE_LABEL = {"presenting": "Presenting author", "co-author": "Co-author"}


def talks(entries: list[dict]) -> str:
    """Presentations: date on the left; title, then role, event and co-authors in grey."""
    rows = []
    for t in entries:
        with_ = f' · with {e(t["with"])}' if t.get("with") else ""
        rows.append(entry(month(t["date"]), e(t["title"]),
                          f'<p class="muted">{ROLE_LABEL[t["role"]]} · {e(t["event"])}{with_}</p>'))
    return f'<div class="list">{"".join(rows)}</div>'


def panels(entries: list[dict]) -> str:
    rows = "".join(entry(month(t["date"]), e(t["title"]), f'<p class="muted">{e(t["event"])}</p>') for t in entries)
    return f'<div class="list">{rows}</div>'


# --------------------------------------------------------------------------
# Page layout
# --------------------------------------------------------------------------

NAV = [("/cv/", "CV"), ("/reports/", "Reports"), ("/contact/", "Contact")]  # the name links home


def page(*, path: str, title: str, description: str, body: str, profile: dict,
         jsonld: dict | None = None, noindex: bool = False) -> str:
    # A nav entry is current for its own page and everything below it (/reports/x/ marks Reports).
    current = ' aria-current="page"'
    nav = "".join(
        f'<a href="{href}"{current if path.startswith(href) else ""}>{label}</a>' for href, label in NAV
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
CV_PDF = {"industry": "miriam-milzner-cv.pdf", "academic": "miriam-milzner-cv-academic.pdf"}  # in /cv/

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
    document.querySelectorAll('[data-view]').forEach(v => { v.hidden = v.dataset.view !== panel.id; });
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
    profile, job = cv["profile"], current_job(cv)
    tabs = "".join(
        f'<a role="tab" id="tab-{key}" href="#{key}" aria-controls="{key}" '
        f'aria-selected="{"true" if i == 0 else "false"}">{label}</a>'
        for i, (key, label) in enumerate(CV_VIEWS)
    )
    # One download per view; the tab script shows the one that matches the open tab.
    downloads = "".join(
        f'<a class="button" data-view="{key}" href="/cv/{CV_PDF[key]}" download{" hidden" if i else ""}>Download PDF ↓</a>'
        for i, (key, _) in enumerate(CV_VIEWS)
    )
    return f"""
<header class="page-header cv-header">
  {page_title("Curriculum Vitae", profile)}
  <p class="lede">{e(profile["headline"])}</p>
  <div class="actions no-print">
    <div class="cv-switch" role="tablist" aria-label="CV version">{tabs}</div>
    {downloads}
  </div>
  {info([("Now", f'{e(job["role"])}, {e(job["org"])}'), ("Location", escape(profile["location"])),
         ("Email", mail_link(profile)), ("Elsewhere", link_list(profile.get("links", [])))])}
</header>"""


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

CONFIDENCE = {
    "high": "Multiple independent indicators agree; alternative explanations are unlikely.",
    "moderate": "Indicators agree, but plausible alternative explanations remain.",
    "low": "Based on few or weak indicators; treat as a lead, not a conclusion.",
}


# Ben Nimmo's Breakout Scale (Brookings, 2020): how far an operation spread.
BREAKOUT = {
    1: "One platform, no breakout beyond one community",
    2: "One platform with breakout, or several platforms without",
    3: "Several platforms, several breakouts",
    4: "Breakout into mainstream media",
    5: "Amplified by high-profile figures",
    6: "Policy response or call for violence",
}
DISARM_URL = "https://github.com/DISARMFoundation/DISARMframeworks"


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
        if "attribution" in r:
            levels.append(r.get("attribution_confidence"))
        if "breakout" in r and (r["breakout"] not in BREAKOUT or "impact" not in r):
            raise DataError(f"{path.name}: breakout must be 1–6 and needs an impact text")
        if any(k not in t for t in r.get("tactics", []) for k in ("id", "tactic", "technique", "observed")):
            raise DataError(f"{path.name}: every [[tactics]] entry needs id, tactic, technique, observed")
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


def report_cards(reports: list[dict]) -> str:
    """Each report as a blue card, in the look of the notice box; the whole card is the link."""
    cards = "".join(
        f'<li><a class="report-card" href="/reports/{escape(r["slug"])}/">'
        f'<span class="date">{month(r["date"])}</span>'
        f'<strong>{e(r["title"])}</strong><span class="summary">{e(r["summary"])}</span></a></li>'
        for r in reports)
    return f'<ul class="report-cards">{cards}</ul>'


def reports_index(reports: list[dict], profile: dict) -> str:
    listing = report_cards(reports) if reports else '<p class="notice">The first report is in progress.</p>'
    body = f"""
<header class="page-header">
  {page_title("Reports", profile)}
  <p class="lede">I turn my research into short, evidence-based reports: what happened, how I found it, and how confident I am. Written for trust &amp; safety teams, journalists and policymakers.</p>
</header>
{listing}"""
    return page(path="/reports/", title=f"Project reports: {profile['name']}",
                description=f"Investigation reports by {profile['name']} on coordination and manipulation online.",
                body=body, profile=profile)


def tactics_table(tactics: list[dict]) -> str:
    rows = "".join(
        f'<tr><td class="date">{e(t["id"])}</td><td>{e(t["tactic"])}</td>'
        f'<td>{e(t["technique"])}</td><td>{e(t["observed"])}</td></tr>' for t in tactics)
    return (f'<p>Tactics and techniques mapped to the <a href="{DISARM_URL}">DISARM Red Framework</a>, '
            'the shared vocabulary for influence operations modelled on MITRE ATT&amp;CK.</p>'
            '<div class="table-wrap"><table class="index ttp"><thead><tr><th>ID</th><th>Tactic</th>'
            f'<th>Technique</th><th>Observed</th></tr></thead><tbody>{rows}</tbody></table></div>')


def breakout_scale(level: int, impact: str) -> str:
    current = ' class="current" aria-current="true"'
    steps = "".join(
        f'<li{current if n == level else ""}><span class="date">Category {n}</span>{escape(text)}</li>'
        for n, text in BREAKOUT.items())
    return f'<p>{e(impact)}</p><ol class="breakout" aria-label="Breakout Scale">{steps}</ol>'


def report_page(r: dict, profile: dict) -> str:
    findings = "".join(
        f'<div class="finding"><div class="finding-head"><h3>{e(f["title"])}</h3>{confidence_badge(f["confidence"])}</div>'
        f'<p>{e(f["text"])}</p><p class="evidence">Evidence: {e(f["evidence"])}</p></div>'
        for f in r["findings"]
    )
    steps = '<ol class="steps">' + "".join(
        f'<li><strong>{e(s["title"])}</strong><span>{e(s["text"])}</span></li>' for s in r["steps"]
    ) + "</ol>"
    # Optional threat-report sections: TTPs (DISARM), impact (Breakout Scale), attribution.
    extra = ""
    if r.get("tactics"):
        extra += section("Tactics & techniques", tactics_table(r["tactics"]))
    if "breakout" in r:
        extra += section("Impact", breakout_scale(r["breakout"], r["impact"]), "impact")
    if "attribution" in r:
        extra += section("Attribution", f'<div class="finding-head">{confidence_badge(r["attribution_confidence"])}</div>'
                                        f'<p>{e(r["attribution"])}</p>')
    facts = [("Published", month(r["date"])), ("Author", escape(profile["name"])),
             ("Overall confidence", confidence_badge(r["confidence"], ""))]
    if "breakout" in r:
        facts.append(("Breakout Scale", f'<a href="#impact">Category {r["breakout"]} of 6</a>'))
    facts.append(("Code & methods", f'<a href="{escape(r["repo"])}">GitHub →</a> · <a href="#methods">Summary</a>'))
    draft = '<p class="notice">Draft: not linked from the site and hidden from search engines.</p>' if r.get("draft") else ""
    methods = f"""<p>{e(r["methods"])}</p>
  <p><a class="button" href="{escape(r["repo"])}">Code, data pipeline &amp; evaluation on GitHub</a></p>
  <p class="muted">{e(r["ethics"])}</p>
  {confidence_legend()}"""
    body = f"""
<article class="report">
{draft}
<header class="page-header report-header">
  <p class="crumb-parent"><a href="/reports/">Reports /</a></p>
  <h1>{e(r["title"])}</h1>
  <p class="lede">{e(r["subtitle"])}</p>
  {info(facts)}
</header>
{section("Bottom line", f'<p class="bluf-text">{e(r["bottom_line"])}</p>{bullets(r["key_findings"])}', cls="bluf")}
{section("Scope", f'<p>{e(r["scope"])}</p>')}
{section("What I found", findings)}
{section("How I found it", steps)}
{extra}
{section("What this does and does not show", bullets(r["caveats"]))}
{section("Implications", bullets(r["implications"]))}
{section("For technical readers", methods, "methods")}
</article>"""
    return page(path=f"/reports/{r['slug']}/", title=f"{plain(r['title'])}: {profile['name']}",
                description=plain(r["summary"]), body=body, profile=profile, noindex=r.get("draft", False))


def contact(profile: dict) -> str:
    body = f"""
<header class="page-header">
  {page_title("Contact", profile)}
  <p class="lede">I am happy to talk about research, collaborations and roles in trust &amp; safety, information integrity and data science.</p>
</header>
<p class="contact-mail">{mail_link(profile, escape(profile["email"]) + ' <span aria-hidden="true">↗</span>')}</p>
{info([("Based in", escape(profile["location"])), ("Elsewhere", link_list(profile.get("links", []))),
       ("CV", '<a href="/cv/">Industry</a> · <a href="/cv/#academic">Academic</a>')])}"""
    return page(path="/contact/", title=f"Contact: {profile['name']}",
                description=f"How to reach {profile['name']}.", body=body, profile=profile)


def home(cv: dict) -> str:
    p = cv["profile"]
    intro = "".join(f"<p>{e(par)}</p>" for par in p["intro"])
    photo = (
        f'<img class="home-image" src="{escape(p["photo"])}" alt="{escape(p["photo_alt"])}" width="1200" height="900">'
        if p.get("photo") else '<div class="home-image" aria-hidden="true"></div>'  # keeps the space free
    )
    body = f"""
<section class="home">
  <div class="intro">
    <h1 class="visually-hidden">{escape(p["name"])}</h1>
    {intro}
    <p>I'm currently based in {escape(p["location"].split(",")[0])}. Feel free to {mail_link(p, "get in touch")}.</p>
  </div>
  {photo}
</section>
"""
    job = current_job(cv)
    jsonld = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": p["name"],
        "url": SITE_URL,
        "email": f"mailto:{p['email']}",
        "jobTitle": job["role"],
        "worksFor": {"@type": "Organization", "name": job["org"]},
        "alumniOf": [{"@type": "CollegeOrUniversity", "name": x["institution"]} for x in cv["education"]],
        "sameAs": [l["url"] for l in p.get("links", [])],
    }
    return page(path="/", title=p["name"], description=plain(p["headline"]),
                body=body, profile=p, jsonld=jsonld)


def cv_industry(cv: dict) -> str:
    a = "industry"
    pubs = cv["publications"]
    n_peer = sum(1 for x in pubs if x["status"] in {"published", "accepted"})
    n_talks = sum(1 for t in cv["talks"] if t["role"] != "chair")
    more = (f'<p class="muted more">{n_peer} peer-reviewed articles · {n_talks} conference talks · '
            '<a href="#academic">full list in the academic CV</a></p>')
    return f"""
{section("Experience", experience(for_audience(cv["experience"], a), a))}
{section("Selected projects & findings", project_list(for_audience(cv["projects"], a)) + more)}
{section("Skills", skills(for_audience(cv["skills"], a), cv["languages"]))}
{section("Education", education(for_audience(cv["education"], a)))}
{section("Leadership & service", service(for_audience(cv["service"], a)))}"""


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
{section("Education", education(for_audience(cv["education"], a)))}
{section("Positions", experience(exp, a))}
{section("Publications", publications(published), "publications")}
{section("Work in progress", publications(progress))}
{section("Conference and workshop presentations", talks([t for t in cv["talks"] if t["role"] != "chair"]), "talks")}
{section("Panels chaired", panels([t for t in cv["talks"] if t["role"] == "chair"]))}
{section("Teaching", teaching)}
{section("Training", dated_list(cv["training"], "details"))}
{section("Academic community", service(for_audience(cv["service"], a)))}
{section("Transfer", dated_list(cv["transfer"], "kind"))}
{section("Skills", skills(for_audience(cv["skills"], a), cv["languages"]))}"""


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
                description=f"CV of {p['name']}, industry and academic versions. {plain(p['headline'])}",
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


def render_pdfs() -> None:
    """Print each CV view to PDF with headless Chrome, served from _site/ so fonts and CSS load."""
    chrome = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        sys.exit("Chrome not found: set $CHROME to its executable")
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=OUT)) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        for key, _ in CV_VIEWS:
            target = OUT / "cv" / CV_PDF[key]
            subprocess.run(
                [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                 "--virtual-time-budget=5000", f"--print-to-pdf={target}",
                 f"http://127.0.0.1:{httpd.server_address[1]}/cv/#{key}"],
                check=True, capture_output=True,
            )
            if not target.exists():
                sys.exit(f"Chrome did not write {target}")
            print(f"  pdf: /cv/{CV_PDF[key]}")
        httpd.shutdown()


def serve() -> None:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=OUT)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler) as httpd:
        print("Serving on http://localhost:8000 (Ctrl+C to stop)")
        httpd.serve_forever()


if __name__ == "__main__":
    try:
        build(include_drafts="--serve" in sys.argv)
    except DataError as err:
        sys.exit(str(err))
    if "--pdf" in sys.argv:
        render_pdfs()
    if "--serve" in sys.argv:
        serve()
