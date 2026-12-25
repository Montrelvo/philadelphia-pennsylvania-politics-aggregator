#!/usr/bin/env python3
"""Build the Philadelphia & Pennsylvania Politics aggregator site.

One run fetches every feed in FEEDS once and writes:
- index.html — the main river: all sources, nothing separated out.
- one page per layer in LAYERS — that layer's sources only, so layer data
  never mixes with the other layers.
- needles.html — the Needle in the Haystack page: from all sources, the
  stories where power is being exercised over the public's money or the
  public's decisions, surfaced for the justification test.

Every page carries the same switcher nav. Standard library only.
Run: python3 build.py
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
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) philly-pa-politics-aggregator"}
MAX_RIVER = 90
MAX_PER_SOURCE = 25
MAX_NEEDLES = 40
DESC_LEN = 240

# (name, feed url, scope) — every feed verified live 2026-12-21/22;
# Axios Philadelphia verified and swapped into Elections 2026-12-23
# (the Tribune elections search feed went stale and kept failing).
# Chalkbeat Philadelphia verified and swapped into Money & Oversight
# 2026-12-23 (the School District feed kept dropping connections);
# its feed is Atom format, handled in fetch_items.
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
    ("Axios Philadelphia", "https://api.axios.com/feed/audience/philadelphia", "Philadelphia"),
    ("Philadelphia Magazine — News", "https://www.phillymag.com/news/feed/", "Philadelphia"),
    ("Philadelphia Weekly", "https://philadelphiaweekly.com/feed/", "Philadelphia"),
    ("WURD Radio", "https://wurdradio.com/feed/", "Philadelphia"),
    ("PHL17", "https://phl17.com/feed/", "Philadelphia"),
    ("Philadelphia City Council", "https://phlcouncil.com/feed/", "Philadelphia — official"),
    ("Philadelphia District Attorney", "https://phillyda.org/feed/", "Philadelphia — official releases"),
    ("FBI Philadelphia Field Office", "https://www.fbi.gov/feeds/philadelphia-news/rss.xml", "Philadelphia — official releases"),
    ("Philadelphia City Controller", "https://controller.phila.gov/feed/", "Philadelphia — official"),
    ("Pennsylvania Auditor General", "https://www.paauditor.gov/feed/", "Pennsylvania — official"),
    ("Chalkbeat Philadelphia", "https://www.chalkbeat.org/arc/outboundfeeds/rss/category/philadelphia/?outputType=xml", "Philadelphia"),
]

# Layer pages: (file, display name, [feed names]) — each feed in exactly one layer.
LAYERS = [
    ("official-press-releases.html", "Official & Press Releases",
     ["Philadelphia City Council", "Philadelphia District Attorney", "FBI Philadelphia Field Office"]),
    ("statehouse.html", "The Statehouse — Harrisburg",
     ["Pennsylvania Capital-Star", "Spotlight PA via WITF", "PoliticsPA", "PennLive Politics"]),
    ("city-hall.html", "City Hall — Philadelphia",
     ["WHYY News", "Billy Penn", "The Philadelphia Citizen — Politics", "Philadelphia Magazine — News",
      "Philadelphia Weekly", "WURD Radio", "6abc Action News", "PHL17"]),
    ("elections.html", "Elections",
     ["Axios Philadelphia", "NBC10 Philadelphia — Politics"]),
    ("money-and-oversight.html", "Money & Oversight",
     ["Philadelphia City Controller", "Pennsylvania Auditor General", "Chalkbeat Philadelphia"]),
]

NAV = [("index.html", "All Sources")] + [(f, n) for f, n, _ in LAYERS] + [("needles.html", "Needles")]

# Signals that a story is about power over the public's surplus or decisions.
NEEDLE_WORDS = [
    "budget", "contract", "audit", "ethics", "tax", "settlement", "grant", "funding", "funded",
    "funds", "million", "billion", "appropriation", "spending", "spends", "spent", "vote", "votes",
    "voted", "appoint", "approve", "approved", "mayor", "council", "governor", "commission",
    "authority", "septa", "controller", "auditor", "lobby", "pension", "bond", "procurement",
    "zoning", "ordinance", "legislation", "taxpayer", "salary", "lawsuit", "donor", "campaign",
    # Added 2026-12-25 from the Groundable subjects in Joseph's subject
    # keyword list (chat history audit), mapped onto this site's remit.
    # Politics, government and power:
    "election", "ballot", "lawmaker", "legislature", "redistricting", "veto", "referendum",
    # Internet research and fact checks:
    "investigation", "probe", "misinformation", "fact check",
    # Summaries and condensation (official reports and studies):
    "report", "study", "findings",
    # AI models, prompting and assistant tooling (government use of AI):
    "artificial intelligence", "chatbot",
    # Language, words and precise meanings (courts deciding what rules mean):
    "ruling", "unconstitutional",
    # Crypto, money and markets (the public's money side):
    "revenue", "deficit", "surplus", "debt", "treasury", "cryptocurrency", "bitcoin",
    # Health and psychology (public health and health funding):
    "medicaid", "hospital", "opioid", "overdose", "public health",
]
NEEDLE_STRONG = ["audit", "ethics", "contract", "settlement", "appropriation", "controller",
                 "auditor", "million", "billion", "pension", "lobby", "surplus", "deficit"]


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
    # The service route intermittently truncates feed reads
    # (IncompleteRead); retry a few times before giving up on a feed.
    import time
    last_exc = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = resp.read()
            break
        except Exception as exc:
            last_exc = exc
            if attempt < 1:
                time.sleep(2)
    else:
        raise last_exc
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
    if not items:
        # Atom feeds (Chalkbeat Philadelphia): entries instead of items,
        # link is an href attribute, dates are ISO format.
        atom = "{http://www.w3.org/2005/Atom}"
        for node in root.iter(atom + "entry"):
            title = clean_text(node.findtext(atom + "title"))
            link = ""
            for ln in node.findall(atom + "link"):
                if ln.get("rel") in (None, "alternate"):
                    link = (ln.get("href") or "").strip()
                    break
            when = parse_date(node.findtext(atom + "published")
                              or node.findtext(atom + "updated"))
            raw_desc = node.findtext(atom + "summary") or node.findtext(atom + "content") or ""
            desc = clean_text(html.unescape(raw_desc), DESC_LEN)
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


def by_date(items):
    return sorted(items, key=lambda i: i["when"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)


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


def nav_html(current):
    links = []
    for href, label in NAV:
        cls = ' class="on"' if href == current else ""
        links.append(f'<a href="{href}"{cls}>{html.escape(label)}</a>')
    return "<nav>" + " · ".join(links) + "</nav>"


STYLE = """
:root { color-scheme: light dark; }
body { font-family: Georgia, 'Times New Roman', serif; margin: 0; background: #faf8f4; color: #1c1a17; }
@media (prefers-color-scheme: dark) { body { background: #171512; color: #ece7dd; } a { color: #9ec1ff; } }
header { max-width: 860px; margin: 0 auto; padding: 28px 18px 6px; }
nav { font-size: .95rem; margin-bottom: 14px; }
nav a { margin-right: 2px; }
nav a.on { font-weight: bold; text-decoration: none; color: inherit; }
h1 { font-size: 1.7rem; margin: 0 0 6px; }
.sub { color: #6b6459; margin: 0 0 14px; }
#q { width: 100%; box-sizing: border-box; padding: 10px 12px; font-size: 1rem; border: 1px solid #b9b0a1; border-radius: 8px; background: transparent; color: inherit; }
main { max-width: 860px; margin: 0 auto; padding: 6px 18px 40px; }
h2 { font-size: 1.15rem; border-bottom: 2px solid #c8bfa9; padding-bottom: 4px; margin-top: 30px; }
.scope { font-weight: normal; font-size: .85rem; color: #6b6459; }
.story { padding: 10px 0; border-bottom: 1px solid rgba(140,130,110,.25); }
.story h3 { margin: 0 0 3px; font-size: 1.02rem; line-height: 1.35; }
.story h3 a { text-decoration: none; color: inherit; }
.story h3 a:hover { text-decoration: underline; }
.meta { font-size: .8rem; color: #6b6459; margin-bottom: 3px; }
.story p { margin: 0; font-size: .92rem; line-height: 1.45; }
.note { font-size: .85rem; color: #6b6459; }
.test { border: 1px solid #c8bfa9; border-radius: 8px; padding: 12px 16px; margin: 18px 0 4px; }
.test p { margin: 4px 0; }
footer { max-width: 860px; margin: 0 auto; padding: 0 18px 30px; font-size: .85rem; color: #6b6459; }
"""


def render(filename, title, subtitle, per_source, all_items, failures, now, extra=""):
    updated = now.astimezone().strftime("%A, %B %d, %Y at %I:%M %p %Z")
    sections = []
    for name, scope, items in per_source:
        body = "\n".join(item_html(it, now) for it in items[:MAX_PER_SOURCE])
        sections.append(
            f'<section class="source"><h2>{html.escape(name)} '
            f'<span class="scope">{html.escape(scope)}</span></h2>{body}</section>'
        )
    river = "\n".join(item_html(it, now) for it in by_date(all_items)[:MAX_RIVER])
    fail_note = ""
    if failures:
        fail_note = f'<p class="note">Feeds that did not answer this run: {html.escape(", ".join(failures))}. They are retried on the next refresh.</p>'
    src_names = ", ".join(name for name, _, _ in per_source)
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — Philadelphia &amp; Pennsylvania Politics</title>
<meta name="description" content="{html.escape(title)}: Philadelphia and Pennsylvania political coverage from {html.escape(src_names)}. Headlines link to the publisher; updated every few hours.">
<style>{STYLE}</style>
</head>
<body>
<header>
{nav_html(filename)}
<h1>{html.escape(title)}</h1>
<p class="sub">{subtitle} Last updated {updated}.</p>
<input id="q" type="search" placeholder="Search these headlines…" aria-label="Search headlines">
</header>
<main>
{extra}
<section class="source"><h2>Latest</h2>
{river}
</section>
{''.join(sections)}
{fail_note}
</main>
<footer>Sources on this page: {html.escape(src_names)}. Built from the same public feeds any reader or newsroom can subscribe to. Refreshed every few hours.</footer>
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
    with open(os.path.join(HERE, filename), "w", encoding="utf-8") as fh:
        fh.write(page)


def needle_score(it):
    title = it["title"].lower()
    desc = it["desc"].lower()
    score = 0
    for w in NEEDLE_WORDS:
        if w in title:
            score += 2
        if w in desc:
            score += 1
    strong = any(w in title for w in NEEDLE_STRONG)
    return score, strong


def main():
    now = datetime.now(timezone.utc)
    store = {}   # feed name -> (scope, [items])
    failures = []
    for name, url, scope in FEEDS:
        try:
            store[name] = (scope, by_date(fetch_items(name, url, scope)))
        except Exception as exc:
            failures.append(f"{name}: {exc.__class__.__name__}")
            store[name] = (scope, [])

    # Completeness guard: a run where most feeds failed would publish a
    # much thinner river over a fuller one. Keep the previous pages and
    # fail loudly instead; the next timer run tries again.
    if len(failures) > 6:
        print(f"held previous pages: {len(failures)} of {len(FEEDS)} feeds failed: {failures}")
        sys.exit(2)

    def dedupe(names):
        seen, out = set(), []
        for n in names:
            for it in store[n][1]:
                if it["link"] not in seen:
                    seen.add(it["link"])
                    out.append(it)
        return out

    def per_source(names):
        return [(n, store[n][0], store[n][1]) for n in names]

    all_names = [n for n, _, _ in FEEDS]
    render("index.html", "Philadelphia & Pennsylvania Politics",
           "The latest political coverage from the newsrooms and official sources that cover the city and the Commonwealth, in one river. Headlines link to the publisher; this page adds nothing and hides nothing.",
           per_source(all_names), dedupe(all_names), failures, now)
    total = len(dedupe(all_names))

    for fname, lname, members in LAYERS:
        render(fname, lname,
               f"One layer of the aggregator, kept separate: only this layer's sources, nothing mixed in from the others.",
               per_source(members), dedupe(members),
               [f for f in failures if any(m in f for m in members)], now)

    needles = []
    for it in dedupe(all_names):
        score, strong = needle_score(it)
        if strong or score >= 3:
            needles.append(it)
    needles = by_date(needles)[:MAX_NEEDLES]
    extra = """<div class="test">
<p><strong>The needle in the haystack.</strong> Nobody is born with rights; people are born with abilities. What a person does with the public's surplus — the wealth the general populace hands over to be spent on a goal — is the test of everyone who holds power.</p>
<p>So the test is three questions. <strong>Who is deciding? Whose money is it? What goal did they say it serves?</strong> A decision that cannot answer the third question plainly has not justified itself.</p>
<p>The stories below are the ones, out of everything the feeds carried, where someone is spending public money, moving public assets, or deciding for the public. The haystack is everything else. The needle is the justification — or its absence.</p>
</div>"""
    # Needles page: single river, no per-source sections.
    now2 = now
    updated = now2.astimezone().strftime("%A, %B %d, %Y at %I:%M %p %Z")
    river = "\n".join(item_html(it, now2) for it in needles)
    fail_note = ""
    if failures:
        fail_note = f'<p class="note">Feeds that did not answer this run: {html.escape(", ".join(failures))}. They are retried on the next refresh.</p>'
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Needles — Philadelphia &amp; Pennsylvania Politics</title>
<meta name="description" content="The needle in the haystack: out of all Philadelphia and Pennsylvania political coverage, the stories where someone is spending public money or deciding for the public — surfaced for the justification test. Who is deciding? Whose money is it? What goal did they say it serves?">
<style>{STYLE}</style>
</head>
<body>
<header>
{nav_html("needles.html")}
<h1>Needles</h1>
<p class="sub">The needle in the haystack, pulled from the same feeds as the rest of this site. Last updated {updated}.</p>
<input id="q" type="search" placeholder="Search the needles…" aria-label="Search headlines">
</header>
<main>
{extra}
<section class="source"><h2>Where power shows its hand</h2>
{river}
</section>
{fail_note}
</main>
<footer>Drawn from every source on this site. The filter looks for the vocabulary of public money and public decisions; the judgment is the reader's.</footer>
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
    with open(os.path.join(HERE, "needles.html"), "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"built site: {total} stories on main river, {len(needles)} needles, failures: {failures}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
