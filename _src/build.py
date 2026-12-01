#!/usr/bin/env python3
"""
ExpatGuideME page builder.

Every page shares the same <head>, header, footer, floating buttons,
cookie banner and search dialog. This script writes them into each page
so they never drift apart.

Usage (from the repository root):
    python3 _src/build.py

Edit the page bodies in _src/pages/*.html, then run the script.
The generated .html files in site/ are what Netlify serves.
"""
import datetime
import json
import os
import shutil
import sys
import subprocess
import re
from html import escape as html_escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "_src", "pages")
SITE_URL = "https://expatguideme.com"

# Languages. English lives at the root; every other language gets its own folder
# (/ar/, /hi/, /ml/, /ne/, /ur/, /bn/, /tl/) built by _src/prerender.cjs.
LANGS = ["en", "ar", "hi", "ml", "ne", "ur", "bn", "tl"]
HREFLANG = {"en": "en", "ar": "ar", "hi": "hi", "ml": "ml", "ne": "ne", "ur": "ur", "bn": "bn", "tl": "tl"}

# Google AdSense
ADSENSE_CLIENT = "ca-pub-4607186835755358"
# Ad unit ID of a responsive display unit created in AdSense (Ads > By ad unit).
# While it is empty, reserved spaces stay hidden and Auto ads place ads instead.
ADSENSE_UNIT = ""
# Pages that never show ads (policy and trust pages).
NO_AD_PAGES = {"app", "consult", "playbook", "about", "privacy", "terms", "affiliate", "contact", "404", "notfound", "none"}

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from icons import icon as lucide  # noqa: E402  Lucide icons (ISC)

ICON = {
    "search": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "moon": '<svg class="i-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
    "sun": '<svg class="i-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    "menu": '<svg class="i-menu" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M4 6h16M4 12h16M4 18h16"/></svg>',
    "close": '<svg class="i-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    "globe": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
    "up": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
    "mail": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></svg>',
    "copy": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
}

THEME_BOOT = (
    "<script>(function(){try{var t=localStorage.getItem('expatguideme_theme');"
    "if(t!=='dark'&&t!=='light'){t=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}"
    "document.documentElement.setAttribute('data-theme',t);}catch(e){}})();</script>"
)


def alternates(meta):
    """hreflang links for every language version of this page."""
    if meta.get("noindex"):
        return ""
    path = meta["path"]
    if meta.get("en_only"):
        return f'\n  <link rel="alternate" hreflang="en" href="{SITE_URL + path}">\n  <link rel="alternate" hreflang="x-default" href="{SITE_URL + path}">'
    out = []
    for l in LANGS:
        url = SITE_URL + (path if l == "en" else "/" + l + path)
        out.append(f'\n  <link rel="alternate" hreflang="{HREFLANG[l]}" href="{url}">')
    out.append(f'\n  <link rel="alternate" hreflang="x-default" href="{SITE_URL + path}">')
    return "".join(out)


FORM_TAG_RE = re.compile(r'<form ([^>]*?)method="POST" action="/"([^>]*)>')


def static_forms(html):
    """Point every form at FormSubmit so it also works without JavaScript, and add its hidden fields:
    _next (thank-you page), _subject, _template, _captcha and the _honey spam trap.
    With JavaScript on, site.js sends the same form as JSON to the AJAX endpoint instead."""
    ep = SITE_CFG.get("form_endpoint")
    if not ep:
        return html
    action = ep.replace("/ajax/", "/")

    def repl(m):
        attrs = m.group(1) + m.group(2)
        nm = re.search(r'name="([^"]+)"', attrs)
        name = nm.group(1) if nm else "form"
        hidden = (f'<input type="hidden" name="_next" value="{SITE_URL}/thank-you.html">'
                  f'<input type="hidden" name="_subject" value="ExpatGuideME {name}">'
                  '<input type="hidden" name="_template" value="table">'
                  '<input type="hidden" name="_captcha" value="false">'
                  '<input type="text" name="_honey" tabindex="-1" autocomplete="off" aria-hidden="true" style="display:none">')
        return f'<form {m.group(1)}method="POST" action="{action}"{m.group(2)}>{hidden}'
    return FORM_TAG_RE.sub(repl, html)


def form_meta():
    ep = SITE_CFG.get("form_endpoint")
    return f'\n  <meta name="form-endpoint" content="{ep}">' if ep else ""


def head(meta):
    canonical = SITE_URL + meta["path"]
    robots = '\n  <meta name="robots" content="noindex">' if meta.get("noindex") else ""
    ads = ""
    if ADSENSE_CLIENT:
        ads = f'\n  <meta name="google-adsense-account" content="{ADSENSE_CLIENT}">'
        if meta["active"] not in NO_AD_PAGES:
            ads += f'\n  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>'
    return f"""<!DOCTYPE html>
<html lang="en" dir="ltr"{'' if meta.get("noindex") else ' data-page-lang="en"'}{' data-en-only' if meta.get("en_only") else ''}>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{meta["title"]}</title>
  <meta name="description" content="{meta["description"]}">{robots}{ads}{tracking_meta(meta)}
  <link rel="canonical" href="{canonical}">{alternates(meta)}
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="ExpatGuideME">
  <meta property="og:title" content="{meta["title"]}">
  <meta property="og:description" content="{meta["description"]}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{SITE_URL}/assets/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="en_GB">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="theme-color" content="#ffffff">{form_meta()}
  <link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
  <link rel="manifest" href="/manifest.webmanifest">
  <link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
  <meta name="apple-mobile-web-app-title" content="ExpatGuideME">
  <meta name="mobile-web-app-capable" content="yes">
  {THEME_BOOT}
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Cairo:wght@400;600;700&family=Noto+Sans+Devanagari:wght@400;600;700&family=Noto+Sans+Malayalam:wght@400;600;700&family=Noto+Nastaliq+Urdu:wght@400;700&family=Noto+Sans+Bengali:wght@400;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="/assets/site.css">
{meta.get("style", "")}
</head>"""


def header(active):
    def link(href, key, name):
        cur = ' aria-current="page"' if active == name else ""
        return f'<a href="{href}" data-s="{key}"{cur}></a>'

    def bn(href, ic, key, name):
        cur = ' aria-current="page"' if active == name else ""
        return f'<a href="{href}"{cur}>{lucide(ic, "bn-ic")}<span data-s="{key}"></span></a>'

    ads_mode = ("live" if ADSENSE_UNIT else "auto") if ADSENSE_CLIENT and active not in NO_AD_PAGES else "off"
    return f"""<body data-page="{active}" data-ads="{ads_mode}">
  <a class="skip-link" href="#main" data-s="skip">Skip to content</a>
  <div class="scroll-progress" aria-hidden="true"><span id="scrollProgress"></span></div>

  <header class="site-header">
    <div class="wrap header-row">
      <a class="logo" href="/">ExpatGuide<span>ME</span></a>
      <nav class="site-nav" id="siteNav" aria-label="Main">
        {link("/", "navHome", "home")}
        {link("/exchange-rate.html", "navExchange", "exchange")}
        {link("/send-money.html", "navSend", "send")}
        {link("/contact.html", "navContact", "contact")}
        <span class="nav-more" aria-hidden="false">
          {link("/gold-rate.html", "navGold", "gold")}
          {link("/sim-internet.html", "navSim", "sim")}
          {link("/offers.html", "navOffers", "offers")}
          {link("/family-visa.html", "navVisa", "visa")}
          {link("/end-of-service.html", "navEos", "eos")}
          {link("/vacation-calculator.html", "navVac", "vac")}
          {link("/family-cost.html", "navFamily", "family")}
          {link("/id-residency.html", "navId", "id")}
          {link("/embassy-services.html", "navEmbassy", "embassy")}
          <button type="button" class="nav-theme" data-theme-proxy><span data-s="themeLabel"></span></button>
        </span>
      </nav>
      <div class="header-actions">
        <div class="country-menu">
          <button type="button" class="icon-btn country-btn" id="countryToggle" aria-haspopup="true" aria-expanded="false" aria-controls="countryList" data-s-aria="countryPick"><span id="countryFlag" aria-hidden="true">🇸🇦</span></button>
          <div class="countries" id="countryList" role="group" hidden>
            <p class="countries-title" data-s="countryPick"></p>
            <button type="button" data-cc="sa"><span aria-hidden="true">🇸🇦</span> <span data-s="cSA"></span></button>
            <button type="button" data-cc="ae"><span aria-hidden="true">🇦🇪</span> <span data-s="cAE"></span></button>
            <button type="button" data-cc="qa"><span aria-hidden="true">🇶🇦</span> <span data-s="cQA"></span></button>
            <button type="button" data-cc="kw"><span aria-hidden="true">🇰🇼</span> <span data-s="cKW"></span></button>
            <button type="button" data-cc="om"><span aria-hidden="true">🇴🇲</span> <span data-s="cOM"></span></button>
            <button type="button" data-cc="bh"><span aria-hidden="true">🇧🇭</span> <span data-s="cBH"></span></button>
          </div>
        </div>
        <div class="lang-menu">
          <button type="button" class="icon-btn" id="langToggle" aria-haspopup="true" aria-expanded="false" aria-controls="langList" data-s-aria="language">
            {ICON["globe"]}<span class="lang-current" id="langCurrent">English</span>
          </button>
          <div class="langs" id="langList" role="group" hidden>
            <button type="button" data-lang="en" lang="en">English</button>
            <button type="button" data-lang="ar" lang="ar">العربية</button>
            <button type="button" data-lang="hi" lang="hi">हिन्दी</button>
            <button type="button" data-lang="ml" lang="ml">മലയാളം</button>
            <button type="button" data-lang="ne" lang="ne">नेपाली</button>
            <button type="button" data-lang="ur" lang="ur">اردو</button>
            <button type="button" data-lang="bn" lang="bn">বাংলা</button>
            <button type="button" data-lang="tl" lang="tl">Tagalog</button>
          </div>
        </div>
        <button type="button" class="icon-btn" data-open-search data-s-aria="search">{ICON["search"]}</button>
        <button type="button" class="icon-btn" id="themeToggle">{ICON["moon"]}{ICON["sun"]}</button>
        <button type="button" class="icon-btn menu-btn" id="menuToggle" aria-controls="siteNav" aria-expanded="false">{ICON["menu"]}{ICON["close"]}</button>
      </div>
    </div>
  </header>
  <nav class="bottom-nav" aria-label="Quick links">
    {bn("/", "home", "navHome", "home")}
    {bn("/exchange-rate.html", "exchange", "bnRates", "exchange")}
    {bn("/send-money.html", "send", "bnSend", "send")}
    {bn("/gold-rate.html", "gold", "bnGold", "gold")}
    <button type="button" data-open-menu aria-controls="siteNav">{lucide("grid", "bn-ic")}<span data-s="bnMore"></span></button>
  </nav>
"""


def _exists(href):
    name = "index.html" if href == "/" else href.lstrip("/")
    return os.path.exists(os.path.join(SRC, name))


def _links(items):
    return "\n".join(
        f'            <a href="{h}" data-s="{k}"></a>' for h, k in items if _exists(h)
    )


POPULAR = [("/1000-sar-to-inr.html", "1000 SAR to INR"), ("/1000-aed-to-inr.html", "1000 AED to INR"),
           ("/1000-omr-to-inr.html", "1000 OMR to INR"), ("/1000-qar-to-inr.html", "1000 QAR to INR"),
           ("/1000-kwd-to-inr.html", "1000 KWD to INR"), ("/1000-bhd-to-inr.html", "1000 BHD to INR"),
           ("/1000-sar-to-pkr.html", "1000 SAR to PKR"), ("/1000-aed-to-pkr.html", "1000 AED to PKR"),
           ("/1000-aed-to-bdt.html", "1000 AED to BDT"), ("/1000-sar-to-bdt.html", "1000 SAR to BDT"),
           ("/1000-aed-to-php.html", "1000 AED to PHP"), ("/1000-sar-to-php.html", "1000 SAR to PHP"),
           ("/1000-sar-to-npr.html", "1000 SAR to NPR"), ("/1000-qar-to-npr.html", "1000 QAR to NPR"),
           ("/family-visa-saudi-arabia.html", "Saudi family visa"), ("/family-visa-uae.html", "UAE family visa"),
           ("/family-visa-qatar.html", "Qatar family visa"), ("/family-visa-kuwait.html", "Kuwait family visa"),
           ("/family-visa-oman.html", "Oman family visa"), ("/family-visa-bahrain.html", "Bahrain family visa"),
           ("/end-of-service-saudi-arabia.html", "Saudi end of service"), ("/end-of-service-uae.html", "UAE gratuity")]
POPULAR_LINKS = " · ".join(f'<a href="{h}">{t}</a>' for h, t in POPULAR)


def footer(credit):
    credit_html = (
        '\n      <p class="credit"><a href="https://www.exchangerate-api.com">Rates By Exchange Rate API</a></p>'
        if credit else ""
    )
    return f"""
  <footer class="site-footer">
    <div class="wrap">
      <section class="newsletter" aria-labelledby="nlTitle">
        <h2 id="nlTitle" data-s="nlTitle"></h2>
        <p data-s="nlText"></p>
        <form class="nl-form" name="newsletter" method="POST" action="/" data-ajax data-success="nlSuccess" novalidate>
          <input type="hidden" name="form-name" value="newsletter">
          <p class="hp"><label>Leave this empty <input name="bot-field" tabindex="-1" autocomplete="off"></label></p>
          <label class="sr-only" for="nlEmail" data-s="nlEmail"></label>
          <input id="nlEmail" type="email" name="email" required autocomplete="email" inputmode="email" data-s-ph="nlEmail">
          <button type="submit" class="btn btn-primary" data-s="nlButton"></button>
          <p class="form-msg" role="alert" aria-live="polite"></p>
        </form>
        <div class="success-box" id="nlSuccess" tabindex="-1" role="status" hidden>
          <span class="check" aria-hidden="true">✓</span><span data-s="nlSuccess"></span>
        </div>
      </section>
      <div class="footer-cols">
        <div>
          <h3 data-s="footerTools"></h3>
          <nav class="footer-links" aria-label="Tools">
{_links([("/exchange-rate.html", "navExchange"), ("/gold-rate.html", "navGold"), ("/send-money.html", "navSend"), ("/sim-internet.html", "navSim"), ("/offers.html", "navOffers"), ("/family-visa.html", "navVisa"), ("/end-of-service.html", "navEos"), ("/vacation-calculator.html", "navVac"), ("/id-residency.html", "navId"), ("/family-cost.html", "navFamily"), ("/embassy-services.html", "navEmbassy")])}
          </nav>
        </div>
        <div>
          <h3 data-s="footerSite"></h3>
          <nav class="footer-links" aria-label="Footer">
{_links([("/", "navHome"), ("/legal-consult.html", "navConsult"), ("/financial-playbook.html", "navPlaybook"), ("/mobile-app.html", "navApp"), ("/about.html", "navAbout"), ("/contact.html", "navContact"), ("/privacy.html", "navPrivacy"), ("/terms.html", "navTerms"), ("/affiliate-disclosure.html", "navAffiliate")])}
          </nav>
        </div>
      </div>
      <nav class="footer-popular" aria-label="Popular">
        <h3>Popular</h3>
        <p>{POPULAR_LINKS}</p>
      </nav>
{ESSENTIALS}
      <div class="footer-app">
        <h3 data-s="appGet"></h3>
        <div class="store-pills">
          <a class="store-pill" href="/mobile-app.html" data-store="android"><span class="store-ico" aria-hidden="true">📱</span><span data-s="appSoonAndroid"></span></a>
          <a class="store-pill" href="/mobile-app.html" data-store="ios"><span class="store-ico" aria-hidden="true">📱</span><span data-s="appSoonIos"></span></a>
          <button type="button" class="store-pill store-install" data-install hidden><span class="store-ico" aria-hidden="true">⬇</span><span data-s="appInstallBtn"></span></button>
        </div>
      </div>
      <p class="disclaimer" data-s="disclaimer"></p>{credit_html}
    </div>
  </footer>

  <a class="fab-contact" href="/contact.html">{ICON["mail"]}<span data-s="contactUs"></span></a>
  <button type="button" class="to-top" id="toTop" data-s-aria="toTop" hidden>{ICON["up"]}</button>

  <div class="cookie-banner" id="cookieBanner" role="region" aria-label="Cookies" hidden>
    <p data-s="cookieText"></p>
    <a href="/privacy.html" data-s="cookieLearn"></a>
    <button type="button" class="btn btn-primary" id="cookieOk" data-s="cookieOk"></button>
  </div>

  <div class="search-overlay" id="searchOverlay" role="dialog" aria-modal="true" aria-labelledby="searchTitle" hidden>
    <div class="search-box">
      <div class="search-head">
        {ICON["search"]}
        <h2 id="searchTitle" class="sr-only" data-s="search"></h2>
        <label class="sr-only" for="searchInput" data-s="search"></label>
        <input type="search" id="searchInput" autocomplete="off" data-s-ph="searchPh">
        <button type="button" class="icon-btn" id="searchClose" data-s-aria="close">{ICON["close"].replace(' class="i-close"', '')}</button>
      </div>
      <ul class="search-results" id="searchResults"></ul>
    </div>
  </div>
"""


def parse_page(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.match(r"\s*<!--META\n(.*?)\nMETA-->\n", text, re.S)
    if not m:
        raise SystemExit(f"{path}: missing META block")
    meta = {}
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    rest = text[m.end():]

    def section(name):
        sm = re.search(rf"<!--{name}-->\n(.*?)<!--/{name}-->", rest, re.S)
        return sm.group(1) if sm else ""

    meta["style"] = section("STYLE")
    meta["noindex"] = meta.get("noindex") == "yes"
    return meta, section("BODY"), section("SCRIPT")


AD_SLOT_RE = re.compile(r'<div class="ad-slot" data-ad-slot="([a-z0-9-]+)" data-t="ad"></div>')


def ad_units(body, active):
    """Turn reserved ad spaces into AdSense units (or hide them)."""
    if not ADSENSE_CLIENT or active in NO_AD_PAGES:
        return AD_SLOT_RE.sub("", body)
    if not ADSENSE_UNIT:
        return body
    return AD_SLOT_RE.sub(
        lambda m: (
            f'<div class="ad-slot ad-live" data-ad-slot="{m.group(1)}">'
            '<span class="ad-label" data-s="ad"></span>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{ADSENSE_CLIENT}" '
            f'data-ad-slot="{ADSENSE_UNIT}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "<script>(adsbygoogle = window.adsbygoogle || []).push({});</script></div>"
        ),
        body,
    )


def sitemap(entries, extra=()):
    """sitemap.xml with every language version of every public page."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ]
    for e in entries:
        alts = "".join(
            f'\n    <xhtml:link rel="alternate" hreflang="{HREFLANG[l]}" href="{SITE_URL + (e["path"] if l == "en" else "/" + l + e["path"])}"/>'
            for l in LANGS
        ) + f'\n    <xhtml:link rel="alternate" hreflang="x-default" href="{SITE_URL + e["path"]}"/>'
        for l in LANGS:
            loc = SITE_URL + (e["path"] if l == "en" else "/" + l + e["path"])
            lines.append(f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{e['lastmod']}</lastmod>{alts}\n  </url>")
    for e in extra:
        lines.append(f'  <url>\n    <loc>{SITE_URL + e["path"]}</loc>\n    <lastmod>{e["lastmod"]}</lastmod>\n'
                     f'    <xhtml:link rel="alternate" hreflang="en" href="{SITE_URL + e["path"]}"/>\n  </url>')
    lines.append("</urlset>")
    with open(os.path.join(ROOT, "site", "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("built sitemap.xml with", len(entries) * len(LANGS) + len(extra), "addresses")


def _num(x):
    t = f"{x:.2f}".rstrip("0").rstrip(".")
    return t


def _ext(url, label):
    return f'<a href="{url}" target="_blank" rel="noopener">{label}</a>'


def summary_block(key, rates, when):
    """Question heading + short answer + data table near the top of each tool page.
    Text is translated by site.js (data-s); numbers are baked in at build time."""
    gcc = ["SAR", "AED", "KWD", "QAR", "OMR", "BHD"]
    home = ["INR", "PKR", "BDT", "PHP", "NPR"]
    iso = when.strftime("%Y-%m-%d")
    cap = stamp_caption(when)
    if key == "ex":
        head_cells = ['<th scope="col" data-s="thGcc"></th>'] + [f'<th scope="col">{c}</th>' for c in home]
        rows = [[f'<th scope="row" dir="ltr">1 {g}</th>'] + [f'<td dir="ltr">{fmt(cross(rates, g, h))}</td>' for h in home] for g in gcc]
    elif key == "send":
        head_cells = ['<th scope="col" data-s="thYouSend"></th>'] + [f'<th scope="col">{c}</th>' for c in home]
        rows = [[f'<th scope="row" dir="ltr">1,000 {g}</th>'] + [f'<td dir="ltr">{fmt(1000 * cross(rates, g, h), 0)}</td>' for h in home] for g in gcc]
    elif key == "eos":
        cap = ""
        head_cells = ['<th scope="col" data-s="thYears"></th>', '<th scope="col" data-s="thAward"></th>', '<th scope="col" data-s="thResign"></th>']
        rows = []
        for y in (1, 2, 3, 5, 7, 10, 15):
            award = 0.5 * y if y <= 5 else 2.5 + (y - 5)
            share = 0 if y < 2 else (1 / 3 if y < 5 else (2 / 3 if y < 10 else 1))
            rows.append([f'<th scope="row" dir="ltr">{y}</th>', f'<td dir="ltr">{_num(award)}</td>', f'<td dir="ltr">{_num(award * share)}</td>'])
    elif key == "id":
        cap = ""
        head_cells = ['<th scope="col" data-s="thCountry"></th>', '<th scope="col" data-s="thIdName"></th>', '<th scope="col" data-s="thCheck"></th>']
        data = [("cSA", "Iqama", _ext("https://www.absher.sa/", "Absher")), ("cKW", "Civil ID", _ext("https://www.paci.gov.kw/", "Sahel / PACI")),
                ("cQA", "QID", _ext("https://portal.moi.gov.qa/", "Metrash")), ("cOM", "Resident Card", _ext("https://www.rop.gov.om/", "ROP")),
                ("cBH", "CPR", _ext("https://www.bahrain.bh/", "bahrain.bh"))]
        rows = [[f'<th scope="row" data-s="{c}"></th>', f'<td dir="ltr">{n}</td>', f'<td dir="ltr">{a}</td>'] for c, n, a in data]
    elif key == "gold":
        g = (_rates_file().get("gold") or {})
        oz = g.get("usd_per_troy_ounce")
        if not oz:
            return ""
        per_g = oz / 31.1035
        gt = _parse_ts(g.get("updated_at")) or when
        cap = stamp_caption(max(gt, when))
        dec = {}
        # Karat purity: 24K = pure spot price, 22K = 24K × 22/24, 21K = 24K × 21/24, 18K = 24K × 18/24 (same as gold-rate.html and fetch_rates.py)
        head_cells = ['<th scope="col" data-s="thGcc"></th>', '<th scope="col">24K</th>', '<th scope="col">22K</th>', '<th scope="col">21K</th>', '<th scope="col">18K</th>']
        rows = [[f'<th scope="row" dir="ltr">{c}</th>'] + [f'<td dir="ltr">{fmt(per_g * p * rates[c], dec.get(c, 2))}</td>' for p in (1, 22 / 24, 21 / 24, 18 / 24)]
                for c in ("SAR", "AED", "QAR", "KWD", "OMR", "BHD")]
    elif key == "vac":
        cap = ""
        head_cells = ['<th scope="col" data-s="thCountry"></th>', '<th scope="col" data-s="thDaysYear"></th>']
        data = [("cSA", "21 → 30 (5+)"), ("cAE", "30"), ("cQA", "21 → 28 (5+)"), ("cKW", "30"), ("cOM", "30"), ("cBH", "30")]
        rows = [[f'<th scope="row" data-s="{c}"></th>', f'<td dir="ltr">{d}</td>'] for c, d in data]
    elif key == "fam":
        cap = ""
        head_cells = ['<th scope="col" data-s="thDeps"></th>', '<th scope="col" data-s="thMonth"></th>', '<th scope="col" data-s="thYear"></th>']
        rows = [[f'<th scope="row" dir="ltr">{n}</th>', f'<td dir="ltr">SAR {400 * n:,}</td>', f'<td dir="ltr">SAR {4800 * n:,}</td>'] for n in (1, 2, 3, 4)]
    elif key == "emb":
        cap = ""
        head_cells = ['<th scope="col" data-s="thNat"></th>', '<th scope="col" data-s="thEmb"></th>', '<th scope="col" data-s="thPass"></th>']
        data = [("cIN", _ext("https://www.eoiriyadh.gov.in/", "eoiriyadh.gov.in"), _ext("https://embassy.passportindia.gov.in/", "embassy.passportindia.gov.in")),
                ("cPK", _ext("https://mofa.gov.pk/overseas-missions", "mofa.gov.pk"), _ext("https://onlinemrp.dgip.gov.pk/", "onlinemrp.dgip.gov.pk")),
                ("cNP", _ext("https://sa.nepalembassy.gov.np/", "sa.nepalembassy.gov.np"), _ext("https://nepalpassport.gov.np/", "nepalpassport.gov.np"))]
        rows = [[f'<th scope="row" data-s="{c}"></th>', f'<td dir="ltr">{a}</td>', f'<td dir="ltr">{b}</td>'] for c, a, b in data]
    else:
        raise SystemExit("unknown summary " + key)
    Q = {"ex": "sumEx", "send": "sumSend", "eos": "sumEos", "id": "sumId", "fam": "sumFam", "emb": "sumEmb", "vac": "sumVac", "gold": "sumGold"}[key]
    body = "".join("<tr>" + "".join(r) + "</tr>" for r in rows)
    return (f'<section class="answer-box" aria-labelledby="sumQ">\n'
            f'        <h2 id="sumQ" data-s="{Q}Q"></h2>\n'
            f'        <p data-s="{Q}A"></p>\n'
            f'        <div class="table-scroll"><table class="summary-table">{cap}<thead><tr>{"".join(head_cells)}</tr></thead><tbody>{body}</tbody></table></div>\n'
            f'      </section>')


HTTPS_RE = re.compile(r"^https://[^\s\"'<>]+$")


def _url(v, label):
    v = (v or "").strip()
    if v and not HTTPS_RE.match(v):
        print("WARNING:", label, "link ignored (must start with https://)")
        return ""
    return v


def load_partners():
    """PARTNER_LINKS: provider id -> {"url", "sponsored"}, from _src/data/partners.json.
    A provider appears only if it has a valid https link or is marked sponsored."""
    with open(os.path.join(ROOT, "_src", "data", "partners.json"), encoding="utf-8") as f:
        raw = json.load(f)
    links = {}
    for k, v in raw.items():
        if k.startswith("_"):
            continue
        if isinstance(v, str):
            v = {"url": v}
        if not isinstance(v, dict):
            continue
        url = _url(v.get("url"), "partner " + k)
        sponsored = v.get("sponsored") is True
        if url or sponsored:
            links[k] = {"url": url, "sponsored": sponsored}
    return links


def essentials_html():
    """Footer 'Expat essentials' card from _src/data/essentials.json (sponsored links only)."""
    with open(os.path.join(ROOT, "_src", "data", "essentials.json"), encoding="utf-8") as f:
        items = json.load(f).get("items", [])
    keys = {"esim": "esim", "insurance": "ins", "relocation": "move"}
    cards = []
    for it in items:
        k = keys.get(it.get("key"))
        url = _url(it.get("url"), "essentials " + str(it.get("key")))
        if not k or not url:
            continue
        cards.append(
            f'<a class="ess-item" href="{url}" target="_blank" rel="sponsored nofollow noopener">'
            f'<span class="ess-ico" aria-hidden="true">{it.get("icon", "")}</span>'
            f'<span><strong data-s="{k}T"></strong><span class="ess-d" data-s="{k}D"></span></span></a>'
        )
    if not cards:
        return ""
    return ('\n      <section class="essentials" aria-labelledby="essT">\n'
            '        <h3 id="essT" data-s="essT"></h3>\n'
            f'        <div class="ess-grid">{"".join(cards)}</div>\n'
            '        <p class="ess-note" data-s="essNote"></p>\n      </section>')


def checkout_html():
    """Playbook buy button when a checkout link is configured, otherwise a waitlist form."""
    with open(os.path.join(ROOT, "_src", "data", "products.json"), encoding="utf-8") as f:
        pb = json.load(f).get("playbook", {})
    url = _url(pb.get("checkout_url"), "playbook checkout")
    if url:
        price = (pb.get("price") or "").strip()
        provider = (pb.get("provider") or "").strip() or "our payment partner"
        price_html = f'<p class="pb-price"><span data-t="priceLabel"></span>: <strong dir="ltr">{price}</strong></p>' if price else ""
        return (f'<div class="pb-buy">{price_html}'
                f'<a class="btn btn-primary btn-lg" href="{url}" target="_blank" rel="noopener" data-t="buyBtn"></a>'
                f'<p class="pb-secure" data-provider="{provider}" data-t="secure"></p></div>')
    return ('<div class="pb-soon"><h2 data-t="soonT"></h2><p data-t="soonText"></p>'
            '<form class="app-form" name="playbook-waitlist" method="POST" action="/" data-ajax data-success="pbOk" novalidate>'
            '<input type="hidden" name="form-name" value="playbook-waitlist">'
            '<input type="hidden" name="language" value="en" data-lang-field>'
            '<p class="hp"><label>Leave this empty <input name="bot-field" tabindex="-1" autocomplete="off"></label></p>'
            '<label class="sr-only" for="pbEmail" data-t="email"></label>'
            '<input id="pbEmail" type="email" name="email" required autocomplete="email" inputmode="email" data-t-ph="email">'
            '<button type="submit" class="btn btn-primary" data-t="notifyBtn"></button>'
            '<p class="form-msg" role="alert" aria-live="polite"></p></form>'
            '<div class="success-box" id="pbOk" tabindex="-1" role="status" hidden><span class="check" aria-hidden="true">✓</span><span data-t="ok"></span></div></div>')


ESSENTIALS = ""


def load_site_config():
    with open(os.path.join(ROOT, "_src", "data", "site.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    ga4 = (cfg.get("ga4_id") or "").strip()
    if ga4 and not GA4_RE.match(ga4):
        print("WARNING: ga4_id ignored (must look like G-XXXXXXXXXX)")
        ga4 = ""
    gsc = (cfg.get("gsc_verification") or "").strip()
    if gsc and not GSC_RE.match(gsc):
        print("WARNING: gsc_verification ignored (paste only the content=\"...\" code)")
        gsc = ""
    return {"form_endpoint": _url(cfg.get("form_endpoint"), "form_endpoint"), "rates_api": _url(cfg.get("rates_api"), "rates_api"),
            "ga4_id": ga4, "gsc_verification": gsc}


GA4_RE = re.compile(r"^G-[A-Z0-9]{4,14}$")
GSC_RE = re.compile(r"^[A-Za-z0-9_-]{20,80}$")
SITE_CFG = {"form_endpoint": "", "rates_api": "", "ga4_id": "", "gsc_verification": ""}


def tracking_meta(meta):
    """Google Search Console verification tag and Google Analytics 4 tag, from site.json."""
    out = ""
    gsc = SITE_CFG.get("gsc_verification")
    if gsc and meta["path"] == "/":
        out += f'\n  <meta name="google-site-verification" content="{gsc}">'
    ga4 = SITE_CFG.get("ga4_id")
    if ga4 and not meta.get("noindex"):
        out += (f'\n  <script async src="https://www.googletagmanager.com/gtag/js?id={ga4}"></script>'
                f"\n  <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
                f"gtag('js',new Date());gtag('config','{ga4}');</script>")
    return out


def build():
    pages = sorted(p for p in os.listdir(SRC) if p.endswith(".html"))
    global ESSENTIALS, SITE_CFG
    SITE_CFG = load_site_config()
    PARTNER_LINKS = load_partners()
    ESSENTIALS = essentials_html()
    rates, when = load_rates()
    public = []
    for name in pages:
        meta, body, script = parse_page(os.path.join(SRC, name))
        body = re.sub(r"<!--SUMMARY:([a-z]+)-->", lambda m: summary_block(m.group(1), rates, when), body)
        body = body.replace("<!--CHECKOUT-->", checkout_html())
        script = script.replace("/*PARTNERS*/{}", json.dumps(PARTNER_LINKS))
        script = script.replace('/*RATES_API*/""', json.dumps(SITE_CFG["rates_api"]))
        if "/*ICONS*/{}" in script:
            from icons import ICONS as _LUCIDE
            script = script.replace("/*ICONS*/{}", json.dumps(_LUCIDE, separators=(",", ":")))
        script = script.replace("/*VISA*/null", json.dumps(visa_data(), ensure_ascii=False, separators=(",", ":")))
        script = script.replace("/*TELECOM*/null", json.dumps(telecom_data(), ensure_ascii=False, separators=(",", ":")))
        if "/*OFFERS*/null" in script:
            script = script.replace("/*OFFERS*/null", json.dumps(offers_data(), ensure_ascii=False, separators=(",", ":")))
        script = script.replace("/*PROVIDERS*/null", json.dumps(remit_providers(), ensure_ascii=False, separators=(",", ":")))
        script = script.replace("/*CHECKED*/{}", json.dumps(checked_provider_rates(), separators=(",", ":")))
        script = script.replace("/*FXBASE*/null", json.dumps(fx_base(), separators=(",", ":")))
        if "/*GOLDBASE*/" in script:
            script = script.replace("/*GOLDBASE*/null", json.dumps(gold_base())).replace("/*GOLDRULES*/null", json.dumps(gold_rules()))
        body = body.replace("__RATESDATE__", when.strftime("%Y-%m-%d"))
        html = (
            head(meta)
            + "\n"
            + header(meta["active"])
            + "\n"
            + ad_units(body, meta["active"]).rstrip()
            + "\n"
            + footer(meta.get("credit") == "yes")
            + '\n  <script src="/assets/site.js"></script>\n'
            + (script.rstrip() + "\n" if script.strip() else "")
            + "</body>\n</html>\n"
        )
        html = static_forms(html)
        out = os.path.join(ROOT, "site", name)
        with open(out, "w", encoding="utf-8") as f:
            f.write(html)
        print("built", name)
        if not meta.get("noindex"):
            m = re.search(r'data-updated="(\d{4}-\d{2}-\d{2})"', body)
            public.append({"file": name, "path": meta["path"], "lastmod": m.group(1) if m else "2026-11-13"})
    order = ["/", "/exchange-rate.html", "/gold-rate.html", "/send-money.html", "/sim-internet.html", "/offers.html", "/family-visa.html", "/end-of-service.html", "/vacation-calculator.html", "/id-residency.html",
             "/family-cost.html", "/embassy-services.html", "/legal-consult.html", "/financial-playbook.html", "/mobile-app.html", "/about.html", "/contact.html", "/privacy.html",
             "/terms.html", "/affiliate-disclosure.html"]
    public.sort(key=lambda e: order.index(e["path"]) if e["path"] in order else 99)
    subprocess.run(
        ["node", os.path.join(SRC, "..", "prerender.cjs"), json.dumps([{"file": e["file"], "path": e["path"]} for e in public])],
        check=True,
        env=dict(os.environ, TZ="UTC"),  # baked timestamps in UTC; visitors' browsers show their own time zone
    )
    extra = conversion_pages() + eos_country_pages() + visa_country_pages()
    for e in extra:
        e.setdefault("file", e["path"].lstrip("/"))
    subprocess.run(
        ["node", os.path.join(SRC, "..", "prerender.cjs"), json.dumps([{"file": e["file"], "path": e["path"], "enOnly": True} for e in extra])],
        check=True,
        env=dict(os.environ, TZ="UTC"),
    )
    sitemap(public, extra)
    provider_list()
    latest_json()
    service_worker()
    with open(os.path.join(ROOT, "site", "CNAME"), "w", encoding="utf-8") as f:
        f.write("expatguideme.com\n")
    open(os.path.join(ROOT, "site", ".nojekyll"), "w").close()
    if ADSENSE_CLIENT:
        pub = ADSENSE_CLIENT.replace("ca-", "")
        with open(os.path.join(ROOT, "site", "ads.txt"), "w", encoding="utf-8") as f:
            f.write(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")
        print("built ads.txt")


def service_worker():
    """Write site/sw.js with a cache version that changes whenever the shared files change."""
    import hashlib
    h = hashlib.sha1()
    for rel in ("assets/site.js", "assets/site.css", "manifest.webmanifest", "offline.html"):
        with open(os.path.join(ROOT, "site", rel), "rb") as f:
            h.update(f.read())
    with open(os.path.join(SRC, "..", "sw.template.js"), encoding="utf-8") as f:
        js = f.read().replace("__VERSION__", h.hexdigest()[:10])
    with open(os.path.join(ROOT, "site", "sw.js"), "w", encoding="utf-8") as f:
        f.write(js)
    print("built sw.js")


# ---------------------------------------------------------------------------
# Long-tail conversion pages: /1000-sar-to-inr.html and friends (English only).
# Numbers come from _src/data/rates.json, refreshed daily by scripts/update_rates.py.
# ---------------------------------------------------------------------------
CUR = {
    "SAR": ("Saudi riyal", "Saudi riyals", "sa", "Saudi Arabia"),
    "AED": ("UAE dirham", "UAE dirhams", "ae", "the UAE"),
    "KWD": ("Kuwaiti dinar", "Kuwaiti dinars", "kw", "Kuwait"),
    "QAR": ("Qatari riyal", "Qatari riyals", "qa", "Qatar"),
    "OMR": ("Omani rial", "Omani rials", "om", "Oman"),
    "BHD": ("Bahraini dinar", "Bahraini dinars", "bh", "Bahrain"),
    "INR": ("Indian rupee", "Indian rupees", "in", "India"),
    "PKR": ("Pakistani rupee", "Pakistani rupees", "pk", "Pakistan"),
    "BDT": ("Bangladeshi taka", "Bangladeshi taka", "bd", "Bangladesh"),
    "PHP": ("Philippine peso", "Philippine pesos", "ph", "the Philippines"),
    "NPR": ("Nepali rupee", "Nepali rupees", "np", "Nepal"),
    "LKR": ("Sri Lankan rupee", "Sri Lankan rupees", "lk", "Sri Lanka"),
}
GULF = ("SAR", "AED", "KWD", "QAR", "OMR", "BHD")
HOME = ("INR", "PKR", "BDT", "PHP", "NPR", "LKR")
# Every Gulf currency to every home currency (36 pages).
CONVERSIONS = [(a, b) for a in GULF for b in HOME]
AMOUNT = 1000
# Names people type into Google (e.g. "Omani riyal", not the official "rial") and money symbols.
SEARCH_NAME = {"SAR": "Saudi Riyal", "AED": "UAE Dirham", "KWD": "Kuwaiti Dinar", "QAR": "Qatari Riyal",
               "OMR": "Omani Riyal", "BHD": "Bahraini Dinar"}
SEARCH_HOME = {"INR": "Indian Rupees", "PKR": "Pakistani Rupees", "BDT": "Bangladeshi Taka",
               "PHP": "Philippine Peso", "NPR": "Nepali Rupees", "LKR": "Sri Lankan Rupees"}
SYMBOL = {"INR": "₹", "PKR": "Rs ", "BDT": "৳", "PHP": "₱", "NPR": "Rs ", "LKR": "Rs "}
LAKH = ("INR", "PKR", "BDT", "NPR")  # countries that read big numbers in lakhs


def fmt_home(n, cur, d=0):
    """Amount in the way people in the home country read it: ₹2,39,838 for India, ₱64,210 for the Philippines."""
    sym = SYMBOL.get(cur, "")
    if cur not in LAKH:
        return sym + fmt(n, d)
    neg, n = n < 0, abs(n)
    whole, frac = f"{n:.{d}f}".split(".") if d else (f"{n:.0f}", "")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    out = ",".join(groups + [tail]) if groups else tail
    return ("-" if neg else "") + sym + out + (("." + frac) if frac else "")


def lakh_words(n, cur):
    """'2.40 lakh' for lakh countries when the amount is 1 lakh or more, else ''."""
    if cur in LAKH and n >= 100000:
        return f"{n / 100000:.2f} lakh"
    return ""


def _rates_file():
    with open(os.path.join(ROOT, "_src", "data", "rates.json"), encoding="utf-8") as f:
        return json.load(f)


def gold_base():
    """This morning's gold spot price and exchange rates for the gold page (fallback when live APIs fail)."""
    d = _rates_file()
    g = d.get("gold") or {}
    return {"usdOz": g.get("usd_per_troy_ounce"), "at": g.get("updated_at"), "src": g.get("source") or "gold-api.com", "rates": d["rates"]}


def latest_json():
    """site/data/latest.json: the one copy of today's rates and gold that every page reads live.
    Same shape as open.er-api.com (result/rates/time_last_update_unix) plus the gold block."""
    d = _rates_file()
    out = {"result": "success", "base": "USD", "source": d.get("source", "open.er-api.com"),
           "time_last_update_unix": d["time_last_update_unix"], "time_last_update_utc": d.get("time_last_update_utc"),
           "rates": d["rates"], "gold": d.get("gold")}
    os.makedirs(os.path.join(ROOT, "site", "data"), exist_ok=True)
    with open(os.path.join(ROOT, "site", "data", "latest.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    hist = os.path.join(ROOT, "_src", "data", "history.json")
    if os.path.exists(hist):
        shutil.copyfile(hist, os.path.join(ROOT, "site", "data", "history.json"))


def visa_data():
    with open(os.path.join(ROOT, "_src", "data", "family_visa.json"), encoding="utf-8") as f:
        d = json.load(f)
    d.pop("_help", None)
    return d


def telecom_data():
    with open(os.path.join(ROOT, "_src", "data", "telecom.json"), encoding="utf-8") as f:
        d = json.load(f)
    d.pop("_help", None)
    return d


def offers_data():
    with open(os.path.join(ROOT, "_src", "data", "offers.json"), encoding="utf-8") as f:
        d = json.load(f)
    d.pop("_help", None)
    return d


def remit_providers():
    with open(os.path.join(ROOT, "_src", "data", "remit_providers.json"), encoding="utf-8") as f:
        return json.load(f)["providers"]


def provider_list():
    """site/assets/providers.json: provider ids per Gulf country (from _src/data/remit_providers.json).
    The community rates script accepts updates only for these providers."""
    data = {cc: [p["id"] for p in lst] for cc, lst in remit_providers().items()}
    with open(os.path.join(ROOT, "site", "assets", "providers.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))


def checked_provider_rates():
    """Provider rates checked in each provider's app (_src/data/provider_rates.json),
    without rows older than max_age_hours. The page also re-checks age and distance
    from the live market rate in the visitor's browser."""
    path = os.path.join(ROOT, "_src", "data", "provider_rates.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    max_age = datetime.timedelta(hours=data.get("max_age_hours", 48))
    now = datetime.datetime.now(datetime.timezone.utc)
    out = {}
    for route, provs in (data.get("rates") or {}).items():
        for pid, v in provs.items():
            try:
                at = datetime.datetime.fromisoformat(v["checked_at"].replace("Z", "+00:00"))
                ok = now - at <= max_age and float(v["rate"]) > 0
            except (KeyError, ValueError, TypeError):
                ok = False
            if ok:
                out.setdefault(route, {})[pid] = {"rate": float(v["rate"]), "fee": v.get("fee"), "at": v["checked_at"]}
                if v.get("src"):
                    out[route][pid].update(src=v["src"], src_url=v.get("src_url", ""))
    return out


def gold_rules():
    with open(os.path.join(ROOT, "_src", "data", "gold.json"), encoding="utf-8") as f:
        r = json.load(f)
    r.pop("_help", None)
    return r


def load_rates():
    with open(os.path.join(ROOT, "_src", "data", "rates.json"), encoding="utf-8") as f:
        data = json.load(f)
    when = datetime.datetime.fromtimestamp(data["time_last_update_unix"], datetime.timezone.utc)
    return data["rates"], when


def _parse_ts(text):
    try:
        return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
    except ValueError:
        return None


def stamp_html(when, label="rUpdated", tag="time"):
    """Exact time the data was published by the source. site.js rewrites it into the
    visitor's language and time zone; this UTC text is what shows without JavaScript."""
    iso = when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    text = when.astimezone(datetime.timezone.utc).strftime("%-d %b %Y, %H:%M UTC")
    return f'<{tag} datetime="{iso}" data-ts="{iso}" data-ts-label="{label}">Updated {text}</{tag}>'


def stamp_caption(when):
    return f"<caption>{stamp_html(when)}</caption>"


def fx_base():
    """Last saved market rates, used by the pages only when the live feed fails (with a visible warning)."""
    d = _rates_file()
    return {"rates": d["rates"], "time_last_update_unix": d["time_last_update_unix"]}


def cross(rates, a, b):
    return rates[b] / rates[a]


def fmt(n, d=2):
    return f"{n:,.{d}f}"


def conv_path(a, b, amount=AMOUNT):
    return f"/{amount}-{a.lower()}-to-{b.lower()}.html"


def rate_history(a, b, rates, when, days=7):
    """Last closing rate per day from _src/data/history.json plus today's rate, newest first.
    Returns [(date, rate)] with at most days+1 rows (today first)."""
    path = os.path.join(ROOT, "_src", "data", "history.json")
    by_day = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            pts = json.load(f).get("points", [])
        for pt in pts:
            r, at = pt.get("r") or {}, _parse_ts(pt.get("gt", ""))
            if at and r.get(a) and r.get(b):
                d = at.date()
                if d not in by_day or at > by_day[d][0]:
                    by_day[d] = (at, r[b] / r[a])
    by_day[when.date()] = (when, cross(rates, a, b))
    out = [(d, v[1]) for d, v in sorted(by_day.items(), reverse=True)]
    return out[: days + 1]


def provider_rows(a, b):
    """Checked provider rates for this route, best first: (name, url, rate, fee, at, src, src_url)."""
    route = cross_route = f"{a}-{b}"
    got = checked_provider_rates().get(cross_route) or {}
    if not got:
        return []
    cc = CUR[a][2]
    names = {p["id"]: (p["name"], p.get("url", "")) for p in remit_providers().get(cc, [])}
    rows = []
    for pid, v in got.items():
        if pid not in names:
            continue
        rows.append((names[pid][0], names[pid][1], v["rate"], v.get("fee"), v["at"], v.get("src", ""), v.get("src_url", "")))
    rows.sort(key=lambda x: -x[2])
    return rows


def conversion_page(a, b, rates, when):
    r = cross(rates, a, b)
    inv = 1 / r
    an, apl, acc, actry = CUR[a]
    bn, bpl, bcc, bctry = CUR[b]
    total = AMOUNT * r
    day = when.strftime("%-d %B %Y, %H:%M UTC")
    iso = when.strftime("%Y-%m-%d")
    rdig = 4 if r < 10 else 2
    sn, hn = SEARCH_NAME[a], SEARCH_HOME[b]
    lk = lakh_words(total, b)
    nice = fmt_home(total, b) + (f" ({lk})" if lk else "")
    title = f"{AMOUNT} {sn} to {hn} Today = {nice} | ExpatGuideME"
    desc = (f"{AMOUNT:,} {sn} ({a}) = {fmt_home(total, b, 2)} {bpl} today (1 {a} = {fmt(r, rdig)} {b}), updated {day}. "
            f"Table for 500, 2,500 and 5,000 {a}, and where to compare banks, exchanges and apps before you send.")
    rows = "".join(
        f"<tr><td>{fmt(x, 0)} {a}</td><td>{fmt_home(x * r, b, 2)} {b}</td></tr>" for x in (100, 500, 1000, 2000, 2500, 5000, 10000)
    )
    back = "".join(
        f"<tr><td>{fmt(x, 0)} {b}</td><td>{fmt(x * inv)} {a}</td></tr>" for x in (1000, 10000, 50000, 100000)
    )
    q1 = f"How much is {AMOUNT:,} {a} in {b} today?"
    a1 = (f"At today's market rate, {AMOUNT:,} {apl} ({a}) equals {fmt_home(total, b, 2)} {bpl} ({b}). "
          f"One {an} is worth {fmt(r, rdig)} {b}. The rate was last updated on {day}.")
    q2 = f"Will my family in {bctry} receive exactly {fmt(total)} {b}?"
    a2 = ("Usually a little less. Banks, exchange houses and transfer apps pay slightly below the market rate "
          "and some charge a fee, so compare what your family actually receives before you send.")
    q3 = f"Where can I get the best {a} to {b} rate?"
    a3 = (f"Open our send money comparison for {actry} to {bctry}. It lists banks, exchanges and wallets "
          "with each provider's own rate once it has been checked in its app, sorted by what your family receives.")
    # Rate over the last days (history.json + today).
    hist = rate_history(a, b, rates, when)
    trend_html, qa_extra = "", []
    if len(hist) >= 3:
        trows = []
        for i, (d, v) in enumerate(hist):
            prev = hist[i + 1][1] if i + 1 < len(hist) else None
            if prev:
                ch = (v - prev) / prev * 100
                arrow = "▲" if ch > 0.005 else ("▼" if ch < -0.005 else "•")
                chs = f'<span class="chg {"up" if ch > 0.005 else ("down" if ch < -0.005 else "")}">{arrow} {ch:+.2f}%</span>'
            else:
                chs = "–"
            label = d.strftime("%a %-d %b") + (" (latest)" if i == 0 else "")
            trows.append(f"<tr><td>{label}</td><td>{fmt(v, rdig)}</td><td>{fmt(AMOUNT * v)}</td><td>{chs}</td></tr>")
        oldest_d, oldest = hist[-1]
        hi_d, hi = max(hist, key=lambda x: x[1])
        lo_d, lo = min(hist, key=lambda x: x[1])
        span = (hist[0][0] - oldest_d).days
        diff = (r - oldest) / oldest * 100
        moved = "higher" if diff > 0 else "lower"
        q4 = f"Is the {a} to {b} rate going up or down?"
        a4 = (f"At the latest update 1 {a} = {fmt(r, rdig)} {b}. That is {abs(diff):.2f}% {moved} than {span} days ago "
              f"({oldest_d.strftime('%-d %B')}: {fmt(oldest, rdig)} {b}). In this period the best rate was {fmt(hi, rdig)} {b} "
              f"on {hi_d.strftime('%-d %B')} and the lowest was {fmt(lo, rdig)} {b} on {lo_d.strftime('%-d %B')}. "
              "Forex markets close at the weekend, so Saturday and Sunday usually repeat Friday's rate. "
              "Past rates do not tell you where the rate will go next.")
        qa_extra.append((q4, a4))
        trend_html = f"""
    <section aria-labelledby="trendTitle">
      <h2 id="trendTitle">{a} to {b} in the last {span} days</h2>
      <p>{a4}</p>
      <div class="table-scroll"><table class="summary-table trend-table">
        <thead><tr><th scope="col">Day</th><th scope="col">1 {a} in {b}</th><th scope="col">{AMOUNT:,} {a} in {b}</th><th scope="col">Change</th></tr></thead>
        <tbody>{"".join(trows)}</tbody>
      </table></div>
      <p class="disclaimer-note">Market closing rate for each day (UTC).</p>
    </section>"""

    # What your family receives with providers whose rate was checked in their app.
    prov = provider_rows(a, b)
    prov_html, best_line = "", ""
    if prov:
        bp = prov[0]
        bfee = "" if bp[3] is None else (", no fee" if float(bp[3]) == 0 else f", fee {fmt(float(bp[3]))} {a}")
        best_line = (f'<p class="best-line">Best app rate right now: <strong>{html_escape(bp[0])}</strong>. Your family receives '
                     f'<strong>{fmt_home(AMOUNT * bp[2], b)}</strong> for {AMOUNT:,} {a}{bfee}. '
                     f'<a href="#provTitle">' + (f'Compare {len(prov)} providers' if len(prov) > 1 else 'See details') + '</a></p>')
    if prov:
        best = prov[0]
        prow = []
        for name, url, pr, fee, at, src, src_url in prov[:8]:
            feet = "not checked" if fee is None else ("free" if float(fee) == 0 else f"{fmt(float(fee))} {a}")
            atd = _parse_ts(at)
            prow.append(f'<tr><td>{html_escape(name)}<br><small>1 {a} = {fmt(pr, rdig)} {b}'
                        f"{(' · ' + atd.strftime('%-d %b %H:%M UTC')) if atd else ''}</small></td>"
                        f"<td><strong>{fmt_home(AMOUNT * pr, b)}</strong></td><td>{feet}</td></tr>")
        srcs = sorted({(s1, u1) for *_, s1, u1 in prov if s1})
        src_txt = ", ".join(f'<a href="{u1}" rel="nofollow noopener" target="_blank">{html_escape(s1)}</a>' if u1 else html_escape(s1) for s1, u1 in srcs)
        q5 = f"Which provider gives the most {b} for {AMOUNT:,} {a}?"
        a5 = (f"Of the providers with a recent rate, {best[0]} paid the most: {fmt(best[2], rdig)} {b} for 1 {a}, "
              f"so {fmt_home(AMOUNT * best[2], b, 2)} {b} for {AMOUNT:,} {a}"
              + ("" if best[3] is None else (" with no fee" if float(best[3]) == 0 else f", with a fee of {fmt(float(best[3]))} {a}"))
              + ". A provider with a slightly lower rate but no fee can cost you less in total. Rates change during the day, so check the app before you send.")
        qa_extra.append((q5, a5))
        prov_html = f"""
    <section aria-labelledby="provTitle">
      <h2 id="provTitle">What your family receives for {AMOUNT:,} {a}</h2>
      <p>{a5}</p>
      <div class="table-scroll"><table class="summary-table prov-table">
        <thead><tr><th scope="col">Provider</th><th scope="col">Family receives ({b})</th><th scope="col">Fee</th></tr></thead>
        <tbody>{"".join(prow)}</tbody>
      </table></div>
      <p class="disclaimer-note">Provider rates{(" as reported by " + src_txt) if src_txt else " checked in each provider's app"}, with the time each was last updated; older rates are removed automatically. Any fee is usually added on top of the amount you send. <a href="/send-money.html#{acc}-{bcc}">See all providers</a>.</p>
    </section>"""

    all_qa = ((q1, a1), (q2, a2), (q3, a3), *qa_extra)
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": t}} for q, t in all_qa]}
    crumbs_ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
        {"@type": "ListItem", "position": 2, "name": "Exchange rates", "item": SITE_URL + "/exchange-rate.html"},
        {"@type": "ListItem", "position": 3, "name": f"{a} to {b}", "item": SITE_URL + conv_path(a, b)}]}
    faq_details = "".join(f'<details><summary>{q}</summary><div class="answer"><p>{t}</p></div></details>' for q, t in all_qa)
    related = [(a, y) for y in HOME if y != b] + [(x, b) for x in GULF if x != a]
    others = "".join(f'<li><a href="{conv_path(x, y)}">{AMOUNT:,} {x} to {y}</a></li>' for x, y in related)
    style = ("\n  <style>.chg.up{color:#0a7a3d}.chg.down{color:#b42318}.table-scroll{overflow-x:auto}"
             ".best-line{background:rgba(52,199,123,.12);border-radius:10px;padding:.6em .8em}.answer-sub{margin-top:-.4em}"
             ".prov-table small{color:var(--muted)}.prov-table td:nth-child(2){white-space:nowrap}</style>")
    meta = {"title": title, "description": desc, "path": conv_path(a, b), "active": "exchange", "en_only": True,
            "style": (f'<script type="application/ld+json">{json.dumps(faq, ensure_ascii=False)}</script>'
                      f'\n  <script type="application/ld+json">{json.dumps(crumbs_ld, ensure_ascii=False)}</script>' + style)}
    body = f"""
  <main id="main" tabindex="-1">
   <div class="wrap conv-page" data-updated="{iso}">
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/exchange-rate.html">Exchange rates</a> › {a} to {b}</nav>
    <h1>{AMOUNT:,} {sn} ({a}) to {hn} ({b}) today</h1>
    <p class="lead">{an} to {bn} at the market rate.</p>
    <p class="rate-stamp">{stamp_html(when)}</p>
    <section class="answer-box" aria-labelledby="ansQ">
      <h2 id="ansQ">{q1}</h2>
      <p class="answer-big"><strong>{AMOUNT:,} {a} = {fmt_home(total, b, 2)} {b}</strong></p>
      {f'<p class="answer-sub">That is about <strong>{lk} {bpl}</strong> at the market rate.</p>' if lk else ""}
      {best_line}
      <p>{a1} {a2}</p>
      <table class="summary-table">
        <caption>{an} to {bn} · {stamp_html(when)}</caption>
        <thead><tr><th scope="col">{apl.capitalize()}</th><th scope="col">{bpl.capitalize()}</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
      <div class="cta-row">
        <a class="btn btn-primary" href="/send-money.html#{acc}-{bcc}">Compare transfer rates to {bctry}</a>
        <a class="btn" href="/exchange-rate.html">Live converter</a>
      </div>
    </section>
{prov_html}{trend_html}
    <section aria-labelledby="backTitle">
      <h2 id="backTitle">{b} to {a}</h2>
      <table class="summary-table">
        <thead><tr><th scope="col">{bpl.capitalize()}</th><th scope="col">{apl.capitalize()}</th></tr></thead>
        <tbody>{back}</tbody>
      </table>
    </section>
    <section class="faq" id="faq" aria-labelledby="faqTitle">
      <h2 id="faqTitle">Frequently asked questions</h2>
      {faq_details}
    </section>
    <section aria-labelledby="moreTitle">
      <h2 id="moreTitle">Related conversions</h2>
      <ul class="conv-links">{others}</ul>
    </section>
    <p class="disclaimer-note">Market rate from {_rates_file().get("source", "open.er-api.com")}, for information only. It is not an offer from any bank or exchange company.</p>
   </div>
  </main>"""
    return meta, body


def conversion_pages():
    rates, when = load_rates()
    out = []
    for a, b in CONVERSIONS:
        meta, body = conversion_page(a, b, rates, when)
        html = (head(meta) + "\n" + header(meta["active"]) + "\n" + body + "\n" + footer(True)
                + '\n  <script src="/assets/site.js"></script>\n</body>\n</html>\n')
        with open(os.path.join(ROOT, "site", meta["path"].lstrip("/")), "w", encoding="utf-8") as f:
            f.write(static_forms(html))
        out.append({"path": meta["path"], "lastmod": when.strftime("%Y-%m-%d")})
    print("built", len(out), "conversion pages")
    return out


# ---------------------------------------------------------------------------
# End-of-service country pages: /end-of-service-saudi-arabia.html and friends (English only).
# The rules match the calculator on /end-of-service.html; the button opens it for that country.
# ---------------------------------------------------------------------------
EOS = {
    "sa": dict(slug="saudi-arabia", name="Saudi Arabia", adj="Saudi", cur="SAR", wage=5000,
               law="Articles 84 and 85 of the Saudi Labor Law",
               basis="your last full monthly wage, including fixed allowances such as housing and transport",
               rule="Half a month's wage for each of the first five years, then one full month's wage for each year after that. Part years count in proportion.",
               resign=[("Less than 2 years", "Nothing"), ("2 to less than 5 years", "One third"), ("5 to less than 10 years", "Two thirds"), ("10 years or more", "The full award")],
               resign_note="If your employer ends the contract or the contract simply expires, you get the full award. If you resign, Article 85 reduces it as shown.",
               pay="Within one week after the job ends, or within two weeks if you resigned.",
               official="https://www.hrsd.gov.sa/en/knowledge-centre/articles/317", official_name="Ministry of Human Resources (HRSD)",
               extra="The Ministry of Justice also has an official labour calculator, and you can check your contract and wage in Qiwa."),
    "ae": dict(slug="uae", name="the UAE", adj="UAE", cur="AED", wage=4000,
               law="Article 51 of the UAE Labour Law",
               basis="your basic salary only (not housing or other allowances)",
               rule="After at least one year of service: 21 days' basic salary for each of the first five years, then 30 days' basic salary for each year after that. Part years count in proportion. The total cannot be more than two years' wage.",
               resign=None, resign_note="Resigning does not reduce the gratuity in the UAE, as long as you have at least one year of service.",
               pay="Within 14 days after the contract ends.",
               official="https://www.mohre.gov.ae", official_name="Ministry of Human Resources and Emiratisation (MOHRE)", extra=""),
    "kw": dict(slug="kuwait", name="Kuwait", adj="Kuwait", cur="KWD", wage=400,
               law="Articles 51 and 53 of Kuwait Labour Law No. 6 of 2010",
               basis="your last full wage",
               rule="For monthly-paid workers: 15 days' wage for each of the first five years, then one month's wage for each year after that, up to 18 months' wage in total.",
               resign=[("Less than 3 years", "Nothing"), ("3 to less than 5 years", "Half"), ("5 to less than 10 years", "Two thirds"), ("10 years or more", "The full amount")],
               resign_note="If your employer ends the contract, you get the full amount. If you resign, Article 53 reduces it as shown.",
               pay="With your final settlement when the job ends.",
               official="https://www.manpower.gov.kw", official_name="Public Authority for Manpower (PAM)", extra=""),
    "qa": dict(slug="qatar", name="Qatar", adj="Qatar", cur="QAR", wage=3000,
               law="Article 54 of the Qatar Labour Law",
               basis="your basic wage",
               rule="After at least one year of service: at least three weeks' basic wage for each year, with part years paid in proportion. Your contract may give you more. There is no upper limit.",
               resign=None, resign_note="Resigning does not reduce the gratuity in Qatar.",
               pay="By the next working day after the job ends, with your final settlement.",
               official="https://www.mol.gov.qa", official_name="Ministry of Labour", extra=""),
    "om": dict(slug="oman", name="Oman", adj="Oman", cur="OMR", wage=400,
               law="Article 61 of the Oman Labour Law (2023)",
               basis="your basic wage",
               rule="At least one month's basic wage for each year of service. Service before 31 July 2023 is counted under the old law: 15 days' wage for each of the first three years, then one month for each year after. A savings fund for expats will replace gratuity by 19 July 2027 at the latest.",
               resign=None, resign_note="Resigning does not reduce the gratuity in Oman.",
               pay="With your final settlement when the job ends.",
               official="https://www.mol.gov.om", official_name="Ministry of Labour", extra=""),
    "bh": dict(slug="bahrain", name="Bahrain", adj="Bahrain", cur="BHD", wage=400,
               law="Article 116 of the Bahrain Labour Law",
               basis="your wage",
               rule="After at least one year of service: 15 days' wage for each of the first three years, then one month's wage for each year after that. Since 1 March 2024, the part earned from that date is paid to you by the Social Insurance Organization (SIO) instead of your employer.",
               resign=None, resign_note="Resigning does not reduce the gratuity in Bahrain.",
               pay="Your employer pays the part earned before 1 March 2024; you claim the part earned after that from the SIO.",
               official="https://www.sio.gov.bh", official_name="Social Insurance Organization (SIO)", extra=""),
}


def eos_amount(cc, w, y, resigned=False):
    """Award for whole years y on monthly wage w, using the same rules as the calculator."""
    if cc == "sa":
        full = 0.5 * w * min(y, 5) + w * max(y - 5, 0)
        if resigned:
            full *= 0 if y < 2 else (1 / 3 if y < 5 else (2 / 3 if y < 10 else 1))
        return full
    if cc == "ae":
        return 0 if y < 1 else min(21 / 30 * w * min(y, 5) + w * max(y - 5, 0), 24 * w)
    if cc == "kw":
        full = min(0.5 * w * min(y, 5) + w * max(y - 5, 0), 18 * w)
        if resigned:
            full *= 0 if y < 3 else (0.5 if y < 5 else (2 / 3 if y < 10 else 1))
        return full
    if cc == "qa":
        return 0 if y < 1 else 21 / 30 * w * y
    if cc == "om":
        return w * y  # service from 31 July 2023 onwards
    if cc == "bh":
        return 0 if y < 1 else 0.5 * w * min(y, 3) + w * max(y - 3, 0)
    return 0


def eos_country_page(cc, year):
    c = EOS[cc]
    path = f"/end-of-service-{c['slug']}.html"
    nm, cur, w = c["name"], c["cur"], c["wage"]
    disp = nm[0].upper() + nm[1:]
    title = f"End of Service Calculator {disp.replace('The UAE', 'UAE')} {year}: How Much Gratuity You Get | ExpatGuideME"
    desc = (f"Free end-of-service (gratuity) calculator and rules for {nm} in {year}: {c['rule'].split('.')[0].lower()}. "
            "Worked examples, resignation rules and when you must be paid.")[:300]
    has_res = bool(c["resign"])
    years = (3, 7, 12)
    ex_rows = []
    for y in years:
        cells = f"<td>{y} years</td><td>{fmt(eos_amount(cc, w, y))} {cur}</td>"
        if has_res:
            cells += f"<td>{fmt(eos_amount(cc, w, y, True))} {cur}</td>"
        ex_rows.append(f"<tr>{cells}</tr>")
    ex_head = "<th scope=\"col\">Service</th><th scope=\"col\">" + ("Contract ended by employer" if has_res else "Gratuity") + "</th>" + ("<th scope=\"col\">You resigned</th>" if has_res else "")
    y7 = eos_amount(cc, w, 7)
    if cc == "sa":
        walk = (f"For 7 years on a wage of {fmt(w, 0)} {cur}: the first 5 years give 5 × half a month = {fmt(2.5 * w, 0)} {cur}, "
                f"and the next 2 years give 2 × one month = {fmt(2 * w, 0)} {cur}. Total {fmt(y7, 0)} {cur}. "
                f"If you resigned, you would get two thirds of that: {fmt(eos_amount(cc, w, 7, True))} {cur}.")
    elif cc == "ae":
        walk = (f"For 7 years on a basic salary of {fmt(w, 0)} {cur}: the first 5 years give 5 × 21 days = 105 days, and the next 2 years give 2 × 30 days = 60 days. "
                f"165 days × ({fmt(w, 0)} ÷ 30) = {fmt(y7)} {cur}.")
    elif cc == "kw":
        walk = (f"For 7 years on a wage of {fmt(w, 0)} {cur}: 5 × 15 days = 2.5 months, plus 2 × one month = 2 months. "
                f"4.5 months × {fmt(w, 0)} = {fmt(y7)} {cur}. If you resigned, you would get two thirds: {fmt(eos_amount(cc, w, 7, True))} {cur}.")
    elif cc == "qa":
        walk = f"For 7 years on a basic wage of {fmt(w, 0)} {cur}: 7 × 21 days = 147 days × ({fmt(w, 0)} ÷ 30) = {fmt(y7)} {cur}, unless your contract gives more."
    elif cc == "om":
        walk = (f"For 7 years, all after 31 July 2023, on a basic wage of {fmt(w, 0)} {cur}: 7 × one month = {fmt(y7)} {cur}. "
                "If part of your service is before 31 July 2023, that part uses the old rate, so use the calculator.")
    else:
        walk = (f"For 7 years on a wage of {fmt(w, 0)} {cur}: 3 × 15 days = 1.5 months, plus 4 × one month = 4 months. "
                f"5.5 months × {fmt(w, 0)} = {fmt(y7)} {cur}. Part of it may be paid by the SIO.")
    res_html = ""
    if has_res:
        rr = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in c["resign"])
        res_html = f"""
    <section aria-labelledby="resT">
      <h2 id="resT">What if I resign?</h2>
      <p>{c['resign_note']}</p>
      <div class="table-scroll"><table class="summary-table"><thead><tr><th scope="col">Years of service when you resign</th><th scope="col">You get</th></tr></thead><tbody>{rr}</tbody></table></div>
    </section>"""
    qa = [
        (f"How is end of service calculated in {nm}?", f"Under {c['law']}: {c['rule']} It is worked out on {c['basis']}."),
        (f"Do I lose my gratuity if I resign in {nm}?", c["resign_note"] + (" " + "; ".join(f"{a}: {b.lower()}" for a, b in c["resign"]) + "." if has_res else "")),
        (f"How much gratuity for 7 years in {nm}?", walk),
        (f"When must my employer pay end of service in {nm}?", c["pay"]),
    ]
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
        {"@type": "ListItem", "position": 2, "name": "End of service", "item": SITE_URL + "/end-of-service.html"},
        {"@type": "ListItem", "position": 3, "name": disp, "item": SITE_URL + path}]}
    others = "".join(f'<li><a href="/end-of-service-{v["slug"]}.html">End of service in {v["name"]}</a></li>' for k, v in EOS.items() if k != cc)
    meta = {"title": title, "description": desc, "path": path, "active": "eos", "en_only": True,
            "style": (f'<script type="application/ld+json">{json.dumps(faq, ensure_ascii=False)}</script>'
                      f'\n  <script type="application/ld+json">{json.dumps(crumbs, ensure_ascii=False)}</script>'
                      "\n  <style>.table-scroll{overflow-x:auto}.eos-cta{margin:18px 0}</style>")}
    faq_html = "".join(f'<details><summary>{q}</summary><div class="answer"><p>{a}</p></div></details>' for q, a in qa)
    body = f"""
  <main id="main" tabindex="-1">
   <div class="wrap conv-page" data-updated="{datetime.date.today().isoformat()}">
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/end-of-service.html">End of service</a> › {disp}</nav>
    <h1>End of service calculator for {nm} ({year})</h1>
    <p class="lead">How much gratuity (end-of-service award) you get in {nm}, with worked examples and the official rules.</p>
    <section class="answer-box" aria-labelledby="ruleT">
      <h2 id="ruleT">The rule in one sentence</h2>
      <p><strong>{c['rule']}</strong></p>
      <p>It is worked out on {c['basis']}. Source: {c['law']}.</p>
      <div class="cta-row eos-cta"><a class="btn btn-primary" href="/end-of-service.html?cc={cc}">Calculate my end of service for {nm}</a></div>
    </section>
    <section aria-labelledby="exT">
      <h2 id="exT">Examples on a monthly wage of {fmt(w, 0)} {cur}</h2>
      <div class="table-scroll"><table class="summary-table"><thead><tr>{ex_head}</tr></thead><tbody>{"".join(ex_rows)}</tbody></table></div>
      <p>{walk}</p>
    </section>{res_html}
    <section aria-labelledby="payT">
      <h2 id="payT">When you must be paid</h2>
      <p>{c['pay']} If your employer does not pay, you can complain to the {c['official_name']}. {c['extra']}</p>
      <p><a href="{c['official']}" rel="noopener" target="_blank">Official information from the {c['official_name']}</a></p>
    </section>
    <section class="faq" id="faq" aria-labelledby="faqTitle">
      <h2 id="faqTitle">Frequently asked questions</h2>
      {faq_html}
    </section>
    <section aria-labelledby="moreTitle">
      <h2 id="moreTitle">Other Gulf countries</h2>
      <ul class="conv-links">{others}</ul>
      <p><a href="/legal-consult.html">Not sure your employer calculated it right? Ask an expert</a> · <a href="/vacation-calculator.html">Unused leave calculator</a></p>
    </section>
    <p class="disclaimer-note">An estimate for information only, not legal advice. Your contract, unpaid leave and court decisions can change the amount.</p>
   </div>
  </main>"""
    return meta, body


def eos_country_pages():
    year = datetime.datetime.now(datetime.timezone.utc).year
    out = []
    for cc in EOS:
        meta, body = eos_country_page(cc, year)
        html = (head(meta) + "\n" + header(meta["active"]) + "\n" + body + "\n" + footer(True)
                + '\n  <script src="/assets/site.js"></script>\n</body>\n</html>\n')
        with open(os.path.join(ROOT, "site", meta["path"].lstrip("/")), "w", encoding="utf-8") as f:
            f.write(static_forms(html))
        out.append({"path": meta["path"], "lastmod": datetime.date.today().isoformat()})
    print("built", len(out), "end-of-service country pages")
    return out


# ---------------------------------------------------------------------------
# One static English page per country for the family visa guide, built from
# _src/data/family_visa.json, so search engines can read the full guide
# (the main family-visa.html page loads it with JavaScript).
# ---------------------------------------------------------------------------
def visa_path(cc):
    return f"/family-visa-{EOS[cc]['slug']}.html"


def _li(items, tag="ul"):
    items = [x for x in (items or []) if x]
    if not items:
        return ""
    return f"<{tag}>" + "".join(f"<li>{html_escape(x)}</li>" for x in items) + f"</{tag}>"


def visa_section(cc, kind, e, nm):
    t = (e.get("text") or {}).get("en") or {}
    label = "Family residence visa" if kind == "family" else "Family visit visa"
    sid = kind
    parts = [f'<section class="visa-block" aria-labelledby="{sid}T"><h2 id="{sid}T">{label} in {nm}</h2>']
    if t.get("summary"):
        parts.append(f'<p class="answer-big-sm"><strong>{html_escape(t["summary"])}</strong></p>')
    blocks = [("Checklist: have these ready", _li(t.get("checklist"))), ("Who can apply", _li(t.get("who"))),
              ("Documents", _li(t.get("documents"))), ("Step by step", _li(t.get("steps"), "ol"))]
    if t.get("processing"):
        blocks.append(("Processing time", f"<p>{html_escape(t['processing'])}</p>"))
    if t.get("validity"):
        blocks.append(("How long it is valid", f"<p>{html_escape(t['validity'])}</p>"))
    blocks += [("After your family arrives", _li(t.get("after"), "ol")), ("Extension, renewal and overstay fines", _li(t.get("extend"))),
               ("Common mistakes", _li(t.get("mistakes"))), ("Good to know", _li(t.get("notes")))]
    fees = e.get("fees") or []
    if fees:
        rows = "".join(f"<tr><td>{html_escape(f['item'])}</td><td>{fmt(f['amount'], 0 if float(f['amount']).is_integer() else 2)} {f['currency']}</td></tr>" for f in fees)
        blocks.append(("Official government fees", f'<div class="table-scroll"><table class="summary-table"><thead><tr><th scope="col">Fee</th><th scope="col">Amount</th></tr></thead><tbody>{rows}</tbody></table></div>'))
    for h, b in blocks:
        if b:
            parts.append(f"<h3>{h}</h3>{b}")
    off = e.get("official") or []
    if off:
        parts.append("<h3>Where to apply (official)</h3><ul>" + "".join(
            f'<li><a href="{html_escape(o["url"])}" rel="noopener" target="_blank">{html_escape(o["name"])}</a></li>' for o in off) + "</ul>")
    when = _parse_ts(e.get("checked_at", ""))
    if when:
        parts.append(f'<p class="disclaimer-note">Checked against official government sources on {when.strftime("%-d %B %Y")}.</p>')
    parts.append("</section>")
    return "".join(parts), t


def visa_country_page(cc, year, data):
    nm, adj = EOS[cc]["name"], EOS[cc]["adj"]
    the = "the UAE" if cc == "ae" else nm
    disp = "UAE" if cc == "ae" else nm
    path = visa_path(cc)
    c = (data.get("countries") or {}).get(cc) or {}
    secs, qa = [], []
    for kind in ("family", "visit"):
        e = c.get(kind)
        if not e:
            continue
        h, t = visa_section(cc, kind, e, the)
        secs.append(h)
        lab = "family visa" if kind == "family" else "family visit visa"
        if t.get("steps"):
            qa.append((f"How do I apply for a {lab} in {the}?", " ".join(f"{i + 1}. {x}" for i, x in enumerate(t["steps"][:8]))))
        if t.get("documents"):
            qa.append((f"What documents are needed for a {lab} in {the}?", " ".join(t["documents"][:8])))
        if t.get("who"):
            qa.append((f"Who can get a {lab} in {the}?", " ".join(t["who"][:6])))
    if not secs:
        return None, None
    title = f"{disp} Family Visa {year}: Documents, Steps & Fees (Residence + Visit) | ExpatGuideME"
    first = ((c.get("family") or c.get("visit") or {}).get("text") or {}).get("en", {}).get("summary", "")
    desc = (f"How to bring your family to {the} in {year}: who can apply, documents, step-by-step process, official fees, "
            "and the family visit visa. Simple English, from official government sources.")[:300]
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL + "/"},
        {"@type": "ListItem", "position": 2, "name": "Family visa", "item": SITE_URL + "/family-visa.html"},
        {"@type": "ListItem", "position": 3, "name": disp, "item": SITE_URL + path}]}
    others = "".join(f'<li><a href="{visa_path(k)}">Family visa in {"the UAE" if k == "ae" else v["name"]}</a></li>' for k, v in EOS.items() if k != cc)
    toc = "".join(f'<a class="btn" href="#{k}T">{"Family residence visa" if k == "family" else "Family visit visa"}</a>' for k in ("family", "visit") if c.get(k))
    meta = {"title": title, "description": html_escape(desc), "path": path, "active": "visa", "en_only": True,
            "style": (f'<script type="application/ld+json">{json.dumps(faq, ensure_ascii=False)}</script>'
                      f'\n  <script type="application/ld+json">{json.dumps(crumbs, ensure_ascii=False)}</script>'
                      "\n  <style>.table-scroll{overflow-x:auto}.visa-block{margin-top:28px}.visa-block h3{margin-top:20px}"
                      ".visa-block li{margin:6px 0}</style>")}
    body = f"""
  <main id="main" tabindex="-1">
   <div class="wrap conv-page" data-updated="{datetime.date.today().isoformat()}">
    <nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a> › <a href="/family-visa.html">Family visa</a> › {disp}</nav>
    <h1>{disp} family visa and family visit visa guide ({year})</h1>
    <p class="lead">How an expat worker can bring a wife or husband, children or parents to {the}: who can apply, documents, steps, official fees and what to do after arrival. Written in simple English from official government sources.</p>
    <section class="answer-box" aria-labelledby="sumT">
      <h2 id="sumT">In short</h2>
      <p>{html_escape(first)}</p>
      <div class="cta-row">{toc}<a class="btn btn-primary" href="/family-visa.html">Read this guide in your language</a></div>
    </section>
    {"".join(secs)}
    <section aria-labelledby="moreTitle">
      <h2 id="moreTitle">Other Gulf countries</h2>
      <ul class="conv-links">{others}</ul>
      <p><a href="/family-cost.html">Monthly cost of living for a family</a> · <a href="/end-of-service-{EOS[cc]['slug']}.html">End of service in {the}</a> · <a href="/id-residency.html">ID and residency</a></p>
    </section>
    <p class="disclaimer-note">Information only, not legal advice. Rules and fees change; always confirm on the official portal before you pay.</p>
   </div>
  </main>"""
    return meta, body


def visa_country_pages():
    year = datetime.datetime.now(datetime.timezone.utc).year
    data = visa_data() if callable(globals().get("visa_data")) else {}
    out = []
    for cc in EOS:
        meta, body = visa_country_page(cc, year, data)
        if not meta:
            continue
        html = (head(meta) + "\n" + header(meta["active"]) + "\n" + body + "\n" + footer(True)
                + '\n  <script src="/assets/site.js"></script>\n</body>\n</html>\n')
        name = meta["path"].lstrip("/")
        with open(os.path.join(ROOT, "site", name), "w", encoding="utf-8") as f:
            f.write(static_forms(html))
        out.append({"file": name, "path": meta["path"], "lastmod": datetime.date.today().isoformat()})
    print("built", len(out), "family visa country pages")
    return out


if __name__ == "__main__":
    build()
