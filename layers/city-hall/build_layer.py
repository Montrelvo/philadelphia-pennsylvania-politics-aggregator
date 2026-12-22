#!/usr/bin/env python3
"""Build one layer page of the Philadelphia & Pennsylvania politics aggregator.

Reads feeds.json beside this script ({"layer": name, "feeds": [{name, url, scope}]})
and writes index.html beside it: a combined river plus one section per source,
with a client-side headline search. Standard library only. This layer's data
stays in this directory and on this branch; it is not mixed with the main
aggregator or the other layers.
"""
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) philly-pa-politics-aggregator"}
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
            items.append({"source": name, "scope": scope, "title": title,
                          "link": link, "when": when, "desc": desc})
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
    with open(os.path.join(HERE, "feeds.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    layer = cfg["layer"]
    now = datetime.now(timezone.utc)
    all_items, sections, failures = [], [], []
    seen = set()
    for feed in cfg["feeds"]:
        try:
            items = fetch_items(feed["name"], feed["url"], feed["scope"])
        except Exception as exc:
            failures.append(f'{feed["name"]}: {exc.__class__.__name__}')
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
            f'<section class="source"><h2>{html.escape(feed["name"])} '
            f'<span class="scope">{html.escape(feed["scope"])}</span></h2>{body}</section>'
        )
    all_items.sort(key=lambda i: i["when"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    river = "\n".join(item_html(it, now) for it in all_items[:MAX_RIVER])
    updated = now.astimezone().strftime("%A, %B %d, %Y at %I:%M %p %Z")
    fail_note = ""
    if failures:
        fail_note = f'<p class="note">Feeds that did not answer this run: {html.escape(", ".join(failures))}. They are retried on the next refresh.</p>'
    src_names = ", ".join(f["name"] for f in cfg["feeds"])
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(layer)} — Philadelphia &amp; Pennsylvania Politics</title>
<meta name="description" content="{html.escape(layer)}: one layer of the Philadelphia &amp; Pennsylvania politics aggregator, built only from this layer's own sources: {html.escape(src_names)}.">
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
<h1>{html.escape(layer)}</h1>
<p class="sub">One layer of the Philadelphia &amp; Pennsylvania politics aggregator, kept separate from the main river and the other layers. Last updated {updated}. Headlines link to the publisher.</p>
<input id="q" type="search" placeholder="Search this layer's headlines…" aria-label="Search headlines">
</header>
<main>
<section class="source"><h2>Latest in this layer</h2>
{river}
</section>
{''.join(sections)}
{fail_note}
</main>
<footer>Layer sources: {html.escape(src_names)}. Built from the same public feeds any reader or newsroom can subscribe to.</footer>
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
    out = os.path.join(HERE, "index.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built {layer}: {len(all_items)} stories, {len(sections)} sources, failures: {failures}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
