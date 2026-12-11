"""Build the News Hub showcase: hub page, a page per channel, a page per post, sitemap.

Posts come from the channels' public web preview (https://t.me/s/<channel>), so the
build needs no keys and no access to the bot's server. New posts are merged into
data/posts.json, which keeps an archive of up to KEEP posts per channel; every page
is rebuilt from that file. Standard library only (runs in GitHub Actions).

    python build.py            # fetch new posts and rebuild
    python build.py --offline  # rebuild from data/posts.json only
    python build.py --backfill 5  # also fetch 5 older preview pages per channel
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "posts.json"
VERIFY = ROOT / "verify.json"
BASE = "https://stasiv36-collab.github.io/newshub/"
FOLDER = "https://t.me/addlist/ehNrG6b5dYVhZmYy"
HUB = "JinoMedia"
CONTACT = "Jinonews"
KEEP = 300          # archived posts per channel
PER_PAGE = 30       # posts per channel feed page
LATEST = 12         # posts on the hub page
UA = "Mozilla/5.0 (compatible; NewsHubShowcase/1.0)"

CHANNELS = [
    {
        "username": "uspolitics_news", "slug": "us-politics", "img": "us_politics.png",
        "name": "US Politics News",
        "short": "The White House, Congress and elections — the moment they break.",
        "title": "US Politics News — Trump, White House, Congress, Elections",
        "desc": "Breaking US politics news 24/7: Trump, the White House, Congress, the Senate "
                "and elections. Latest stories updated every hour, free on Telegram.",
        "intro": "Breaking US politics news around the clock: Trump, the White House, Congress, "
                 "the Senate and elections. Fast updates on Republicans, Democrats and "
                 "Washington — what happened and why it matters.",
        "about": "US politics, Trump, the White House, Congress and elections",
    },
    {
        "username": "cryptostock_news", "slug": "crypto-stocks", "img": "crypto_stocks.png",
        "name": "Crypto & Stock Market News",
        "short": "Bitcoin, altcoins and Wall Street moves, in real time.",
        "title": "Crypto & Stock Market News — Bitcoin, Ethereum, Wall Street",
        "desc": "Crypto and stock market news in real time: Bitcoin, Ethereum, altcoins, "
                "Wall Street, Nasdaq, ETFs and the Fed. Latest market stories every hour.",
        "intro": "Crypto and stock market news in real time: Bitcoin, Ethereum, altcoins, Wall "
                 "Street, NYSE and Nasdaq. Price moves, ETF and Fed news — read the market first.",
        "about": "Bitcoin, crypto, stocks and markets",
    },
    {
        "username": "ai_and_tech_news_daily", "slug": "ai-tech", "img": "ai_tech.png",
        "name": "AI & Tech News",
        "short": "AI breakthroughs, gadgets and big tech — every day.",
        "title": "AI & Tech News — ChatGPT, OpenAI, Nvidia, Apple, Google",
        "desc": "AI and tech news every day: ChatGPT, OpenAI, Claude, Nvidia, Apple, Google "
                "and Elon Musk. New AI tools, gadgets, startups and cybersecurity.",
        "intro": "AI and tech news every day: ChatGPT, OpenAI, Claude, Nvidia, Apple, Google and "
                 "Elon Musk. New AI tools, gadgets, startups and cybersecurity — the future of "
                 "tech, fast.",
        "about": "AI, gadgets, startups and big tech",
    },
    {
        "username": "sports_news_daily", "slug": "sports", "img": "sports.png",
        "name": "Sports News",
        "short": "Transfers, Premier League, UFC and fight-night results.",
        "title": "Sports News — Football Transfers, Premier League, UFC, Boxing",
        "desc": "Football and fight news: transfers, Premier League, Champions League, UFC, "
                "MMA and boxing. Match results and fight-night highlights every day.",
        "intro": "Football and fight news: transfers, Premier League, Champions League, UFC, MMA "
                 "and boxing. Breaking transfer news, match results and fight-night highlights "
                 "every day.",
        "about": "football, transfers, UFC and boxing",
    },
    {
        "username": "ukpolitics_news", "slug": "uk-politics", "img": "uk_politics.png",
        "name": "UK Politics News",
        "short": "Westminster's biggest stories, fast and clear.",
        "title": "UK Politics News — Westminster, Parliament, Labour, Reform UK",
        "desc": "UK politics news: Westminster, Parliament, the Prime Minister, Labour, the "
                "Conservatives and Reform UK. Breaking Britain news, updated every hour.",
        "intro": "UK politics news: Westminster, Parliament, the Prime Minister, Labour, the "
                 "Conservatives and Reform UK. Breaking Britain news, elections and debates — "
                 "fast and clear.",
        "about": "UK politics, Westminster and Britain",
    },
    {
        "username": "russianews_en", "slug": "russia", "img": "russia.png",
        "name": "Russia News",
        "short": "The Kremlin, Moscow and the economy, translated into clear English.",
        "title": "Russia News in English — Kremlin, Moscow, Economy, Ruble",
        "desc": "Russia news in English: the Kremlin, Putin, Moscow, the economy, the ruble "
                "and world affairs. Top stories from Russian newsrooms, translated daily.",
        "intro": "Russia news in English: the Kremlin, Putin, Moscow, the economy, the ruble and "
                 "world affairs. Top stories from leading Russian newsrooms, translated "
                 "faithfully every day.",
        "about": "Russia, the Kremlin and world affairs",
    },
]
BY_USER = {c["username"]: c for c in CHANNELS}


# ---------------------------------------------------------------- fetching / parsing

def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


EMOJI = re.compile(r'<i class="emoji"[^>]*>(?:<b>)?(.*?)(?:</b>)?</i>', re.S)
TAG = re.compile(r"<[^>]+>")
LEAD = re.compile(r"^[^\w\"'“‘(£$€]+")  # leading emoji and bullets
DIGEST = re.compile(r"^top \d+ (stories|news)\b", re.I)
CYRILLIC = re.compile(r"[Ѐ-ӿ]")
FOLLOW = re.compile(r"^\W*(follow|join|subscribe)\b.*@\w+", re.I)


def html_to_lines(fragment: str) -> list[str]:
    text = EMOJI.sub(r"\1", fragment)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = TAG.sub("", text)
    lines = [html.unescape(x).strip() for x in text.split("\n")]
    return [x for x in lines if x]


def parse_preview(page: str, username: str) -> list[dict]:
    """Posts of one t.me/s page: id, date, headline, body lines."""
    posts = []
    for chunk in page.split('data-post="')[1:]:
        m = re.match(r"([^/\"]+)/(\d+)\"", chunk)
        if not m or m.group(1).lower() != username.lower():
            continue
        tm = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        dt = re.search(r'<time datetime="([^"]+)"', chunk)
        if not tm or not dt:
            continue
        lines = [x for x in html_to_lines(tm.group(1)) if not FOLLOW.match(x)]
        if not lines:
            continue
        headline = LEAD.sub("", lines[0]).strip(" *")
        body = lines[1:]
        if len(headline) < 15 or "t.me/" in " ".join(lines) or DIGEST.match(headline):
            continue  # polls, digests, service posts
        if len(CYRILLIC.findall(headline)) > len(headline) // 3:
            continue  # untranslated post in an English channel
        posts.append({
            "id": int(m.group(2)), "date": dt.group(1), "headline": headline[:300],
            "body": [b[:1200] for b in body[:12]],
        })
    return posts


def first_id(page: str) -> int | None:
    ids = [int(x) for x in re.findall(r'data-post="[^/"]+/(\d+)"', page)]
    return min(ids) if ids else None


def collect(username: str, pages: int) -> list[dict]:
    url = f"https://t.me/s/{username}"
    found: list[dict] = []
    for _ in range(pages):
        page = fetch(url)
        found += parse_preview(page, username)
        oldest = first_id(page)
        if not oldest or oldest <= 1:
            break
        url = f"https://t.me/s/{username}?before={oldest}"
        time.sleep(1.5)
    return found


def load() -> dict:
    if not DATA.exists():
        return {}
    archive = json.loads(DATA.read_text(encoding="utf-8"))
    for user, posts in archive.items():
        for p in posts:
            p["headline"] = LEAD.sub("", p["headline"]).strip(" *")
        archive[user] = [p for p in posts if not DIGEST.match(p["headline"])
                         and len(CYRILLIC.findall(p["headline"])) <= len(p["headline"]) // 3]
    return archive


def merge(archive: dict, username: str, fresh: list[dict]) -> int:
    known = {p["id"]: p for p in archive.get(username, [])}
    added = sum(1 for p in fresh if p["id"] not in known)
    for p in fresh:
        known[p["id"]] = p  # edited posts replace the old text
    archive[username] = sorted(known.values(), key=lambda p: p["id"], reverse=True)[:KEEP]
    return added


# ---------------------------------------------------------------- rendering

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def fmt_date(iso: str) -> str:
    d = datetime.fromisoformat(iso).astimezone(timezone.utc)
    return d.strftime("%d %b %Y, %H:%M UTC")


def snippet(post: dict, limit: int = 220) -> str:
    text = " ".join(post["body"])
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def verify_meta() -> str:
    if not VERIFY.exists():
        return ""
    codes = json.loads(VERIFY.read_text(encoding="utf-8"))
    out = []
    if codes.get("google"):
        out.append(f'<meta name="google-site-verification" content="{esc(codes["google"])}">')
    if codes.get("yandex"):
        out.append(f'<meta name="yandex-verification" content="{esc(codes["yandex"])}">')
    return "\n".join(out)


CSS = """
:root{--ink:#101828;--blue:#2563eb;--text:#f8fafc;--muted:#c7d2fe;--card:rgba(255,255,255,.07);--line:rgba(255,255,255,.14)}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;min-height:100vh;font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;color:var(--text);background:linear-gradient(135deg,var(--ink) 0%,#1e3a8a 55%,var(--blue) 100%) fixed;line-height:1.5}
main{max-width:960px;margin:0 auto;padding:36px 20px 32px}
a{color:#fff}
.top{display:flex;align-items:center;gap:10px;margin-bottom:22px;font-weight:800;letter-spacing:.03em;text-decoration:none}
.top img{width:36px;height:36px;border-radius:10px}
header.hero{text-align:center;margin-bottom:30px}
.logo{width:88px;height:88px;border-radius:22px;box-shadow:0 10px 30px rgba(0,0,0,.35)}
h1{margin:14px 0 6px;font-size:clamp(1.9rem,6vw,3.2rem);letter-spacing:.01em;font-weight:800;line-height:1.15}
h2.section{margin:34px 0 12px;font-size:1.25rem}
.tagline{margin:0 auto;max-width:38rem;color:var(--muted);font-size:1.06rem}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(280px,1fr))}
.card{display:flex;gap:14px;align-items:center;padding:14px;border-radius:18px;background:var(--card);border:1px solid var(--line)}
.card img{width:72px;height:72px;border-radius:16px;flex:none}
.card .body{min-width:0;flex:1}
.card h2,.card h3{margin:0;font-size:1.05rem}
.card h2 a,.card h3 a{text-decoration:none}
.card p{margin:3px 0 10px;color:var(--muted);font-size:.92rem}
.btn{display:inline-block;padding:7px 14px;border-radius:999px;background:#fff;color:var(--ink);font-weight:700;font-size:.9rem;text-decoration:none;white-space:nowrap}
.btn:hover,.btn:focus-visible{background:#dbeafe}
.btn:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
.btn.alt{background:transparent;color:#fff;border:1px solid var(--line)}
.btn.alt:hover{background:rgba(255,255,255,.1)}
.hub{margin-top:22px;background:rgba(255,255,255,.12)}
.hub .btn{background:var(--blue);color:#fff}
.feed{list-style:none;margin:0;padding:0;display:grid;gap:12px}
.feed li{padding:14px 16px;border-radius:16px;background:var(--card);border:1px solid var(--line)}
.feed h3{margin:0 0 4px;font-size:1.02rem;line-height:1.35}
.feed h3 a{text-decoration:none}.feed h3 a:hover{text-decoration:underline}
.feed p{margin:0 0 6px;color:var(--muted);font-size:.93rem}
.meta{font-size:.82rem;color:#a5b4fc}
.meta a{color:#a5b4fc}
.chan{display:flex;gap:16px;align-items:center;margin-bottom:8px}
.chan img{width:84px;height:84px;border-radius:20px;flex:none}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0 4px}
article.post{padding:22px;border-radius:20px;background:var(--card);border:1px solid var(--line)}
article.post h1{font-size:clamp(1.5rem,4.5vw,2.2rem)}
article.post p{font-size:1.05rem}
.pager{display:flex;justify-content:space-between;margin-top:18px}
footer{margin-top:30px;text-align:center;color:var(--muted);font-size:.95rem}
footer a{font-weight:700}
@media (max-width:420px){main{padding-top:24px}.card img{width:60px;height:60px}.chan img{width:64px;height:64px}}
"""


def page(*, path: str, title: str, desc: str, body: str, og_image: str = "img/og.png",
         og_type: str = "website", jsonld: list[dict] | None = None, depth: int = 0) -> str:
    """Full HTML document. `path` is relative to BASE ('' for the hub)."""
    up = "../" * depth
    url = BASE + path
    ld = "".join(
        f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False).replace("<", "\\u003c")}</script>\n'
        for x in (jsonld or []))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="theme-color" content="#101828">
<meta name="referrer" content="strict-origin-when-cross-origin">
{verify_meta()}
<link rel="canonical" href="{esc(url)}">
<link rel="icon" href="{up}favicon.ico" sizes="any">
<link rel="icon" type="image/png" href="{up}img/favicon-32.png" sizes="32x32">
<link rel="apple-touch-icon" href="{up}img/apple-touch-icon.png">
<link rel="alternate" type="application/rss+xml" title="News Hub" href="{BASE}feed.xml">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="News Hub">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{BASE}{og_image}">
<meta name="twitter:card" content="{'summary_large_image' if og_image == 'img/og.png' else 'summary'}">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{BASE}{og_image}">
{ld}<link rel="stylesheet" href="{up}style.css">
</head>
<body>
<main>
{body}
<footer>
  <p>Questions and advertising: <a href="https://t.me/{CONTACT}" rel="noopener">@{CONTACT}</a>
  · <a href="{FOLDER}" rel="noopener">All news channels in one tap</a></p>
</footer>
</main>
</body>
</html>
"""


ORG = {
    "@context": "https://schema.org", "@type": "NewsMediaOrganization", "name": "News Hub",
    "url": BASE, "logo": BASE + "img/logo.png",
    "sameAs": [f"https://t.me/{c['username']}" for c in CHANNELS] + [f"https://t.me/{HUB}"],
}


def topbar(up: str) -> str:
    return (f'<a class="top" href="{up or "./"}"><img src="{up}img/logo.png" alt="" '
            f'width="36" height="36">NEWS HUB</a>')


def post_path(ch: dict, post: dict) -> str:
    return f"{ch['slug']}/{post['id']}.html"


def feed_items(items: list[tuple[dict, dict]], up: str) -> str:
    rows = []
    for ch, p in items:
        rows.append(
            f'<li><h3><a href="{up}{post_path(ch, p)}">{esc(p["headline"])}</a></h3>'
            f'<p>{esc(snippet(p))}</p>'
            f'<div class="meta"><time datetime="{esc(p["date"])}">{fmt_date(p["date"])}</time>'
            f' · <a href="{up}{ch["slug"]}/">{esc(ch["name"])}</a>'
            f' · <a href="https://t.me/{ch["username"]}/{p["id"]}" rel="noopener">Telegram</a>'
            f'</div></li>')
    return '<ul class="feed">' + "".join(rows) + "</ul>"


def channel_card(ch: dict, tag: str = "h2") -> str:
    return (f'<article class="card"><img src="img/{ch["img"]}" alt="" width="72" height="72">'
            f'<div class="body"><{tag}><a href="{ch["slug"]}/">{esc(ch["name"])}</a></{tag}>'
            f'<p>{esc(ch["short"])}</p>'
            f'<a class="btn" href="https://t.me/{ch["username"]}" rel="noopener">Open in Telegram</a>'
            f'</div></article>')


def build_hub(archive: dict) -> str:
    latest = sorted(((BY_USER[u], p) for u, ps in archive.items() if u in BY_USER for p in ps),
                    key=lambda x: x[1]["date"], reverse=True)[:LATEST]
    cards = "\n".join(channel_card(c) for c in CHANNELS)
    news = (f'<h2 class="section">Latest news</h2>{feed_items(latest, "")}' if latest else "")
    body = f"""<header class="hero">
  <img class="logo" src="img/logo.png" alt="" width="88" height="88">
  <h1>NEWS HUB</h1>
  <p class="tagline">Breaking news, fast. Pick your topics and follow them on Telegram — US &amp; UK politics, Russia, crypto, AI and sports.</p>
</header>
<section class="grid" aria-label="Channels">
{cards}
</section>
<article class="card hub"><img src="img/hub.png" alt="" width="72" height="72"><div class="body">
<h2>Jino Media — all our channels</h2><p>Every News Hub channel in one place. Join in one tap.</p>
<a class="btn" href="https://t.me/{HUB}" rel="noopener">Open in Telegram</a></div></article>
<section aria-labelledby="field-notes">
  <h2 class="section" id="field-notes">News Hub Field Notes</h2>
  <ul>
    <li><a href="field-notes/sol-vs-astra.html">GPT-6.2 Sol vs. Astra cost calculator</a></li>
    <li><a href="field-notes/nfl-week-14.html">NFL Week 14 playoff scenario checker</a></li>
  </ul>
</section>
{news}"""
    site = {"@context": "https://schema.org", "@type": "WebSite", "name": "News Hub", "url": BASE}
    return page(path="", title="News Hub — Breaking News on Telegram",
                desc="Breaking news, fast: US and UK politics, Russia, crypto and stocks, AI and "
                     "tech, sports. Pick a News Hub channel and follow it on Telegram.",
                body=body, jsonld=[ORG, site])


def build_channel(ch: dict, posts: list[dict], n: int, pages: int) -> str:
    chunk = posts[(n - 1) * PER_PAGE: n * PER_PAGE]
    depth = 1 if n == 1 else 3
    up = "../" * depth
    path = f"{ch['slug']}/" if n == 1 else f"{ch['slug']}/page/{n}/"
    title = ch["title"] + (" | News Hub" if n == 1 else f" — page {n} | News Hub")
    prev_link = ("" if n == 1 else
                 f'<a class="btn alt" href="{up}{ch["slug"]}/'
                 f'{"" if n == 2 else f"page/{n - 1}/"}">← Newer</a>')
    next_link = ("" if n >= pages else
                 f'<a class="btn alt" href="{up}{ch["slug"]}/page/{n + 1}/">Older →</a>')
    items = feed_items([(ch, p) for p in chunk], up)
    body = f"""{topbar(up)}
<header>
  <div class="chan"><img src="{up}img/{ch['img']}" alt="" width="84" height="84">
  <div><h1>{esc(ch['name'])}</h1></div></div>
  <p class="tagline" style="margin:0">{esc(ch['intro'])}</p>
  <div class="actions">
    <a class="btn" href="https://t.me/{ch['username']}" rel="noopener">Join @{ch['username']} on Telegram</a>
    <a class="btn alt" href="{FOLDER}" rel="noopener">All News Hub channels in one folder</a>
  </div>
</header>
<h2 class="section">Latest {esc(ch['name'])}</h2>
{items if chunk else '<p class="tagline">New stories appear here every hour.</p>'}
<div class="pager"><span>{prev_link}</span><span>{next_link}</span></div>"""
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "News Hub", "item": BASE},
        {"@type": "ListItem", "position": 2, "name": ch["name"], "item": BASE + ch["slug"] + "/"}]}
    return page(path=path, title=title, desc=ch["desc"], body=body, depth=depth,
                og_image=f"img/{ch['img']}", jsonld=[crumbs])


def build_post(ch: dict, p: dict) -> str:
    up = "../"
    url = BASE + post_path(ch, p)
    tg = f"https://t.me/{ch['username']}/{p['id']}"
    paras = "".join(f"<p>{esc(x)}</p>" for x in p["body"])
    body = f"""{topbar(up)}
<article class="post">
  <div class="meta"><a href="{up}{ch['slug']}/">{esc(ch['name'])}</a> ·
  <time datetime="{esc(p['date'])}">{fmt_date(p['date'])}</time></div>
  <h1>{esc(p['headline'])}</h1>
  {paras}
  <div class="actions">
    <a class="btn" href="{tg}" rel="noopener">Read in Telegram</a>
    <a class="btn alt" href="https://t.me/{ch['username']}" rel="noopener">Join @{ch['username']}</a>
  </div>
</article>
<p class="meta" style="margin-top:14px">More {esc(ch['about'])} news: <a href="{up}{ch['slug']}/">{esc(ch['name'])}</a></p>"""
    desc = snippet(p, 155) or p["headline"]
    article = {
        "@context": "https://schema.org", "@type": "NewsArticle", "headline": p["headline"][:110],
        "datePublished": p["date"], "dateModified": p["date"], "mainEntityOfPage": url,
        "url": url, "image": [BASE + "img/" + ch["img"]], "articleSection": ch["name"],
        "author": {"@type": "Organization", "name": "News Hub", "url": BASE},
        "publisher": {"@type": "Organization", "name": "News Hub",
                      "logo": {"@type": "ImageObject", "url": BASE + "img/logo.png"}},
        "isBasedOn": tg,
    }
    return page(path=post_path(ch, p), title=f"{p['headline'][:90]} | {ch['name']}", desc=desc,
                body=body, depth=1, og_type="article", og_image=f"img/{ch['img']}",
                jsonld=[article])


def build_sitemap(archive: dict) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    urls = [(BASE, now, "hourly")]
    for ch in CHANNELS:
        posts = archive.get(ch["username"], [])
        urls.append((BASE + ch["slug"] + "/", posts[0]["date"] if posts else now, "hourly"))
        urls += [(BASE + post_path(ch, p), p["date"], "never") for p in posts]
    rows = "".join(f"<url><loc>{esc(u)}</loc><lastmod>{esc(d)}</lastmod>"
                   f"<changefreq>{f}</changefreq></url>\n" for u, d, f in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + "</urlset>\n")


def build_rss(archive: dict) -> str:
    latest = sorted(((BY_USER[u], p) for u, ps in archive.items() if u in BY_USER for p in ps),
                    key=lambda x: x[1]["date"], reverse=True)[:50]
    items = "".join(
        f"<item><title>{esc(p['headline'])}</title><link>{BASE}{post_path(ch, p)}</link>"
        f"<guid>{BASE}{post_path(ch, p)}</guid><category>{esc(ch['name'])}</category>"
        f"<pubDate>{datetime.fromisoformat(p['date']).strftime('%a, %d %b %Y %H:%M:%S %z')}</pubDate>"
        f"<description>{esc(snippet(p, 400))}</description></item>\n" for ch, p in latest)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            f"<title>News Hub</title><link>{BASE}</link>"
            "<description>Breaking news: US and UK politics, Russia, crypto, AI and sports."
            f"</description><language>en</language>\n{items}</channel></rss>\n")


def write(rel: str, text: str) -> None:
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def render(archive: dict) -> int:
    for ch in CHANNELS:
        old = ROOT / ch["slug"]
        if old.exists():  # posts that fell out of the archive disappear too
            for f in sorted(old.rglob("*"), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
    write("style.css", CSS.lstrip())
    write("index.html", build_hub(archive))
    count = 0
    for ch in CHANNELS:
        posts = archive.get(ch["username"], [])
        pages = max(1, -(-len(posts) // PER_PAGE))
        for n in range(1, pages + 1):
            rel = f"{ch['slug']}/index.html" if n == 1 else f"{ch['slug']}/page/{n}/index.html"
            write(rel, build_channel(ch, posts, n, pages))
        for p in posts:
            write(post_path(ch, p), build_post(ch, p))
            count += 1
    write("sitemap.xml", build_sitemap(archive))
    write("feed.xml", build_rss(archive))
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n")
    return count


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--backfill", type=int, default=0, help="extra older preview pages")
    args = ap.parse_args()
    archive = load()
    if not args.offline:
        for ch in CHANNELS:
            try:
                fresh = collect(ch["username"], 3 + args.backfill)
            except Exception as exc:  # one channel failing must not stop the others
                print(f"@{ch['username']}: {exc}", file=sys.stderr)
                continue
            print(f"@{ch['username']}: {len(fresh)} seen, {merge(archive, ch['username'], fresh)} new")
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(archive, ensure_ascii=False, indent=0), encoding="utf-8",
                        newline="\n")
    print(f"pages for {render(archive)} posts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
