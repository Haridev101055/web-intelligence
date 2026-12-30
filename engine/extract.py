"""
Web Intelligence — entity extraction layer.

Everything here is deterministic, evidence-based extraction from the pages
the crawler already fetched.  Every returned record carries:
    value / name, confidence (0–1), source_url, extracted_at, plus
    supporting context (evidence snippet, label, validation notes).

Extractors:
    emails, phones, social profiles, company profile, addresses,
    people / decision-makers, partner & client relationships,
    services, technology fingerprint.
"""
from __future__ import annotations

import datetime as _dt
import re
import urllib.parse

from .page import Page, iter_jsonld_nodes, ld_types


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def confidence_status(conf: float) -> str:
    """Map a confidence score to a UI status bucket."""
    if conf >= 0.9:
        return "high"
    if conf >= 0.68:
        return "likely"
    return "review"


# ==========================================================================
# EMAILS
# ==========================================================================
EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+\-])"
    r"([A-Za-z0-9][A-Za-z0-9._%+\-]{0,63}"
    r"@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z]{2,24}){1,3})"
    r"(?![A-Za-z0-9])"
)

_EMAIL_BAD_TLDS = {
    "png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js", "json", "xml",
    "pdf", "zip", "mp4", "webm", "ico", "woff", "woff2", "ttf", "eot", "map",
    "html", "php", "asp", "aspx",
}

_FREEMAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "ymail.com",
    "outlook.com", "hotmail.com", "live.com", "icloud.com", "me.com",
    "proton.me", "protonmail.com", "aol.com", "zoho.com", "rediffmail.com",
    "mail.com", "gmx.com",
}

_DISPOSABLE = {
    "mailinator.com", "tempmail.com", "guerrillamail.com", "10minutemail.com",
    "sharklasers.com", "trashmail.com", "yopmail.com", "throwawaymail.com",
}

_EMAIL_LOCAL_LABELS = {
    "info": "General enquiries", "hello": "General enquiries",
    "contact": "General enquiries", "contactus": "General enquiries",
    "enquiry": "General enquiries", "enquiries": "General enquiries",
    "inquiry": "General enquiries", "inquiries": "General enquiries",
    "general": "General enquiries", "office": "General enquiries",
    "team": "General enquiries", "connect": "General enquiries",
    "reach": "General enquiries", "hi": "General enquiries",
    "sales": "Sales", "sales1": "Sales", "salesin": "Sales",
    "business": "Business development", "bd": "Business development",
    "partnerships": "Partnerships", "partnership": "Partnerships",
    "partners": "Partnerships", "partner": "Partnerships",
    "support": "Customer support", "help": "Customer support",
    "helpdesk": "Customer support", "customercare": "Customer support",
    "care": "Customer support", "service": "Customer support",
    "services": "Customer support", "cs": "Customer support",
    "careers": "Careers / HR", "career": "Careers / HR", "hr": "Careers / HR",
    "jobs": "Careers / HR", "job": "Careers / HR", "recruiting": "Careers / HR",
    "recruitment": "Careers / HR", "talent": "Careers / HR", "cv": "Careers / HR",
    "press": "Press & media", "media": "Press & media", "pr": "Press & media",
    "communications": "Press & media", "marketing": "Marketing",
    "billing": "Billing & finance", "accounts": "Billing & finance",
    "account": "Billing & finance", "finance": "Billing & finance",
    "payments": "Billing & finance", "invoice": "Billing & finance",
    "admin": "Administration", "administrator": "Administration",
    "noreply": "Automated (no-reply)", "no-reply": "Automated (no-reply)",
    "donotreply": "Automated (no-reply)",
    "legal": "Legal & compliance", "privacy": "Legal & compliance",
    "dpo": "Legal & compliance", "compliance": "Legal & compliance",
    "grievance": "Legal & compliance", "grievances": "Legal & compliance",
    "security": "Technical", "abuse": "Technical", "postmaster": "Technical",
    "webmaster": "Technical", "it": "Technical",
}

_EMAIL_SYNTAX_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}$")


def _deobfuscate(text: str) -> str:
    """Turn 'name [at] domain [dot] com' style text into real addresses."""
    t = re.sub(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", "@", text, flags=re.I)
    t = re.sub(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", ".", t, flags=re.I)
    return t


def _email_label(local: str) -> str:
    low = local.lower()
    if low in _EMAIL_LOCAL_LABELS:
        return _EMAIL_LOCAL_LABELS[low]
    core = re.split(r"[+._\-]", low)[0]
    if core in _EMAIL_LOCAL_LABELS:
        return _EMAIL_LOCAL_LABELS[core]
    return "General contact"


def _valid_email(addr: str) -> bool:
    addr = addr.strip().strip(".,;:()<>\"'")
    if not _EMAIL_SYNTAX_RE.match(addr):
        return False
    local, _, domain = addr.partition("@")
    if ".." in local or ".." in domain or local.startswith(".") or local.endswith("."):
        return False
    if "." not in domain:
        return False
    tld = domain.rsplit(".", 1)[-1].lower()
    if tld in _EMAIL_BAD_TLDS:
        return False
    return True


def extract_emails(pages: list[Page], site_domain: str = "") -> list[dict]:
    now = now_iso()
    found: dict[str, dict] = {}

    def add(raw: str, conf: float, source_url: str, via: str) -> None:
        addr = raw.strip().strip(".,;:()<>\"'").lower()
        if not _valid_email(addr):
            return
        local, _, domain = addr.partition("@")
        rec = found.get(addr)
        if rec is None:
            rec = {
                "kind": "email",
                "value": addr,
                "label": _email_label(local),
                "status": "likely",
                "confidence": conf,
                "source_url": source_url,
                "alt_sources": [],
                "extracted_at": now,
                "evidence": via,
            }
            found[addr] = rec
        else:
            if source_url and source_url not in rec["alt_sources"] and source_url != rec["source_url"]:
                rec["alt_sources"].append(source_url)
            if conf > rec["confidence"]:
                rec["confidence"] = conf
                rec["source_url"] = source_url
                rec["evidence"] = via

    for page in pages:
        # 1. mailto links — strongest signal
        for addr in page.mailto_links():
            add(addr, 0.97, page.url, "mailto: link")
        # 2. JSON-LD structured data
        for node in iter_jsonld_nodes([page]):
            for key in ("email", "contactEmail"):
                val = node.get(key)
                if isinstance(val, str) and "@" in val:
                    add(val.replace("mailto:", ""), 0.95, page.url, "JSON-LD structured data")
            cp = node.get("contactPoint")
            for cpn in (cp if isinstance(cp, list) else [cp] if cp else []):
                if isinstance(cpn, dict) and isinstance(cpn.get("email"), str):
                    add(cpn["email"].replace("mailto:", ""), 0.94, page.url, "JSON-LD contactPoint")
        # 3. visible text
        text = _deobfuscate(page.text)
        for m in EMAIL_RE.finditer(text):
            conf = 0.86 if page.page_type == "contact" else (
                0.78 if page.page_type in ("about", "team", "leadership") else 0.70
            )
            add(m.group(1), conf, page.url, f"text on {page.page_type} page")

    out = list(found.values())
    for rec in out:
        addr = rec["value"]
        domain = addr.partition("@")[2].lower()
        rec["validation"] = {
            "syntax_ok": True,
            "domain_matches_website": bool(site_domain) and (
                domain == site_domain or domain.endswith("." + site_domain)
            ),
            "freemail": domain in _FREEMAIL,
            "disposable": domain in _DISPOSABLE,
        }
        note = ["syntax valid"]
        if rec["validation"]["domain_matches_website"]:
            note.append("matches website domain")
        elif rec["validation"]["freemail"]:
            note.append("free-mail domain")
        else:
            note.append("external domain")
        rec["validation"]["note"] = " · ".join(note)
        rec["status"] = confidence_status(rec["confidence"])

    out.sort(key=lambda r: (-r["confidence"], r["value"]))
    return out


# ==========================================================================
# PHONES
# ==========================================================================
_PHONE_CANDIDATE_RE = re.compile(r"(?<![\w.])(\+?\d[\d\s().\-]{6,20}\d)(?![\w])")
_PHONE_CONTEXT_RE = re.compile(
    r"(phone|tele?phone|call(\s+us)?|tel|mobile|mob\b|ph\b|whatsapp|toll[\s-]?free|"
    r"helpline|support|reach(\s+us)?|dial|contact(\s+number)?|hotline|fax)[^\n]{0,30}$",
    re.I,
)
_YEAR_RANGE_RE = re.compile(r"^(?:19|20)\d{2}\s*[-–—]\s*(?:(?:19|20)\d{2}|\d{2})$")
_DATE8_RE = re.compile(r"^(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])$")
_BAD_PHONE_CONTEXT = re.compile(
    r"(gst|cin|isbn|issn|registration|reg\.?\s*no|licen[cs]e|pin\s*code|zip|"
    r"invoice|order|ticket|account|policy|patent|serial|model)\s*(no\.?|number|#|:)?\s*$",
    re.I,
)


def _valid_phone(cand: str) -> tuple[str, str] | None:
    """Return (display, digits) if the candidate looks like a phone number."""
    cand = _clean(cand).strip(" .-–—()")
    if not (7 <= len(cand) <= 24):
        return None
    if "/" in cand or "–" in cand or "—" in cand:
        return None
    digits = re.sub(r"\D", "", cand)
    if not (8 <= len(digits) <= 15):
        return None
    if _YEAR_RANGE_RE.match(cand) or _DATE8_RE.match(digits):
        return None
    if re.fullmatch(r"(?:19|20)\d{2}[\s.]+(?:19|20)\d{2}", cand):
        return None
    # too many separators → probably a date or an id
    seps = len(re.findall(r"[.\-]", cand))
    if seps > 4:
        return None
    return cand, digits


def _phone_label(cand: str, context_before: str, context_after: str, digits: str) -> tuple[str, float]:
    ctx = (context_before[-48:] + " " + context_after[:24]).lower()
    if re.search(r"\bfax\b", ctx):
        return "Fax", 0.8
    if "whatsapp" in ctx:
        return "WhatsApp", 0.84
    if re.search(r"\b(mobile|mob|cell)\b", ctx):
        return "Mobile", 0.86
    if re.match(r"^(?:1[\s\-]?)?(?:800|888|877|866|855|1800|1860)", digits) and len(digits) >= 10:
        return "Toll-free", 0.86
    if _PHONE_CONTEXT_RE.search(context_before[-40:]):
        return "Office phone", 0.86
    return "Phone", 0.0  # confidence decided by caller


def extract_phones(pages: list[Page]) -> list[dict]:
    now = now_iso()
    found: dict[str, dict] = {}

    def add(display: str, digits: str, label: str, conf: float, source_url: str, via: str) -> None:
        key = digits[-10:]
        rec = found.get(key)
        if rec is None:
            rec = {
                "kind": "phone",
                "value": display,
                "label": label,
                "status": "likely",
                "confidence": conf,
                "source_url": source_url,
                "alt_sources": [],
                "extracted_at": now,
                "evidence": via,
                "digits": digits,
            }
            found[key] = rec
        else:
            if source_url and source_url not in rec["alt_sources"] and source_url != rec["source_url"]:
                rec["alt_sources"].append(source_url)
            if conf > rec["confidence"]:
                rec["confidence"] = conf
                rec["source_url"] = source_url
                rec["evidence"] = via
            # prefer the prettier formatting (spaces / parentheses) for the
            # same number, and a contextual label over the generic one.
            if len(display) > len(rec["value"]):
                rec["value"] = display
            if rec["label"] == "Phone" and label != "Phone":
                rec["label"] = label

    for page in pages:
        # tel: links — strongest signal
        for raw in page.tel_links():
            cleaned = urllib.parse.unquote(raw).strip()
            got = _valid_phone(cleaned)
            if got:
                add(got[0], got[1], "Phone", 0.96, page.url, "tel: link")
        # JSON-LD telephone
        for node in iter_jsonld_nodes([page]):
            tel = node.get("telephone")
            if isinstance(tel, str):
                got = _valid_phone(tel)
                if got:
                    add(got[0], got[1], "Phone", 0.94, page.url, "JSON-LD structured data")
        # visible text
        segs = _page_segments(page)
        for seg in segs:
            for m in _PHONE_CANDIDATE_RE.finditer(seg):
                cand = m.group(1)
                got = _valid_phone(cand)
                if not got:
                    continue
                before = seg[max(0, m.start() - 48):m.start()]
                after = seg[m.end():m.end() + 24]
                if _BAD_PHONE_CONTEXT.search(before):
                    continue
                label, ctx_conf = _phone_label(got[0], before, after, got[1])
                if ctx_conf:
                    conf = ctx_conf
                    via = f"text on {page.page_type} page (labelled “{label}”)"
                elif page.page_type == "contact":
                    conf = 0.72
                    via = "text on contact page"
                elif page.page_type in ("home",):
                    conf = 0.55
                    via = "text on homepage"
                else:
                    continue
                add(got[0], got[1], label, conf, page.url, via)

    out = list(found.values())
    for rec in out:
        digits = rec.pop("digits")
        rec["validation"] = {
            "digits": len(digits),
            "note": f"{len(digits)} digits · format valid" if 8 <= len(digits) <= 15 else "check format",
        }
        rec["status"] = confidence_status(rec["confidence"])
    out.sort(key=lambda r: (-r["confidence"], r["value"]))
    return out


# ==========================================================================
# SOCIAL PROFILES
# ==========================================================================
_SOCIALS = [
    (("linkedin.com",), "LinkedIn"),
    (("twitter.com", "x.com"), "X (Twitter)"),
    (("facebook.com", "fb.com"), "Facebook"),
    (("instagram.com",), "Instagram"),
    (("youtube.com", "youtu.be"), "YouTube"),
    (("github.com",), "GitHub"),
    (("tiktok.com",), "TikTok"),
    (("pinterest.com", "pin.it"), "Pinterest"),
    (("medium.com",), "Medium"),
    (("behance.net",), "Behance"),
    (("dribbble.com",), "Dribbble"),
    (("threads.net",), "Threads"),
    (("t.me", "telegram.me"), "Telegram"),
    (("wa.me", "whatsapp.com"), "WhatsApp"),
    (("discord.gg", "discord.com"), "Discord"),
    (("vimeo.com",), "Vimeo"),
    (("crunchbase.com",), "Crunchbase"),
    (("glassdoor.com",), "Glassdoor"),
]

_SOCIAL_SHARE_RE = re.compile(
    r"/(share|sharearticle|sharer|intent|sharearticle|submit|dialog/share|pin/create)", re.I
)


def _social_platform(url: str) -> str | None:
    try:
        p = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    for suffixes, name in _SOCIALS:
        for sfx in suffixes:
            if host == sfx or host.endswith("." + sfx):
                return name
    return None


def extract_socials(pages: list[Page]) -> list[dict]:
    now = now_iso()
    found: dict[str, dict] = {}

    def add(url: str, conf: float, source_url: str, via: str) -> None:
        url = url.strip().rstrip(").,;'\"")
        if not url.lower().startswith(("http://", "https://")):
            return
        if _SOCIAL_SHARE_RE.search(url):
            return
        platform = _social_platform(url)
        if not platform:
            return
        key = url.lower().rstrip("/")
        if key in found:
            return
        # one profile per platform keeps the report clean
        if any(r["platform"] == platform for r in found.values()):
            return
        kind = "page"
        try:
            path = urllib.parse.urlsplit(url).path.lower()
        except ValueError:
            path = ""
        if platform == "LinkedIn":
            if "/company/" in path:
                kind = "company"
            elif "/in/" in path or "/pub/" in path:
                kind = "person"
        elif platform in ("X (Twitter)", "Instagram", "Threads"):
            kind = "profile"
        found[key] = {
            "platform": platform,
            "url": url,
            "kind": kind,
            "confidence": conf,
            "status": confidence_status(conf),
            "source_url": source_url,
            "extracted_at": now,
            "evidence": via,
        }

    for page in pages:
        for link in page.links:
            href = link["href"].strip()
            if href.lower().startswith(("http://", "https://")):
                add(href, 0.92, page.url, "link on website")
        for node in iter_jsonld_nodes([page]):
            same = node.get("sameAs")
            if isinstance(same, str):
                same = [same]
            if isinstance(same, list):
                for u in same:
                    if isinstance(u, str):
                        add(u, 0.96, page.url, "JSON-LD sameAs")

    out = list(found.values())
    out.sort(key=lambda r: (-r["confidence"], r["platform"]))
    return out[:14]


# ==========================================================================
# COMPANY PROFILE
# ==========================================================================
_ORG_TYPES = {
    "organization", "corporation", "localbusiness", "website", "onlinestore",
    "store", "restaurant", "medicalorganization", "educationalorganization",
    "nongovernmentalorganization", "newsmediaorganization", "professionalservice",
    "financialservice", "governmentorganization", "sportsorganization",
    "airline", "bankorcreditunion", "realestatelisting", "automotivebusiness",
    "legalservice", "accountingservice", "insuranceagency", "plumber",
    "hvacbusiness", "electrician", "generaldentist", "dentalclinic",
}

_NAME_SUFFIX_SPLIT_RE = re.compile(r"\s+[|•·–—]\s+|\s+-\s+|:\s+")
_GENERIC_TITLES = {
    "home", "welcome", "homepage", "official site", "official website",
    "index", "untitled", "landing page",
}


def _title_to_name(title: str) -> str | None:
    if not title:
        return None
    parts = _NAME_SUFFIX_SPLIT_RE.split(title)
    if not parts:
        return None
    cand = _clean(parts[0])
    if 2 <= len(cand) <= 60 and cand.lower() not in _GENERIC_TITLES:
        return cand
    return None


def _jsonld_org_nodes(pages: list[Page]) -> list[tuple[dict, str]]:
    out = []
    for page in pages:
        for node in iter_jsonld_nodes([page]):
            types = {t.lower() for t in ld_types(node)}
            if types & _ORG_TYPES and (node.get("name") or node.get("legalName")):
                out.append((node, page.url))
    return out


_COUNTRY_NAMES = {
    "IN": "India", "US": "United States", "GB": "United Kingdom", "UK": "United Kingdom",
    "AE": "United Arab Emirates", "SG": "Singapore", "AU": "Australia",
    "CA": "Canada", "DE": "Germany", "FR": "France", "NL": "Netherlands",
    "SA": "Saudi Arabia", "JP": "Japan", "BD": "Bangladesh", "PK": "Pakistan",
    "NP": "Nepal", "LK": "Sri Lanka", "MY": "Malaysia", "ID": "Indonesia",
}


def _format_ld_address(addr) -> str:
    if isinstance(addr, str):
        return _clean(addr)
    if not isinstance(addr, dict):
        return ""
    country = addr.get("addressCountry")
    if isinstance(country, dict):
        country = country.get("name") or ""
    if isinstance(country, str):
        country = _COUNTRY_NAMES.get(country.strip().upper(), country)
    parts = [
        addr.get("streetAddress"), addr.get("addressLocality"),
        addr.get("addressRegion"), addr.get("postalCode"), country,
    ]
    return _clean(", ".join(str(p).strip() for p in parts if p))


def extract_company(pages: list[Page], site_domain: str) -> dict:
    """Build the company profile: name, description, address, founded, etc."""
    home = next((p for p in pages if p.page_type == "home"), pages[0] if pages else None)
    org_nodes = _jsonld_org_nodes(pages)

    # ---- name (candidates with confidence)
    name = ""; name_conf = 0.0; name_src = ""
    for node, src in org_nodes:
        nm = node.get("name") or node.get("legalName")
        if isinstance(nm, str) and 1 < len(nm) <= 80:
            name, name_conf, name_src = _clean(nm), 0.95, src
            break
    if not name and home and home.og.get("site_name"):
        name, name_conf, name_src = _clean(home.og["site_name"]), 0.9, home.url
    if not name and home:
        cand = _title_to_name(home.title)
        if cand:
            name, name_conf, name_src = cand, 0.78, home.url
    if not name and home:
        for h in home.headings:
            if h["tag"] == "h1" and 2 <= len(h["text"]) <= 60:
                name, name_conf, name_src = _clean(h["text"]), 0.7, home.url
                break
    if not name:
        base = site_domain.split(".")[0].replace("-", " ").title() if site_domain else ""
        name, name_conf, name_src = base or "Unknown company", 0.4, ""

    # ---- description
    description = ""; desc_conf = 0.0
    for node, _src in org_nodes:
        d = node.get("description")
        if isinstance(d, str) and len(d) > 25:
            description, desc_conf = _clean(d)[:420], 0.9
            break
    if not description and home:
        for cand, conf in (
            (home.og.get("description"), 0.88),
            (home.description, 0.82),
            (home.twitter.get("description"), 0.8),
        ):
            if cand and len(cand) > 25:
                description, desc_conf = _clean(cand)[:420], conf
                break
    if not description:
        for page in [home] + [p for p in pages if p.page_type == "about"]:
            if not page:
                continue
            for block in page.blocks:
                if 90 <= len(block) <= 360 and not block.startswith(("©", "Copyright")):
                    description, desc_conf = _clean(block)[:420], 0.62
                    break
            if description:
                break

    # ---- address / addresses
    addresses = extract_addresses(pages, org_nodes)

    # ---- founded
    founded = ""
    for node, _src in org_nodes:
        fd = node.get("foundingDate")
        if isinstance(fd, str) and re.search(r"(19|20)\d{2}", fd):
            founded = re.search(r"(19|20)\d{2}", fd).group(0)
            break
    if not founded:
        for page in pages:
            m = re.search(
                r"[Ff]ounded|[Ee]stablished|[Ii]ncorporated|[Ee]st\.|[Ss]ince",
                page.text,
            )
            if m:
                mm = re.search(
                    r"(?:founded|established|incorporated|inception|est\.?|since)\s*(?:in|on)?\s*((?:19|20)\d{2})",
                    page.text,
                    re.I,
                )
                if mm:
                    founded = mm.group(1)
                    break

    # ---- employee count hint
    employees = ""
    for node, _src in org_nodes:
        ne = node.get("numberOfEmployees")
        if isinstance(ne, dict) and ne.get("value"):
            employees = str(ne["value"])
            break
        if isinstance(ne, int):
            employees = str(ne)
            break
    if not employees:
        m = re.search(r"(\d[\d,]*)\+?\s+(?:employees|team members|people|professionals)", " ".join(p.text for p in pages), re.I)
        if m:
            employees = m.group(1).replace(",", "")

    return {
        "name": name,
        "name_confidence": name_conf,
        "name_source": name_src,
        "domain": site_domain,
        "description": description,
        "description_confidence": desc_conf,
        "address": addresses[0]["value"] if addresses else "",
        "addresses": addresses,
        "founded": founded,
        "employees": employees,
    }


def extract_addresses(pages: list[Page], org_nodes: list[tuple[dict, str]] | None = None) -> list[dict]:
    now = now_iso()
    found: dict[str, dict] = {}

    def add(value: str, conf: float, src: str, via: str) -> None:
        value = _clean(value).strip(" ,;:-–—")
        if 10 <= len(value) <= 220 and any(ch.isdigit() for ch in value):
            key = re.sub(r"\W+", "", value.lower())[:80]
            if key and key not in found:
                found[key] = {
                    "value": value, "confidence": conf, "status": confidence_status(conf),
                    "source_url": src, "extracted_at": now, "evidence": via,
                }

    for node, src in (org_nodes or []):
        addr = node.get("address")
        cands = addr if isinstance(addr, list) else [addr]
        for a in cands:
            txt = _format_ld_address(a)
            if txt:
                add(txt, 0.95, src, "JSON-LD structured data")

    addr_kw = re.compile(
        r"(address|located at|head[\s-]?quarter|head office|corporate office|"
        r"registered office|visit us|find us|our office|main office|branch)",
        re.I,
    )
    street_hint = re.compile(
        r"\b(street|st\.|road|rd\.?|avenue|ave\.?|boulevard|blvd|sector|suite|floor|"
        r"building|bldg|park|nagar|colony|marg|lane|drive|plaza|tower|complex|"
        r"industrial|estate|block|plot|chowk|cross)\b",
        re.I,
    )
    for page in pages:
        for blk in page.addresses:
            add(blk, 0.85, page.url, "<address> element")
        if page.page_type not in ("contact", "about", "home", "other"):
            continue
        for seg in _page_segments(page):
            if len(seg) > 240:
                continue
            m = addr_kw.search(seg)
            if not m:
                continue
            tail = seg[m.end():].lstrip(" :,-–—")
            tail = re.sub(r"^s:\s*", "", tail)  # "Headquarters" → leftover "s:"
            tail = re.split(r"\s*·\s*|\s*\|\s*|\s+Employees\b|\s+Founded\b|\s+Offices\b", tail)[0]
            cand = tail if tail else seg
            if any(ch.isdigit() for ch in cand) and (street_hint.search(cand) or re.search(r"\b\d{5,6}\b", cand) or "," in cand):
                add(cand[:220], 0.68 if page.page_type == "contact" else 0.55, page.url, "text pattern match")

    out = sorted(found.values(), key=lambda r: -r["confidence"])
    return out[:4]


# ==========================================================================
# PEOPLE / DECISION MAKERS
# ==========================================================================
ROLE_PATTERN = (
    r"(?:co[-\s]?founder|founder|chief executive officer|chief technology officer|"
    r"chief operating officer|chief financial officer|chief marketing officer|"
    r"chief revenue officer|chief information officer|chief information security officer|"
    r"chief product officer|chief people officer|chief strategy officer|"
    r"chief growth officer|chief business officer|chief data officer|"
    r"managing director|executive director|non[-\s]?executive director|director|"
    r"general manager|assistant vice president|vice president|president|"
    r"chairperson|chairwoman|chairman|board member|partner|principal|advisor|adviser|"
    r"head of [a-z&.\- ]{2,28}|svp|evp|vp|ceo|cto|coo|cfo|cmo|cro|cio|ciso|cpo|chro)"
)
ROLE_RE = re.compile(rf"(?i)(?<![\w]){ROLE_PATTERN}(?![\w])")

_CLEVEL_RE = re.compile(
    r"(?i)(founder|chief|ceo|cto|coo|cfo|cmo|cro|cio|ciso|cpo|chro|president|chair|"
    r"managing director|owner|partner|principal)"
)
_LEADERSHIP_RE = re.compile(
    r"(?i)(founder|chief|ceo|cto|coo|cfo|cmo|cro|cio|ciso|cpo|chro|president|"
    r"vice president|vp\b|svp|evp|managing director|executive director|director|"
    r"chair|partner|principal|head of|owner|board member|general manager|advisor)"
)

_NAME_STOPWORDS = {
    # generic + nav + company suffixes — a "name" hitting any of these is rejected
    "the", "our", "your", "their", "this", "that", "these", "those", "we", "you",
    "it", "he", "she", "they", "and", "or", "but", "for", "with", "from", "about",
    "more", "most", "new", "best", "top", "all", "every", "team", "board",
    "leadership", "management", "company", "group", "careers", "contact", "home",
    "services", "service", "solutions", "solution", "products", "product",
    "partners", "partner", "clients", "client", "customers", "customer", "blog",
    "news", "press", "events", "support", "sales", "marketing", "legal",
    "privacy", "terms", "policy", "cookie", "cookies", "sitemap", "login",
    "sign", "register", "search", "menu", "close", "next", "previous", "read",
    "learn", "view", "see", "get", "start", "book", "schedule", "meet", "join",
    "follow", "share", "subscribe", "download", "request", "demo", "quote",
    "free", "trial", "pricing", "faq", "help", "faqs", "resources", "resource",
    "insights", "stories", "story", "cases", "case", "study", "studies",
    "success", "why", "how", "what", "who", "when", "where", "ready", "trusted",
    "used", "powered", "built", "made", "designed", "hello", "welcome", "dear",
    "thanks", "thank", "copyright", "rights", "reserved", "inc", "ltd", "llc",
    "llp", "pvt", "private", "limited", "corp", "corporation", "technologies",
    "technology", "tech", "systems", "software", "labs", "lab", "studio",
    "studios", "digital", "media", "holdings", "ventures", "capital",
    "associates", "consulting", "enterprises", "industries", "international",
    "global", "foundation", "institute", "university", "college", "school",
    "hospital", "bank", "council", "association", "society", "agency",
    "academy", "clinic", "center", "centre", "trust", "unlimited", "plc",
    "gmbh", "founder", "co-founder", "ceo", "cto", "coo", "cfo", "cmo", "director",
    "manager", "head", "chief", "officer", "president", "vice", "principals",
    "advisors", "advisory", "executive", "executives", "senior", "junior",
    "lead", "leads", "specialist", "engineer", "developer", "designer",
    "consultant", "analyst", "architect", "scientist", "strategist",
}

_MEET_RE = re.compile(
    r"[Mm]eet\s+(?P<name>[A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){1,3})"
    r"\s*[,–—-]?\s*(?:the\s+|our\s+)?(?P<role>" + ROLE_PATTERN + r")"
)
_FOUNDED_BY_RE = re.compile(
    r"(?:[Ff]ounded|[Cc]o[-\s]?founded|[Ee]stablished|[Ss]tarted|[Cc]reated)\s+by\s+"
    r"(?P<name>[A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){1,3})"
)
_IS_ROLE_PREFIX_RE = re.compile(
    r"([A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){1,3})\s*(?:,\s*)?"
    r"(?:is|was|serves\s+as|serves|works\s+as|joined\s+as|joined|as)\s+"
    r"(?:the\s+|our\s+|its\s+|a\s+|an\s+)?$"
)
_ROLE_THEN_NAME_RE = re.compile(
    r"^\s*[:\-–—,]?\s*(?:the\s+|our\s+)?([A-Z][A-Za-z.'’\-]+(?:\s+[A-Z][A-Za-z.'’\-]+){1,3})"
)


def _person_name(raw: str) -> str | None:
    """Return a cleaned display name if `raw` plausibly is a person's name."""
    s = _clean(raw).strip(" ,.;:–—|•·-")
    s = re.sub(r"^(dr|mr|mrs|ms|prof|shri|smt|sri)\.?\s+", "", s, flags=re.I)
    if not (4 <= len(s) <= 48):
        return None
    if any(ch.isdigit() for ch in s):
        return None
    if any(ch in s for ch in "@/&()[]{}<>\"!?$%*=+#"):
        return None
    toks = s.split()
    if not (2 <= len(toks) <= 4):
        return None
    for t in toks:
        core = t.rstrip(".")
        if not core:
            return None
        if core.lower() in _NAME_STOPWORDS:
            return None
        if not re.fullmatch(r"[A-Z][A-Za-z'’\-]{1,22}", core) and not re.fullmatch(r"[A-Z]", core):
            return None
    if s.isupper():
        s = s.title()
    return s


def _designation_from(side: str) -> str | None:
    """If `side` is a short role phrase, return a clean designation."""
    side = _clean(side).strip(" ,.;:–—|•·-")
    if not side or len(side) > 60:
        return None
    if not ROLE_RE.search(side):
        return None
    words = side.split()
    if len(words) > 9:
        return None
    return side


def extract_people(pages: list[Page], company_name: str = "") -> list[dict]:
    now = now_iso()
    found: dict[str, dict] = {}
    comp_norm = _clean(company_name).lower()

    def add(name: str, designation: str, conf: float, src: str, evidence: str) -> None:
        name = _clean(name)
        if not name:
            return
        low = name.lower()
        if low == comp_norm or any(part in low for part in (" technologies", " solutions", " ltd", " pvt", " inc.", " llc")):
            return
        des = _clean(designation)[:80]
        rec = found.get(low)
        if rec is None:
            found[low] = {
                "name": name, "designation": des, "confidence": conf,
                "status": confidence_status(conf), "source_url": src,
                "evidence": _clean(evidence)[:200], "extracted_at": now,
                "is_clevel": bool(_CLEVEL_RE.search(des)),
                "is_leadership": bool(_LEADERSHIP_RE.search(des)),
            }
            return
        # merge: keep the highest confidence, and the richer of two
        # designations when one is a subset of the other (e.g. "Founder"
        # vs "Founder & CEO").
        merged_des = rec["designation"]
        a, b = merged_des.lower(), des.lower()
        if b and (a in b or b in a):
            merged_des = max(merged_des, des, key=len)
        if conf > rec["confidence"]:
            rec.update({
                "name": name, "confidence": conf, "status": confidence_status(conf),
                "source_url": src, "evidence": _clean(evidence)[:200],
            })
        rec["designation"] = merged_des
        rec["is_clevel"] = bool(_CLEVEL_RE.search(merged_des))
        rec["is_leadership"] = bool(_LEADERSHIP_RE.search(merged_des))

    # 1. JSON-LD Person nodes + Organization.founder
    for page in pages:
        for node in iter_jsonld_nodes([page]):
            types = {t.lower() for t in ld_types(node)}
            if "person" in types and node.get("name") and node.get("jobTitle"):
                nm = node.get("name")
                if isinstance(nm, str) and _person_name(nm):
                    add(nm, str(node.get("jobTitle")), 0.95, page.url,
                        f"JSON-LD Person: {nm} — {node.get('jobTitle')}")
            if types & _ORG_TYPES:
                founder = node.get("founder") or node.get("founders")
                flist = founder if isinstance(founder, list) else [founder] if founder else []
                for f in flist:
                    nm = f.get("name") if isinstance(f, dict) else f
                    if isinstance(nm, str) and _person_name(nm):
                        add(nm, "Founder", 0.9, page.url, f"JSON-LD: founder = {nm}")

    # 2. Text patterns
    for page in pages:
        segs = _page_segments(page)
        for seg in segs:
            if len(seg) > 400:
                continue

            # 2a. "Meet NAME, ROLE"
            for m in _MEET_RE.finditer(seg):
                nm = _person_name(m.group("name"))
                if nm:
                    add(nm, m.group("role"), 0.8, page.url, seg)

            # 2b. "founded by NAME"
            for m in _FOUNDED_BY_RE.finditer(seg):
                nm = _person_name(m.group("name"))
                if nm:
                    add(nm, "Founder", 0.8, page.url, seg)

            if not ROLE_RE.search(seg):
                continue

            # 2c. "NAME — ROLE" / "NAME | ROLE" / "NAME, ROLE"
            if len(seg) <= 130:
                parts = re.split(r"\s+[—–|•·]\s+|\s+-\s+|\s{2,}|\s*\|\s*", seg)
                if len(parts) >= 2:
                    for i, p1 in enumerate(parts):
                        nm = _person_name(p1)
                        if not nm:
                            continue
                        for j, p2 in enumerate(parts):
                            if i == j:
                                continue
                            des = _designation_from(p2)
                            if des and not _person_name(p2):
                                add(nm, des, 0.83, page.url, seg)
                # comma form: "Name, Role at Company"
                if "," in seg and " and " not in seg.split(",")[0]:
                    head, _, tail = seg.partition(",")
                    nm = _person_name(head)
                    des = _designation_from(tail)
                    if nm and des:
                        add(nm, des, 0.78, page.url, seg)
                    nm2 = _person_name(tail)
                    des2 = _designation_from(head)
                    if nm2 and des2:
                        add(nm2, des2, 0.74, page.url, seg)

            # 2d. "NAME is the ROLE" / "NAME serves as ROLE"
            for m in ROLE_RE.finditer(seg):
                prefix = seg[:m.start()]
                mm = _IS_ROLE_PREFIX_RE.search(prefix)
                if mm:
                    nm = _person_name(mm.group(1))
                    if nm:
                        role_txt = seg[m.start(): m.start() + 48].split(".")[0].split(" at ")[0].strip(" ,;")
                        add(nm, role_txt, 0.78, page.url, seg)
                        continue
                # "ROLE NAME" (role first)
                after = seg[m.end():]
                am = _ROLE_THEN_NAME_RE.match(after)
                if am:
                    nm = _person_name(am.group(1))
                    if nm:
                        add(nm, seg[m.start():m.end()], 0.72, page.url, seg)

        # 2e. heading/name adjacency: [Name] [Role]  (team cards)
        blocks = page.blocks
        for i in range(len(blocks) - 1):
            b1, b2 = blocks[i], blocks[i + 1]
            if len(b1) <= 48 and len(b2) <= 48:
                nm = _person_name(b1)
                des = _designation_from(b2)
                if nm and des and not _person_name(b2):
                    add(nm, des, 0.73, page.url, f"{b1} — {b2}")
                    continue
                nm2 = _person_name(b2)
                des2 = _designation_from(b1)
                if nm2 and des2 and not _person_name(b1):
                    add(nm2, des2, 0.7, page.url, f"{b1} — {b2}")

    out = list(found.values())
    out.sort(key=lambda r: (-r["confidence"], r["name"]))
    return out[:20]


# ==========================================================================
# PARTNERS & CLIENTS
# ==========================================================================
_PARTNER_KW = re.compile(
    r"\b(partner(?:s|ed|ing|ship|ships)?|collaborat(?:e|es|ed|ing|ion|ions)|"
    r"alliance|reseller|distributor|channel\s+partner|certified\s+partner|"
    r"member\s+of|associated\s+with)\b", re.I,
)
_CLIENT_KW = re.compile(
    r"\b(trusted\s+by|clients?\s+include|clients?\s*:|customers?\s+include|"
    r"customers?\s*:|our\s+clients|our\s+customers|key\s+clients|"
    r"key\s+customers|case\s+stud(?:y|ies)|success\s+stor(?:y|ies)|"
    r"chosen\s+by|used\s+by|works?\s+with|working\s+with|serv(?:e|es|ing|ed)\s+|"
    r"trusted\s+us)\b", re.I,
)

_ENTITY_STOP = {
    "us", "we", "our", "you", "your", "them", "their", "they", "it", "its",
    "this", "that", "these", "those", "all", "more", "most", "many", "some",
    "our clients", "our partners", "our customers", "trusted by", "partners",
    "clients", "customers", "read more", "learn more", "view all", "see all",
    "get in touch", "contact us", "case studies", "case study",
    "success stories", "success story", "privacy policy", "terms of service",
    "terms & conditions", "all rights reserved", "hello", "welcome", "about us",
    "home", "services", "solutions", "products", "company", "team", "careers",
    "blog", "news", "faq", "login", "sign in", "sign up", "book a demo",
    "request a demo", "get started", "start now", "talk to us", "why choose us",
    "our story", "leadership", "management", "board of directors",
    "become a partner", "partner program", "partner with us", "technology",
    "business", "strategic", "official", "gold", "silver", "premier",
    "certified", "authorized", "cloud", "global", "digital", "enterprise",
    "leading", "top", "new", "next", "ready", "today", "trusted", "join",
    "let's talk", "let’s talk", "get a quote", "our team", "our work",
    "our expertise", "our values", "our mission", "our vision", "how we work",
    "what we do", "who we are", "industries", "resources", "insights",
    "events", "support", "contact", "cookie policy", "sitemap",
    "great place", "great place to work", "work", "iso", "gdpr", "bfsi",
    "saas", "erp", "crm", "api", "apis", "mlops", "devops", "iot", "ai", "ml",
    "ux", "ui", "it", "b2b", "b2c", "india", "usa", "uk", "us", "united states",
    "united kingdom", "singapore", "bengaluru", "mumbai", "delhi", "new york",
    "london", "san francisco", "world", "fortune", "asia", "europe", "apac",
    "emea", "sme", "smb", "kpi", "roi", "sla", "ndas", "nda",
    # generic verbs / roles that often survive capitalisation ("Become a
    # Supporting Member of the PSF", "Getting Started", "Success Stories")
    "become", "becoming", "getting", "supporting", "member", "members",
    "membership", "sponsor", "sponsors", "sponsorship", "success",
    "success stories", "success story", "learn more", "read more", "see more",
    "sr", "isps", "getting started",
    # common sentence-initial verbs / gerunds / adjectives
    "adding", "assigning", "using", "taking", "sharing", "managing", "tracking",
    "collaborating", "communicating", "organizing", "improving", "running",
    "keeping", "saving", "sending", "planning", "growing", "hiring", "learning",
    "starting", "buying", "paying", "working", "better", "easy", "improved",
    "collaboration", "communication", "quality", "born", "discounts", "october",
    "every", "my", "i've", "i\u2019ve", "we're", "we\u2019re", "we've", "we\u2019ve",
    "they're", "there's", "here's", "you're", "you'll", "it's", "that's",
    # common first names that leak out of testimonial quotes
    "ashley", "jillian", "robert", "ryan", "jane", "joseph", "michael", "david",
    "sarah", "emma", "james", "mary", "john", "laura", "anna", "mark", "paul",
    "kate", "alex", "chris", "daniel", "matt", "katie", "nicole", "rachel",
    "megan", "lauren", "amy", "lisa", "karen", "nancy", "helen", "sandra",
    "donna", "carol", "ruth", "sharon", "emily", "hannah", "grace", "olivia",
    "sophia", "andy", "tom", "tim", "ben", "sam", "josh", "jason", "kevin",
    "brian", "steve", "eric", "adam", "scott", "greg", "jeff", "mike", "dave",
}
# Common sentence-initial / action words that are not organisations.
_ENTITY_GENERIC_FIRST = {
    "the", "a", "an", "this", "that", "these", "those", "we", "our", "you",
    "your", "they", "their", "it", "its", "with", "from", "by", "in", "on",
    "at", "for", "to", "as", "and", "but", "or", "of", "together", "working",
    "building", "driving", "empowering", "helping", "making", "delivering",
    "providing", "creating", "powering", "trusted", "since", "today", "over",
    "adding", "assigning", "using", "taking", "sharing", "managing", "tracking",
    "collaborating", "communicating", "organizing", "improving", "running",
    "keeping", "saving", "sending", "planning", "growing", "hiring", "learning",
    "starting", "buying", "paying", "better", "easy",
    "based", "backed", "named", "recognized", "recognised", "featured",
    "selected", "chosen", "using", "through", "unlike", "whether", "while",
    "where", "what", "when", "why", "how", "meet", "join", "discover",
    "explore", "learn", "read", "view", "see", "get", "book", "request",
    "start", "talk", "contact", "find", "call", "email", "follow", "share",
    "subscribe", "download", "try", "buy", "shop", "check", "browse", "visit",
    "sign", "log", "create", "build", "launch", "grow", "scale", "win", "save",
    "unlock", "boost", "drive", "transform", "accelerate", "simplify",
    "streamline", "automate", "connect", "protect", "secure", "manage",
    "monitor", "optimize", "optimise", "modernize", "elevate", "experience",
    "welcome", "hello", "thanks", "thank", "about", "partnered", "partnering",
    "partnership", "partnerships", "clients", "customers", "companies",
    "businesses", "brands", "organizations", "organisations", "teams",
    "leaders", "enterprises", "startups", "firms", "industry", "leaders",
    "world", "world's", "world’s", "india's", "india’s", "fortune",
    "if", "also", "then", "so", "because", "however", "therefore", "thus",
    "here", "there", "now", "just", "only", "such", "both", "each", "any",
    "no", "not", "yes", "please", "note", "notes", "tip", "warning",
    "important", "example", "examples", "faq", "before", "after", "during",
    "without", "within", "between", "among", "across", "around", "under",
    "above", "below", "per", "via", "vs", "etc",
}

_CONNECTOR_LOWER = {"of", "and", "&", "de", "del", "la", "le", "van", "von", "the", "for", "y", "e"}

_ENTITY_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9&.'’\-]*")


def _split_entity_list(phrase: str) -> list[str]:
    """Split 'A, B and C' into candidate entity strings."""
    phrase = _clean(phrase).strip(" .;:")
    chunks = re.split(r"[,;|]\s*", phrase)
    out: list[str] = []
    for ch in chunks:
        ch = ch.strip()
        if not ch:
            continue
        if re.search(r"\s+and\s+", ch):
            pieces = [p.strip() for p in re.split(r"\s+and\s+", ch) if p.strip()]
            if all(p and p[0].isupper() for p in pieces) and all(len(p.split()) <= 5 for p in pieces):
                out.extend(pieces)
                continue
        out.append(ch)
    return out


def _clean_entity(raw: str) -> str | None:
    s = _clean(raw).strip(" .,:;()[]–—-•·\"'")
    s = re.sub(r"[’']s$", "", s)  # strip possessive
    # strip common lead-in phrases
    s = re.sub(
        r"^(?:such as|including|includes|include|like|e\.g\.|eg\.|for example|"
        r"the likes of|companies like|brands like|customers like|clients like)\s+",
        "", s, flags=re.I,
    )
    s = re.sub(r"^(?:the|our|its|their|a|an)\s+", "", s, flags=re.I).strip()
    if not s:
        return None
    toks = s.split()
    while toks and toks[0].lower() in _ENTITY_GENERIC_FIRST:
        toks.pop(0)
    while toks and toks[-1].lower() in {"inc", "inc.", "ltd", "ltd.", "llc", "corp", "corp.", "plc"}:
        toks.pop()
    if not toks:
        return None
    s = " ".join(toks)
    if len(toks) > 5 or len(s) > 48 or len(s) < 2:
        return None
    if not s[0].isupper():
        return None
    if any(ch.isdigit() and i == 0 for i, ch in enumerate(s)):
        return None
    low = s.lower()
    if low in _ENTITY_STOP:
        return None
    if any(re.sub(r"[.,]", "", t).lower() in _ENTITY_TOKEN_STOP for t in toks):
        return None
    if ROLE_RE.fullmatch(s.strip()):
        return None
    # reject if it looks like a normal english sentence fragment (contains lowercase-only word that's not a connector)
    for t in toks[1:]:
        tl = t.strip(".,").lower()
        if t[0].isupper() or tl in _CONNECTOR_LOWER or t.isupper() or any(ch.isdigit() for ch in t):
            continue
        # lowercase word inside a name — allow only if very short or connector
        if len(tl) > 3:
            return None
    return s


# Token-level rejects: a phrase containing these is a descriptor, not a company.
_ENTITY_TOKEN_STOP = {
    "partner", "partners", "partnered", "partnering", "partnership",
    "partnerships", "alliance", "alliances", "program", "programs",
    "programme", "programmes", "ecosystem", "client", "clients", "customer",
    "customers", "sr", "jr", "ii", "iii", "iv",
}

# Trailing descriptors to strip from phrases like "AWS Advanced Technology
# Partner" or "certified Google Cloud partner".
_ENTITY_DESC_TRAIL = {
    "advanced", "certified", "official", "strategic", "premier", "global",
    "gold", "silver", "platinum", "authorized", "authorised", "technology",
    "consulting", "implementation", "leading", "trusted", "preferred",
}


def _strip_descriptors(phrase: str) -> str | None:
    ent = _clean_entity(phrase)
    if not ent:
        return None
    toks = ent.split()
    while len(toks) > 1 and toks[-1].lower().strip(".,") in _ENTITY_DESC_TRAIL:
        toks.pop()
    return " ".join(toks)


# A capitalised phrase: 1–5 capitalised tokens (connectors allowed inside).
_CAP_PHRASE = r"[A-Z][\w&.'’\-]*(?:\s+(?:(?:of|and|&|de|del|la|the|for)\s+)?[A-Z][\w&.'’\-]*){0,4}"


def _entities_in_segment(seg: str) -> list[str]:
    """All capitalised name-like runs inside a sentence."""
    words = seg.split()
    runs: list[list[str]] = []
    cur: list[str] = []
    for w in words:
        w_core = w.strip(",;:()[]\"'“”‘’!?.")
        if not w_core:
            continue
        is_cap = w_core[0].isupper() or w_core.isupper() or any(ch.isdigit() for ch in w_core) and w_core[0].isalnum()
        is_conn = w_core.lower() in _CONNECTOR_LOWER and cur
        if is_cap and w_core[0].isalpha():
            cur.append(w_core)
        elif is_conn:
            cur.append(w_core)
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    out: list[str] = []
    for idx, run in enumerate(runs):
        # trim trailing connectors
        while run and run[-1].lower() in _CONNECTOR_LOWER:
            run.pop()
        if not run:
            continue
        # a lone token followed by a number ("ISO 27001", "ISO 9001") is a
        # certification or model reference, not an organisation.
        if len(run) == 1:
            nxt = runs[idx + 1] if idx + 1 < len(runs) else None
            if nxt and any(ch.isdigit() for ch in nxt[0]):
                continue
        ent = _clean_entity(" ".join(run))
        if ent:
            out.append(ent)
    return out


def _relationship_type(sentence: str, kind: str) -> str:
    s = sentence.lower()
    if kind == "client":
        if "customer" in s and "client" not in s:
            return "Customer"
        return "Client"
    priorities = [
        ("technology partner", "Technology partner"),
        ("technology partnership", "Technology partner"),
        ("cloud partner", "Cloud partner"),
        ("implementation partner", "Implementation partner"),
        ("official partner", "Official partner"),
        ("certified partner", "Certified partner"),
        ("authorized partner", "Authorized partner"),
        ("authorised partner", "Authorized partner"),
        ("channel partner", "Channel partner"),
        ("strategic partner", "Strategic partner"),
        ("strategic alliance", "Strategic alliance"),
        ("strategic partnership", "Strategic partner"),
        ("distribution partner", "Distribution partner"),
        ("distributor", "Distributor"),
        ("reseller", "Reseller"),
        ("solution partner", "Solution partner"),
        ("academic partner", "Academic partner"),
        ("research partner", "Research partner"),
        ("media partner", "Media partner"),
        ("financial partner", "Financial partner"),
        ("recruitment partner", "Recruitment partner"),
        ("referral partner", "Referral partner"),
        ("affiliate", "Affiliate"),
        ("investor", "Investor"),
        ("supplier", "Supplier"),
        ("alliance", "Strategic alliance"),
        ("technology", "Technology partner"),
        ("cloud", "Cloud partner"),
        ("microsoft", "Technology partner"),
        ("aws", "Technology partner"),
        ("google", "Technology partner"),
        ("member", "Member / association"),
    ]
    for kw, label in priorities:
        if kw in s:
            return label
    m = re.search(r"\b([a-z]{3,})\s+partner\b", s)
    if m and m.group(1) not in {"our", "the", "your", "their", "a", "an", "with", "and", "for"}:
        return m.group(1).title() + " partner"
    return "Business partner"


ENTITY_ALIASES = {
    "amazon web services": "AWS",
    "amazon web services (aws)": "AWS",
    "aws (amazon web services)": "AWS",
    "google cloud platform": "Google Cloud",
    "gcp": "Google Cloud",
    "microsoft azure": "Microsoft",
    "microsoft 365": "Microsoft",
    "office 365": "Microsoft",
    "meta": "Meta",
}


def extract_relationships(pages: list[Page], company_name: str = "",
                          skip_blocks: set[str] | None = None,
                          known_people: list[str] | None = None) -> dict:
    """Return {'partners': [...], 'clients': [...]} with evidence + confidence."""
    now = now_iso()
    skip_blocks = skip_blocks or set()
    people_names = {n.lower() for n in (known_people or [])}
    comp_norm = _clean(company_name).lower()
    comp_first = comp_norm.split(" ")[0] if comp_norm else ""

    found: dict[str, dict] = {}

    def add(entity: str, kind: str, conf: float, sentence: str, src: str,
            rel_type: str | None = None) -> None:
        ent = _clean_entity(entity)
        if not ent:
            return
        ent = ENTITY_ALIASES.get(ent.lower(), ent)
        low = ent.lower()
        if low in people_names:
            return
        if low == comp_norm or (comp_first and low == comp_first and len(low) > 3):
            return
        if low in _ENTITY_STOP or len(ent) < 2:
            return
        key = f"{kind}:{low}"
        record = {
            "entity": ent,
            "rel_type": kind,                       # 'partner' | 'client'
            "relationship_type": rel_type or _relationship_type(sentence, kind),
            "evidence": _clean(sentence)[:240],
            "confidence": conf,
            "status": confidence_status(conf),
            "source_url": src,
            "extracted_at": now,
        }
        existing = found.get(key)
        if existing is None:
            found[key] = record
        elif conf > existing["confidence"]:
            found[key] = record

    for page in pages:
        pt = page.page_type
        in_rel_page = pt in ("partners", "clients", "case-studies")
        heading_texts = {h["text"] for h in page.headings}

        people_page = pt in ("team", "leadership")

        for seg in _page_segments(page):
            if len(seg) > 420 or len(seg) < 8:
                continue
            if seg in heading_texts or seg in skip_blocks:
                continue
            has_partner = bool(_PARTNER_KW.search(seg))
            has_client = bool(_CLIENT_KW.search(seg))
            if not (has_partner or has_client):
                continue
            structured_partner_hit = False

            # ---- structured partner patterns
            if has_partner:
                for m in re.finditer(
                    r"(?i:partnered|partnership|partnering|partners?)\s+(?i:with|of|for)\s+(" + _CAP_PHRASE + r")",
                    seg,
                ):
                    structured_partner_hit = True
                    add(m.group(1), "partner", 0.88, seg, page.url)
                for m in re.finditer(
                    r"(?i:alliance|collaboration|association)\s+(?i:with)\s+(" + _CAP_PHRASE + r")",
                    seg,
                ):
                    structured_partner_hit = True
                    add(m.group(1), "partner", 0.85, seg, page.url)
                for m in re.finditer(
                    r"(?i:as\s+an?|is\s+an?|are\s+an?|being\s+an?)\s+(?:[a-z]+\s+){0,2}("
                    + _CAP_PHRASE + r")\s+(?:[a-z]+\s+){0,2}(?i:partner)\b",
                    seg,
                ):
                    structured_partner_hit = True
                    ent = _strip_descriptors(m.group(1))
                    if ent:
                        add(ent, "partner", 0.84, seg, page.url)
                for m in re.finditer(
                    r"(?:partners?\s+include|our\s+partners?\s*(?:are|:)|partners?\s*:)\s*([^.;!?]{3,140})",
                    seg, re.I,
                ):
                    structured_partner_hit = True
                    for ent in _split_entity_list(m.group(1)):
                        add(ent, "partner", 0.82, seg, page.url)
                for m in re.finditer(
                    r"(" + _CAP_PHRASE + r")\s+(?i:is|as)\s+(?i:an?|the)\s+(?:[a-z]+\s+){0,2}(?i:partner|alliance|member)",
                    seg,
                ):
                    structured_partner_hit = True
                    ent = _strip_descriptors(m.group(1))
                    if ent:
                        add(ent, "partner", 0.8, seg, page.url)
                # generic fall-back only when no structured evidence matched
                if not structured_partner_hit:
                    for ent in _entities_in_segment(seg):
                        if people_page and _person_name(ent):
                            continue
                        add(ent, "partner", 0.62 if not in_rel_page else 0.68, seg, page.url)

            # ---- clients
            if has_client:
                for m in re.finditer(r"trusted\s+by\s+([^.;!?]{3,140})", seg, re.I):
                    for ent in _split_entity_list(m.group(1)):
                        add(ent, "client", 0.86, seg, page.url)
                for m in re.finditer(
                    r"(?:clients?|customers?|key\s+clients?|key\s+customers?)\s*"
                    r"(?:include|includes|:|are|such\s+as)\s*([^.;!?]{3,140})",
                    seg, re.I,
                ):
                    for ent in _split_entity_list(m.group(1)):
                        add(ent, "client", 0.86, seg, page.url)
                for m in re.finditer(
                    r"(?:chosen\s+by|used\s+by|selected\s+by)\s+([^.;!?]{3,90})", seg, re.I,
                ):
                    for ent in _split_entity_list(m.group(1)):
                        add(ent, "client", 0.8, seg, page.url)
                for ent in _entities_in_segment(seg):
                    add(ent, "client", 0.6 if not in_rel_page else 0.66, seg, page.url)

        # ---- logo walls: image alt text on partners / clients pages
        if in_rel_page:
            kind = "partner" if pt == "partners" else "client"
            for img in page.images:
                alt = _clean(img.get("alt", ""))
                if not (2 <= len(alt) <= 40):
                    continue
                alt2 = re.sub(
                    r"\s*(logo|logos|icon|wordmark|brand|symbol|mark|partner|client|"
                    r"customer|badge|certified|certification)\s*$", "", alt, flags=re.I).strip()
                alt2 = re.sub(
                    r"^(?:logo|partner|client|customer)\s*(?:of|:)?\s*", "", alt2, flags=re.I).strip()
                if alt2 and alt2[0].isupper() and 2 <= len(alt2) <= 40 and alt2.lower() not in _ENTITY_STOP:
                    add(alt2, kind, 0.64, f"Logo alt text: \u201c{alt}\u201d", page.url)

        # ---- short, plain items on dedicated relations pages
        if in_rel_page and pt in ("partners", "clients"):
            kind = "partner" if pt == "partners" else "client"
            base_conf = 0.58 if pt == "partners" else 0.56
            for blk in page.blocks:
                if blk in heading_texts or blk in skip_blocks:
                    continue
                if 2 <= len(blk) <= 32 and blk[0].isupper() and len(blk.split()) <= 4:
                    if any(ch.isdigit() for ch in blk):
                        continue
                    if blk.lower() in _ENTITY_STOP or ROLE_RE.fullmatch(blk):
                        continue
                    add(blk, kind, base_conf, blk, page.url)

    partners = sorted(
        [r for r in found.values() if r["rel_type"] == "partner"],
        key=lambda r: (-r["confidence"], r["entity"]),
    )[:14]
    clients = sorted(
        [r for r in found.values() if r["rel_type"] == "client"],
        key=lambda r: (-r["confidence"], r["entity"]),
    )[:14]
    return {"partners": partners, "clients": clients}


# ==========================================================================
# SERVICES / PRODUCTS
# ==========================================================================
_NAV_STOP = {
    "home", "about", "about us", "contact", "contact us", "blog", "careers",
    "career", "news", "faq", "faqs", "login", "sign in", "sign up",
    "privacy policy", "terms", "terms of service", "sitemap", "menu", "search",
    "support", "resources", "company", "team", "leadership", "partners",
    "clients", "customers", "portfolio", "case studies", "pricing",
    "get started", "book a demo", "request a demo", "free consultation",
    "learn more", "read more", "view all", "see more", "get a quote",
    "talk to an expert", "schedule a call", "our services", "our products",
    "services", "products", "solutions", "overview", "more", "explore",
    "discover", "next", "previous", "back", "close", "submit", "send",
    "subscribe", "newsletter", "follow us", "cookie", "cookies", "accept",
    "decline", "skip to content", "main menu", "toggle navigation",
    "browse", "contents", "download", "links", "documentation", "docs",
    "help", "index", "modules", "navigation", "appendix", "related",
    "on this page", "table of contents", "quick links", "getting help",
    "additional information", "contribute", "contributing", "search",
    "previous", "next", "back to top", "see also", "overview",
}
_SERVICE_NAV_HINTS = re.compile(
    r"(development|design|consulting|consultancy|marketing|cloud|ai\b|artificial|"
    r"software|app\b|web\b|data|security|managed|support|integration|automation|"
    r"analytics|staffing|training|logistics|audit|hosting|migration|devops|"
    r"seo|branding|content|strategy|implementation|maintenance|testing|"
    r"ux|ui\b|mobile|platform|infrastructure|networking|backup|compliance)", re.I,
)


def _service_ok(name: str) -> bool:
    n = _clean(name).strip(" .-–—•·:;")
    if not (3 <= len(n) <= 60):
        return False
    low = n.lower()
    if low in _NAV_STOP:
        return False
    if len(n.split()) > 8:
        return False
    if any(ch.isdigit() for ch in n):
        return False
    if "©" in n or "rights reserved" in low:
        return False
    if n.endswith("."):
        return False
    if re.match(r"^(we|our|you|your|they|it|this|that|read|learn|view|click|get|book|call|email|contact|how|what|why|when|where|who|meet|our)\b", low):
        return False
    toks = [re.sub(r"[^a-z]", "", t) for t in low.split()]
    nav_tokens = {"home", "about", "services", "service", "team", "partners",
                  "clients", "contact", "careers", "blog", "news", "pricing",
                  "resources", "company", "support", "login", "signup"}
    social_tokens = {"linkedin", "facebook", "instagram", "twitter", "github",
                     "youtube", "medium", "tiktok"}
    if len(set(toks) & nav_tokens) >= 2:
        return False
    if len(set(toks) & social_tokens) >= 2:
        return False
    if len(toks) > 5:
        return False
    return True


def extract_services(pages: list[Page], company_name: str = "",
                     skip_blocks: set[str] | None = None) -> list[dict]:
    now = now_iso()
    skip_blocks = skip_blocks or set()
    comp_low = _clean(company_name).lower()
    found: dict[str, dict] = {}

    def add(name: str, conf: float, src: str, via: str) -> None:
        nm = _clean(name).strip(" .-–—•·:;")
        if not _service_ok(nm):
            return
        low = nm.lower()
        if comp_low and (low == comp_low or low.startswith(comp_low + " ")):
            return
        key = nm.lower()
        if key in found:
            if conf > found[key]["confidence"]:
                found[key].update({"confidence": conf, "source_url": src, "evidence": via,
                                   "status": confidence_status(conf)})
            return
        found[key] = {
            "name": nm, "confidence": conf, "status": confidence_status(conf),
            "source_url": src, "extracted_at": now, "evidence": via,
        }

    for page in pages:
        # JSON-LD Service/Offer/Product
        for node in iter_jsonld_nodes([page]):
            types = {t.lower() for t in ld_types(node)}
            if types & {"service", "offer", "product"}:
                nm = node.get("name") or node.get("serviceType")
                if isinstance(nm, str):
                    add(nm, 0.9, page.url, "JSON-LD structured data")

        if page.page_type in ("services", "products"):
            for h in page.headings:
                if h["tag"] in ("h2", "h3", "h4"):
                    add(h["text"], 0.68, page.url, f"{h['tag']} heading on {page.page_type} page")
            heading_texts = {h["text"] for h in page.headings}
            for blk in page.blocks:
                if blk in heading_texts or blk in skip_blocks:
                    continue
                if 2 <= len(blk.split()) <= 7 and len(blk) <= 48:
                    # title-like blocks on a services page ("Cloud Infrastructure")
                    caps = sum(1 for w in blk.split() if w[:1].isupper())
                    if caps >= max(1, len(blk.split()) - 1):
                        add(blk, 0.58, page.url, "service card on page")

        # nav links on the homepage
        if page.page_type == "home":
            for link in page.links:
                if link.get("nav") and _SERVICE_NAV_HINTS.search(link["text"] or ""):
                    add(link["text"], 0.62, page.url, "navigation link")

        # "we offer / provide / deliver ..."
        for seg in _page_segments(page):
            if len(seg) > 320:
                continue
            for m in re.finditer(
                r"(?:we|our\s+team|the\s+company|we\s+also)\s+"
                r"(?:offer|offers|provide|provides|deliver|delivers|speciali[sz]e\s+in|"
                r"speciali[sz]es\s+in|build|builds|develop|develops|focus\s+on)\s+"
                r"(?:a\s+|an\s+|the\s+)?([^.;!?]{3,90})",
                seg, re.I,
            ):
                phrase = re.sub(r",?\s+and\s+", ", ", m.group(1))
                for part in phrase.split(","):
                    part = re.sub(r"^(?:a|an|the|wide|range|variety|comprehensive|end[-\s]to[-\s]end)\s+", "", part.strip(), flags=re.I)
                    add(part, 0.6, page.url, "service statement")

    out = sorted(found.values(), key=lambda r: (-r["confidence"], r["name"]))
    return out[:12]


# ==========================================================================
# TECHNOLOGY FINGERPRINT
# ==========================================================================
def extract_tech(pages: list[Page], home_headers: dict | None = None) -> list[str]:
    techs: set[str] = set()

    def add(name: str) -> None:
        techs.add(name)

    for p in pages:
        gen = (p.generator or "").lower()
        for kw, label in (
            ("wordpress", "WordPress"), ("wix", "Wix"), ("squarespace", "Squarespace"),
            ("drupal", "Drupal"), ("joomla", "Joomla"), ("webflow", "Webflow"),
            ("hugo", "Hugo"), ("gatsby", "Gatsby"), ("ghost", "Ghost"),
            ("shopify", "Shopify"), ("next.js", "Next.js"),
        ):
            if kw in gen:
                add(label)
        for s in p.scripts + p.stylesheets:
            sl = s.lower()
            pairs = (
                ("wp-content", "WordPress"), ("wp-includes", "WordPress"),
                ("/_next/", "Next.js"), ("next-", "Next.js"), ("gatsby", "Gatsby"),
                ("cdn.shopify", "Shopify"), ("static.wixstatic", "Wix"),
                ("squarespace", "Squarespace"), ("react", "React"),
                ("vue", "Vue.js"), ("angular", "Angular"), ("jquery", "jQuery"),
                ("googletagmanager", "Google Tag Manager"), ("gtag/js", "Google Analytics"),
                ("hotjar", "Hotjar"), ("hubspot", "HubSpot"), ("intercom", "Intercom"),
                ("crisp.chat", "Crisp"), ("clarity.ms", "Microsoft Clarity"),
                ("fbevents", "Meta Pixel"), ("vercel", "Vercel"),
                ("cloudflareinsights", "Cloudflare"),
            )
            for kw, label in pairs:
                if kw in sl:
                    add(label)

    h = {k.lower(): v for k, v in (home_headers or {}).items()}
    server = h.get("server", "").lower()
    for kw, label in (
        ("cloudflare", "Cloudflare"), ("nginx", "Nginx"), ("apache", "Apache"),
        ("vercel", "Vercel"), ("netlify", "Netlify"), ("gunicorn", "Gunicorn"),
        ("iis", "Microsoft IIS"), ("litespeed", "LiteSpeed"), ("caddy", "Caddy"),
    ):
        if kw in server:
            add(label)
    xp = h.get("x-powered-by", "").lower()
    for kw, label in (
        ("php", "PHP"), ("asp.net", "ASP.NET"), ("express", "Express"),
        ("next.js", "Next.js"), ("django", "Django"), ("rails", "Ruby on Rails"),
    ):
        if kw in xp:
            add(label)

    order = ["WordPress", "Next.js", "React", "Vue.js", "Angular", "jQuery",
             "Shopify", "Wix", "Squarespace", "Webflow", "Gatsby", "Drupal",
             "Joomla", "Hugo", "Ghost", "Google Tag Manager", "Google Analytics",
             "Hotjar", "HubSpot", "Intercom", "Crisp", "Microsoft Clarity",
             "Meta Pixel", "Cloudflare", "Vercel", "Netlify", "Nginx", "Apache",
             "LiteSpeed", "Gunicorn", "Caddy", "Microsoft IIS", "PHP", "ASP.NET",
             "Express", "Django", "Ruby on Rails"]
    return [t for t in order if t in techs][:12]


# ==========================================================================
# Shared helpers
# ==========================================================================
def _page_segments(page: Page) -> list[str]:
    """Sentence-ish segments: blocks split at sentence boundaries."""
    out: list[str] = []
    for block in page.blocks:
        if re.search(r"[.!?]\s", block):
            for s in re.split(r"(?<=[.!?])\s+", block):
                s = s.strip()
                if len(s) >= 12:
                    out.append(s)
        elif len(block) >= 6:
            out.append(block)
    return out
