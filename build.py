#!/usr/bin/env python3
"""Build the Philadelphia & Pennsylvania Politics news aggregator page.

Fetches the RSS feeds in FEEDS (all verified live), merges them into one
static index.html: a combined latest river plus one section per source,
with a client-side headline search. Standard library only.
Run: python3 build.py   (writes index.html next to this script)
"""
import html
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "index.html")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) philly-pa-politics-aggregator"}

# (name, feed url, scope tag) — every feed verified live 2026-12-21
FEEDS = [
    ("Pennsylvania Capital-Star", "https://penncapital-star.com/feed/", "Pennsylvania"),
    ("Spotlight PA via WITF", "https://www.witf.org/feed/", "Pennsylvania"),
    ("PoliticsPA", "https://www.politicspa.com/feed/", "Pennsylvania"),
    ("PennLive Politics", "https://www.pennlive.com/arc/outboundfeeds/rss/category/politics/?outputType=xml", "Pennsylvania"),
    ("WHYY News", "https://whyy.org/feed/", "Philadelphia"),
    ("Billy Penn", "https://billypenn.com/feed/", "Philadelphia"),
    ("NBC10 Philadelphia — Politics", "https://www.nbcphiladelphia.com/news/politics/?rss=y", "Philadelphia"),
    ("6abc Action News", "https://6abc.com/feed/", "Philadelphia"),
    ("The Philadelphia Citizen — Politics", "https://thephiladelphiacitizen.org/category/politics/feed/", "Philadelphia"),
    ("Philadelphia Tribune — Elections", "https://www.phillytrib.com/search/?f=rss&t=article&l=25&c%5B%5D=news%2Felections", "Philadelphia"),
    ("Philadelphia Magazine — News", "https://www.phillymag.com/news/feed/", "Philadelphia"),
    ("Philadelphia Weekly", "https://philadelphiaweekly.com/feed/", "Philadelphia"),
    ("WURD Radio", "https://wurdradio.com/feed/", "Philadelphia"),
    ("PHL17", "https://phl17.com/feed/", "Philadelphia"),
    ("Philadelphia City Council", "https://phlcouncil.com/feed/", "Philadelphia — official"),
    ("Philadelphia District Attorney", "https://phillyda.org/feed/", "Philadelphia — official releases"),
    ("FBI Philadelphia Field Office", "https://www.fbi.gov/feeds/philadelphia-news/rss.xml", "Philadelphia — official releases"),
]

MAX_RIVER = 90
MAX_PER_SOURCE = 25
DESC_LEN = 240


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def clean_text(raw, limit=None):
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def fetch_items(name, url, scope):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    items = []
    for node in root.iter("item"):
        title = clean_text(node.findtext("title"))
        link = (node.findtext("link") or "").strip()
        when = parse_date(node.findtext("pubDate") or node.findtext("date"))
        desc = clean_text(node.findtext("description"), DESC_LEN)
        if title and link:
            items.append({
                "source": name, "scope": scope, "title": title,
                "link": link, "when": when, "desc": desc,
            })
    return items


def rel_time(dt, now):
    if dt is None:
        return ""
    mins = int((now - dt).total_seconds() // 60)
    if mins < 0:
        return "just now"
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    if hours < 24:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


def item_html(it, now):
    t = html.escape(it["title"])
    link = html.escape(it["link"], quote=True)
    src = html.escape(it["source"])
    scope = html.escape(it["scope"])
    when = rel_time(it["when"], now)
    stamp = f' · <time>{when}</time>' if when else ""
    desc = f'<p>{html.escape(it["desc"])}</p>' if it["desc"] else ""
    return (
        f'<article class="story" data-text="{html.escape((it["title"] + " " + it["desc"]).lower(), quote=True)}">'
        f'<h3><a href="{link}" target="_blank" rel="noopener">{t}</a></h3>'
        f'<div class="meta">{src} · {scope}{stamp}</div>{desc}</article>'
    )


def main():
    now = datetime.now(timezone.utc)
    all_items, sections, failures = [], [], []
    seen = set()
    for name, url, scope in FEEDS:
        try:
            items = fetch_items(name, url, scope)
        except Exception as exc:  # keep building with the feeds that answered
            failures.append(f"{name}: {exc.__class__.__name__}")
            continue
        items.sort(key=lambda i: i["when"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        fresh = []
        for it in items:
            if it["link"] in seen:
                continue
            seen.add(it["link"])
            fresh.append(it)
            all_items.append(it)
        body = "\n".join(item_html(it, now) for it in fresh[:MAX_PER_SOURCE])
        sections.append(
            f'<section class="source"><h2>{html.escape(name)} '
            f'<span class="scope">{html.escape(scope)}</span></h2>{body}</section>'
        )
    all_items.sort(key=lambda i: i["when"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    river = "\n".join(item_html(it, now) for it in all_items[:MAX_RIVER])
    updated = now.astimezone().strftime("%A, %B %d, %Y at %I:%M %p %Z")
    fail_note = ""
    if failures:
        fail_note = f'<p class="note">Feeds that did not answer this run: {html.escape(", ".join(failures))}. They are retried on the next refresh.</p>'
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Philadelphia &amp; Pennsylvania Politics — News Aggregator</title>
<meta name="description" content="The latest political news for Philadelphia and Pennsylvania, aggregated from the newsrooms and official sources that cover it: Pennsylvania Capital-Star, WITF, PoliticsPA, PennLive, WHYY, Billy Penn, and Philadelphia City Council. Headlines update every few hours; search the latest coverage free.">
<style>
:root {{ color-scheme: light dark; }}
body {{ font-family: Georgia, 'Times New Roman', serif; margin: 0; background: #faf8f4; color: #1c1a17; }}
@media (prefers-color-scheme: dark) {{ body {{ background: #171512; color: #ece7dd; }} a {{ color: #9ec1ff; }} }}
header {{ max-width: 860px; margin: 0 auto; padding: 28px 18px 6px; }}
h1 {{ font-size: 1.7rem; margin: 0 0 6px; }}
.sub {{ color: #6b6459; margin: 0 0 14px; }}
#q {{ width: 100%; box-sizing: border-box; padding: 10px 12px; font-size: 1rem; border: 1px solid #b9b0a1; border-radius: 8px; background: transparent; color: inherit; }}
main {{ max-width: 860px; margin: 0 auto; padding: 6px 18px 40px; }}
h2 {{ font-size: 1.15rem; border-bottom: 2px solid #c8bfa9; padding-bottom: 4px; margin-top: 30px; }}
.scope {{ font-weight: normal; font-size: .85rem; color: #6b6459; }}
.story {{ padding: 10px 0; border-bottom: 1px solid rgba(140,130,110,.25); }}
.story h3 {{ margin: 0 0 3px; font-size: 1.02rem; line-height: 1.35; }}
.story h3 a {{ text-decoration: none; color: inherit; }}
.story h3 a:hover {{ text-decoration: underline; }}
.meta {{ font-size: .8rem; color: #6b6459; margin-bottom: 3px; }}
.story p {{ margin: 0; font-size: .92rem; line-height: 1.45; }}
.note {{ font-size: .85rem; color: #6b6459; }}
footer {{ max-width: 860px; margin: 0 auto; padding: 0 18px 30px; font-size: .85rem; color: #6b6459; }}
</style>
</head>
<body>
<header>
<h1>Philadelphia &amp; Pennsylvania Politics</h1>
<p class="sub">The latest political coverage from the newsrooms and official sources that cover the city and the Commonwealth, in one river. Last updated {updated}. Headlines link to the publisher; this page adds nothing and hides nothing.</p>
<input id="q" type="search" placeholder="Search the latest headlines…" aria-label="Search headlines">
</header>
<main>
<section class="source"><h2>Latest across all sources</h2>
{river}
</section>
{''.join(sections)}
{fail_note}
</main>
<footer>Sources: Pennsylvania Capital-Star, WITF, PoliticsPA, PennLive Politics, WHYY News, Billy Penn, NBC10 Philadelphia, 6abc Action News, The Philadelphia Citizen, The Philadelphia Tribune, Philadelphia Magazine, Philadelphia Weekly, WURD Radio, PHL17, Philadelphia City Council (official), the Philadelphia District Attorney's office, and the FBI Philadelphia field office. Built from the same public feeds any reader or newsroom can subscribe to. Refreshed every few hours.</footer>
<script>
var q = document.getElementById('q');
q.addEventListener('input', function () {{
  var needle = q.value.trim().toLowerCase();
  document.querySelectorAll('.story').forEach(function (el) {{
    el.style.display = (!needle || el.getAttribute('data-text').indexOf(needle) !== -1) ? '' : 'none';
  }});
}});
</script>
</body>
</html>
"""
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built {OUT}: {len(all_items)} stories, {len(sections)} sources, failures: {failures}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
