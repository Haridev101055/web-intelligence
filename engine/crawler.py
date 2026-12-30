"""
Web Intelligence — polite, prioritised website crawler.

The crawler does not blindly scrape every link.  Starting from the home
page it discovers internal links, classifies them into page types
(about, contact, team, leadership, services, partners, clients …) and
visits only the most valuable pages first, within the ``max_pages``
budget.  robots.txt rules and a small politeness delay are respected.
"""
from __future__ import annotations

import os
import re
import time
import urllib.parse as up

from .page import Page
from .fetch import FetchError, RobotsPolicy, fetch_url, normalize_site_url, origin_of

CRAWL_DELAY = float(os.environ.get("WEBINTEL_CRAWL_DELAY", "0.2") or 0.2)

# --------------------------------------------------------------------------
# Page classification
# --------------------------------------------------------------------------
PAGE_PRIORITY = {
    "home": 100, "about": 92, "contact": 90, "services": 84, "team": 82,
    "leadership": 82, "partners": 78, "clients": 78, "products": 72,
    "case-studies": 64, "pricing": 56, "careers": 46, "blog": 40,
    "legal": 4, "other": 8,
}

_PAGE_RULES = [
    ("leadership", r"\b(leadership|leaders|executive|executives|board|directors?|management\s+team)\b"),
    ("team", r"\b(team|people|staff|employees|our[-_\s]?people|meet[-_\s]?the[-_\s]?team|faculty|members)\b"),
    ("partners", r"\b(partners?|partnerships?|alliances?|partner[-_\s]?program(?:me)?|technology[-_\s]?partners?|resellers?)\b"),
    ("clients", r"\b(clients?|customers?|our[-_\s]?clients|testimonials?|references)\b"),
    ("case-studies", r"\b(case[-_\s]?stud(?:y|ies)|success[-_\s]?stor(?:y|ies)|portfolio|our[-_\s]?work|projects?)\b"),
    ("contact_placeholder", r"^$"),  # (kept for readability of the rule order)
    ("contact", r"\b(contact|contact[-_\s]?us|get[-_\s]?in[-_\s]?touch|reach[-_\s]?us|locations?|offices?|enquir(?:y|ies)|inquir(?:y|ies))\b"),
    ("about", r"\b(about|about[-_\s]?us|who[-_\s]?we[-_\s]?are|our[-_\s]?story|company|mission|overview)\b"),
    ("services", r"\b(services?|solutions?|what[-_\s]?we[-_\s]?do|capabilities|offerings|expertise|practice[-_\s]?areas?)\b"),
    ("products", r"\b(products?|platform|our[-_\s]?platform|pricing|plans)\b"),
    ("careers", r"\b(careers?|jobs?|join[-_\s]?us|join[-_\s]?our[-_\s]?team|hiring|vacancies|open[-_\s]?roles)\b"),
    ("blog", r"\b(blog|news|insights?|articles?|press|media|resources|events)\b"),
    ("legal", r"\b(privacy|terms|legal|cookie|cookies|gdpr|policy|policies|disclaimer|accessibility)\b"),
]

_ASSET_EXT_RE = re.compile(
    r"\.(?:jpe?g|png|gif|svg|webp|avif|ico|css|js|mjs|json|xml|rss|atom|pdf|zip|rar|7z|"
    r"gz|tgz|tar|mp3|mp4|m4a|mov|avi|webm|wav|ogg|woff2?|ttf|eot|otf|ppt|pptx|doc|docx|"
    r"xls|xlsx|csv|exe|dmg|apk|ics|txt)\b",
    re.IGNORECASE,
)
_SKIP_PATH_RE = re.compile(
    r"/(?:login|log-in|signin|sign-in|signup|sign-up|register|logout|cart|checkout|"
    r"account|my-account|wp-admin|wp-login|wp-json|wp-content|search|feed|xmlrpc\.php|"
    r"cdn-cgi|amp|category|categories|tag|tags|author|authors|paged?)(?:/|$|\?)",
    re.IGNORECASE,
)
MAX_PATH_DEPTH = 3      # /a/b/c is fine, /a/b/c/d is usually noise
MAX_PER_TYPE = 2        # crawl at most 2 pages of the same type (about x2, team x2 ...)
MAX_OTHER = 2           # unclassified pages are crawled only as low-priority filler
_TRACKING_PARAM_RE = re.compile(r"^(?:utm_|fbclid|gclid|mc_cid|mc_eid|ref$|referrer$)", re.IGNORECASE)


def classify_page(url: str, hint: str = "") -> str:
    """Classify a URL (plus optional anchor text / title hint) into a page type."""
    try:
        path = (up.urlsplit(url).path or "").lower()
    except ValueError:
        path = ""
    slug = re.sub(r"[-_/]+", " ", path).strip()
    if not slug or slug == "" and path in ("/", ""):
        return "home"
    text = f"{slug} {hint or ''}".lower()
    for name, pattern in _PAGE_RULES:
        if name == "contact_placeholder":
            continue
        if re.search(pattern, text):
            return name
    return "other"


def _same_site(url: str, base: str) -> bool:
    """True when both URLs share the same host (www-insensitive).

    Sub-domains (docs.example.com, blog.example.com …) are deliberately
    treated as different sites: they are usually separate products/apps and
    would waste the crawl budget."""
    try:
        a = (up.urlsplit(url).hostname or "").lower().lstrip(".")
        b = (up.urlsplit(base).hostname or "").lower().lstrip(".")
    except ValueError:
        return False
    if not a or not b:
        return False
    a = a[4:] if a.startswith("www.") else a
    b = b[4:] if b.startswith("www.") else b
    return a == b


def _dedupe_key(url: str) -> str:
    p = up.urlsplit(url)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = (p.path or "/").rstrip("/") or "/"
    return f"{host}{path}"


def normalize_link(base_url: str, href: str) -> str | None:
    """Resolve an anchor href against the page and keep only clean http(s) links."""
    href = (href or "").strip()
    if not href:
        return None
    low = href.lower()
    if low.startswith(("#", "javascript:", "mailto:", "tel:", "sms:", "data:", "whatsapp:", "tg:")):
        return None
    try:
        absolute = up.urljoin(base_url, href)
        parts = up.urlsplit(absolute)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    if not parts.hostname:
        return None
    # strip fragment + tracking params; drop query entirely for stable de-duplication
    query = [(k, v) for k, v in up.parse_qsl(parts.query, keep_blank_values=True)
             if not _TRACKING_PARAM_RE.match(k or "")]
    if query:
        # keep only pagination-ish params; everything else is noise for a crawl budget
        query = [(k, v) for k, v in query if k.lower() in ("page", "p", "pg")]
    return up.urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path or "/",
                          up.urlencode(query), ""))


def _path_depth(url: str) -> int:
    try:
        path = up.urlsplit(url).path or "/"
    except ValueError:
        return 99
    return len([seg for seg in path.split("/") if seg])


def short_url(url: str, base: str = "") -> str:
    """Compact form for log lines: path only when same-site."""
    if base and _same_site(url, base):
        p = up.urlsplit(url)
        return (p.path or "/") + (("?" + p.query) if p.query else "")
    try:
        p = up.urlsplit(url)
        return (p.hostname or "") + (p.path or "")
    except ValueError:
        return url


# --------------------------------------------------------------------------
# Crawl
# --------------------------------------------------------------------------
def crawl_site(start_url: str, max_pages: int = 12, emit=None,
               respect_robots: bool = True, delay: float | None = None) -> dict:
    """Crawl a site. Returns {"pages", "links_discovered", "home_headers"}.

    Raises FetchError when the homepage itself cannot be fetched.
    """
    emit = emit or (lambda kind, msg: None)
    delay = CRAWL_DELAY if delay is None else delay
    max_pages = max(1, min(int(max_pages or 12), 40))

    url = normalize_site_url(start_url)
    emit("info", f"Fetching homepage {url}")
    home_html, home_headers = fetch_url(url)
    home = Page(url, home_html, page_type="home")
    emit("ok", f"Homepage fetched — {len(home.text.split()):,} words, {len(home.links)} links")

    origin = origin_of(url)
    robots = RobotsPolicy.for_origin(origin) if respect_robots else RobotsPolicy("")
    if robots.active:
        emit("info", "robots.txt found — respecting its crawl rules")

    pages = [home]
    seen = {_dedupe_key(url)}
    discovered: dict[str, tuple[str, str, int]] = {}
    all_internal: set[str] = set()

    def consider(page: Page) -> None:
        for link in page.links:
            target = normalize_link(page.url, link.get("href", ""))
            if not target or not _same_site(target, url):
                continue
            key = _dedupe_key(target)
            all_internal.add(key)
            if key in seen or key in discovered:
                continue
            path = up.urlsplit(target).path or ""
            if _ASSET_EXT_RE.search(path) or _SKIP_PATH_RE.search(path):
                continue
            if _path_depth(target) > MAX_PATH_DEPTH:
                continue
            ptype = classify_page(target, link.get("text", ""))
            if ptype == "legal":
                continue  # never worth the crawl budget
            discovered[key] = (target, ptype, PAGE_PRIORITY.get(ptype, 10))

    consider(home)
    discovered_keys = set(discovered)
    emit("info", f"{len(all_internal)} internal links found — {len(discovered)} useful candidates")

    def _order(items):
        return sorted(items, key=lambda t: (-t[2], _path_depth(t[0]), len(t[0])))

    pending = _order(list(discovered.values()))

    # preview of what the diversity caps will actually let through
    _plan_tc: dict[str, int] = {}
    _plan_oc = 0
    _plan: list[str] = []
    for _t, _pt, _p in pending:
        if _pt == "other":
            if _plan_oc >= MAX_OTHER:
                continue
            _plan_oc += 1
        else:
            if _plan_tc.get(_pt, 0) >= MAX_PER_TYPE:
                continue
            _plan_tc[_pt] = _plan_tc.get(_pt, 0) + 1
        _plan.append(_pt)
        if len(_plan) >= max_pages:
            break
    plan = ", ".join(_plan)
    if plan:
        emit("info", f"Crawl plan: {plan}")

    type_counts: dict[str, int] = {}
    other_count = 0

    def _allowed(ptype: str) -> bool:
        if ptype == "other":
            return other_count < MAX_OTHER
        return type_counts.get(ptype, 0) < MAX_PER_TYPE

    i = 0
    while i < len(pending) and len(pages) < max_pages:
        target, ptype, _prio = pending[i]
        i += 1
        if _dedupe_key(target) in seen:
            continue
        if not _allowed(ptype):
            continue  # diversity cap — keep the budget for other page types
        if not robots.can_fetch(target):
            emit("warn", f"robots.txt disallows {short_url(target, url)} — skipped")
            continue
        if delay:
            time.sleep(delay)
        try:
            html, _headers = fetch_url(target)
        except FetchError as err:
            emit("warn", f"Skipped {short_url(target, url)} — {err}")
            continue
        page = Page(target, html, page_type=ptype)
        if ptype == "other":
            page.page_type = classify_page(page.url, page.title)
        pages.append(page)
        seen.add(_dedupe_key(target))
        if ptype == "other":
            other_count += 1
        else:
            type_counts[ptype] = type_counts.get(ptype, 0) + 1
        emit("ok", f"Fetched {short_url(target, url)} — {ptype} page")

        # opportunistically discover links from this page too (still prioritised)
        before = set(discovered)
        consider(page)
        fresh = [v for k, v in discovered.items() if k not in before]
        if fresh:
            pending.extend(_order(fresh))

    emit("info", f"Crawl finished — {len(pages)} page(s) analysed")
    return {
        "pages": pages,
        "links_discovered": max(len(all_internal), len(pages)),
        "home_headers": home_headers,
    }
