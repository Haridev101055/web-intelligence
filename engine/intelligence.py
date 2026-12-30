"""
Web Intelligence — scoring, classification & reporting layer.

* ``classify_industry``  — transparent keyword classifier (20 sectors)
* ``icp_match``          — compare the classified sector with a target ICP
* ``score_lead``         — the 100-point lead score: C + R + I + D
* ``executive_summary``  — a short, factual narrative
* ``build_report_md``    — the full Markdown intelligence report

Nothing here invents data: every sentence is derived from the extracted,
source-backed records.
"""
from __future__ import annotations

import datetime as _dt
import re

# --------------------------------------------------------------------------
# Industry classification
# --------------------------------------------------------------------------
INDUSTRY_KEYWORDS: dict[str, list[str]] = {
    "IT Services & Software": [
        "software", "saas", "cloud", "cloud migration", "cloud infrastructure", "devops",
        "artificial intelligence", "applied ai", "ai", "machine learning", "llm", "ml",
        "data analytics", "data platform", "analytics", "data engineering", "business intelligence",
        "it services", "it consulting", "cybersecurity", "managed services", "managed cloud",
        "app development", "web development", "software development", "software engineering",
        "api", "platform engineering", "digital transformation", "automation", "erp", "crm",
        "tech company", "technology company", "technology solutions", "tech solutions",
    ],
    "E-commerce & Retail": [
        "e-commerce", "ecommerce", "online store", "retail", "marketplace", "shop online",
        "consumer goods", "merchandise", "storefront", "dropshipping",
    ],
    "Healthcare & Life Sciences": [
        "healthcare", "health care", "medical", "clinic", "hospital", "patient", "biotech",
        "pharmaceutical", "pharma", "life sciences", "diagnostics", "wellness", "telehealth",
        "healthtech", "medtech",
    ],
    "Finance & Banking": [
        "bank", "banking", "financial services", "finance", "fintech", "payments", "lending",
        "insurance", "investment", "wealth management", "accounting", "mortgage", "trading",
    ],
    "Education & EdTech": [
        "education", "edtech", "e-learning", "elearning", "learning platform", "school",
        "university", "college", "courses", "training programs", "students", "academy",
    ],
    "Manufacturing & Industrial": [
        "manufacturing", "industrial", "factory", "machinery", "automation equipment",
        "production line", "industrial equipment", "engineering works", "fabrication",
        "metalworks", "plc", "plant",
    ],
    "Marketing & Advertising": [
        "marketing", "advertising", "branding", "seo", "search engine optimization",
        "social media marketing", "content marketing", "digital marketing", "campaign",
        "creative agency", "media buying", "public relations",
    ],
    "Consulting & Professional Services": [
        "consulting", "consultancy", "advisory", "management consulting", "business consulting",
        "strategy consulting", "professional services", "business services",
    ],
    "Real Estate & Construction": [
        "real estate", "property", "properties", "construction", "architecture", "builders",
        "housing", "leasing", "rentals", "realty",
    ],
    "Logistics & Supply Chain": [
        "logistics", "supply chain", "shipping", "freight", "warehousing", "warehouse",
        "courier", "delivery services", "fleet", "transportation", "3pl",
    ],
    "Hospitality & Travel": [
        "hospitality", "hotel", "resort", "travel", "tourism", "airline", "vacation",
        "booking", "guest", "travel agency",
    ],
    "Energy & Utilities": [
        "energy", "solar", "renewable", "utilities", "electricity", "oil and gas", "oil & gas",
        "power generation", "clean energy", "battery", "grid",
    ],
    "Media & Entertainment": [
        "media", "entertainment", "film", "music", "video production", "gaming", "streaming",
        "broadcast", "publishing", "news", "podcast",
    ],
    "Legal Services": [
        "law firm", "lawyer", "attorney", "legal services", "litigation", "solicitors",
        "legal advice", "counsel",
    ],
    "HR & Recruiting": [
        "recruiting", "recruitment", "staffing", "human resources", "hr", "talent",
        "headhunting", "hiring solutions", "workforce",
    ],
    "Automotive": [
        "automotive", "automobile", "car dealer", "dealership", "vehicle", "electric vehicle",
        "auto parts", "car rental", "mobility",
    ],
    "Telecommunications": [
        "telecom", "telecommunications", "broadband", "wireless", "mobile network", "5g",
        "internet service provider", "isp", "fiber", "fibre", "voip",
    ],
    "Food & Beverage": [
        "food", "beverage", "restaurant", "cafe", "catering", "bakery", "drinks", "coffee",
        "food processing", "dining",
    ],
    "Non-profit & NGO": [
        "non-profit", "nonprofit", "ngo", "charity", "foundation", "donation", "social impact",
        "volunteers", "humanitarian",
    ],
    "Agriculture": [
        "agriculture", "farming", "crops", "agritech", "agri-tech", "livestock", "seeds",
        "harvest", "agronomy",
    ],
}

# Broad groupings used to grade an ICP match as strong / partial / none.
INDUSTRY_FAMILY = {
    "IT Services & Software": "technology",
    "Telecommunications": "technology",
    "Media & Entertainment": "technology",
    "Finance & Banking": "finance",
    "Consulting & Professional Services": "professional",
    "Legal Services": "professional",
    "HR & Recruiting": "professional",
    "Marketing & Advertising": "professional",
    "Healthcare & Life Sciences": "care",
    "Education & EdTech": "care",
    "Manufacturing & Industrial": "industry",
    "Energy & Utilities": "industry",
    "Logistics & Supply Chain": "industry",
    "Automotive": "industry",
    "Agriculture": "industry",
    "Real Estate & Construction": "property",
    "Hospitality & Travel": "leisure",
    "Food & Beverage": "leisure",
    "E-commerce & Retail": "commerce",
    "Non-profit & NGO": "community",
}

_STOP_TOKENS = {"and", "or", "the", "of", "for", "services", "service", "solutions", "solution"}


def _kw_count(text: str, kw: str) -> int:
    if " " in kw or "&" in kw or "-" in kw:
        return len(re.findall(re.escape(kw), text))
    return len(re.findall(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text))


def classify_industry(profile: dict, services: list[dict], pages: list) -> tuple[str, float]:
    """Pick the best-fitting sector from the description, services and headings."""
    bits = [
        str(profile.get("name") or ""),
        str(profile.get("description") or ""),
    ]
    bits += [str(s.get("name") or "") for s in (services or [])]
    for page in (pages or [])[:8]:
        bits += [h.get("text", "") for h in getattr(page, "headings", [])[:8]]
    text = " ".join(bits).lower()
    text = re.sub(r"\s+", " ", text)[:12000]

    scores: dict[str, int] = {}
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            n = _kw_count(text, kw)
            if n:
                score += n * (3 if " " in kw else 1)
        if score:
            scores[industry] = score

    if not scores:
        return "General business", 0.25

    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top, top_score = ordered[0]
    second_score = ordered[1][1] if len(ordered) > 1 else 0

    conf = 0.45 + 0.085 * min(top_score, 6)
    if second_score and second_score >= top_score * 0.8:
        conf -= 0.15
    conf = max(0.3, min(0.95, round(conf, 2)))
    return top, conf


def icp_match(industry: str, icp: str) -> str:
    """Return 'strong' / 'partial' / 'none' for a target-industry comparison."""
    if not icp:
        return ""
    if not industry:
        return "none"
    if industry.strip().lower() == icp.strip().lower():
        return "strong"
    if INDUSTRY_FAMILY.get(industry) and INDUSTRY_FAMILY.get(industry) == INDUSTRY_FAMILY.get(icp):
        return "partial"
    a = {w for w in re.split(r"[^a-z]+", industry.lower()) if w and w not in _STOP_TOKENS}
    b = {w for w in re.split(r"[^a-z]+", icp.lower()) if w and w not in _STOP_TOKENS}
    if a & b:
        return "partial"
    return "none"


# --------------------------------------------------------------------------
# Lead scoring — C + R + I + D
# --------------------------------------------------------------------------
GRADE_THRESHOLDS = [(75, "high", "High confidence"), (55, "good", "Likely"),
                    (35, "moderate", "Needs review"), (0, "low", "Low signal")]


def _grade(total: int) -> tuple[str, str]:
    for cut, grade, label in GRADE_THRESHOLDS:
        if total >= cut:
            return grade, label
    return "low", "Low signal"


def _pct(score: int, max_: int) -> int:
    return int(round(score / max_ * 100)) if max_ else 0


def _item(label: str, earned: int, max_: int, detail: str, advice: str = "",
          ok: bool | None = None) -> dict:
    if ok is None:
        ok = earned >= max_
    return {"label": label, "earned": earned, "max": max_, "ok": bool(ok),
            "detail": detail, "advice": advice}


def score_lead(c: dict, icp: str = "") -> dict:
    """Compute the transparent 100-point lead score for a company bundle."""
    contacts = c.get("contacts") or []
    emails = [x for x in contacts if x.get("kind") == "email"]
    phones = [x for x in contacts if x.get("kind") == "phone"]
    people = c.get("people") or []
    partners = c.get("partners") or []
    clients = c.get("clients") or []
    services = c.get("services") or []
    socials = c.get("socials") or []
    addresses = c.get("addresses") or []
    pages = c.get("pages") or []
    desc = (c.get("description") or "").strip()
    industry = c.get("industry") or ""
    ind_conf = float(c.get("industry_confidence") or 0)

    # ---- C · Contact completeness (30) -----------------------------------
    domain_emails = [e for e in emails
                     if (e.get("validation") or {}).get("domain_matches_website")]
    c_items = [
        _item("Valid email address found", 10 if emails else 0, 10,
              f"{len(emails)} email(s) found" if emails else "no email addresses found",
              "Publish a business email address on the contact page"),
        _item("Email on company domain", 8 if domain_emails else 0, 8,
              domain_emails[0]["value"] if domain_emails else
              ("only free-mail addresses found" if emails else "no company-domain email found"),
              "Use an email on the company's own domain (e.g. hello@yourdomain.com)"),
        _item("Phone number found", 6 if phones else 0, 6,
              f"{phones[0]['value']} ({phones[0].get('label', 'Phone')})" if phones else "no phone number found",
              "Add a publicly listed phone number"),
        _item("3+ contact points", 6 if len(contacts) >= 3 else 0, 6,
              f"{len(contacts)} contact record(s) found",
              "List more contact channels (email, phone, support desk)"),
    ]

    # ---- R · Relevance (30) ----------------------------------------------
    page_types = {p.get("page_type") for p in pages}
    has_about = "about" in page_types
    has_services = "services" in page_types or "products" in page_types
    if icp:
        level = icp_match(industry, icp)
        earned = {"strong": 10, "partial": 5}.get(level, 0)
        r_items = [
            _item("Industry classified", 10 if ind_conf >= 0.5 else 0, 10,
                  f"{industry} · {round(ind_conf * 100)}% confidence",
                  "Describe the business clearly so the industry can be classified"),
            _item("3+ services identified", 10 if len(services) >= 3 else 0, 10,
                  f"{len(services)} service(s) identified",
                  "List the company's services or products on a dedicated page"),
            _item(f"Target industry match — {icp}", earned, 10,
                  {"strong": "strong match with the selected target industry",
                   "partial": "partial match with the selected target industry",
                   "none": f"classified as {industry}, outside the target industry"}.get(level, "no match"),
                  "Consider whether this lead fits your ideal customer profile",
                  ok=(level == "strong")),
        ]
    else:
        r_items = [
            _item("Industry classified", 10 if ind_conf >= 0.5 else 0, 10,
                  f"{industry} · {round(ind_conf * 100)}% confidence",
                  "Describe the business clearly so the industry can be classified"),
            _item("3+ services identified", 10 if len(services) >= 3 else 0, 10,
                  f"{len(services)} service(s) identified",
                  "List the company's services or products on a dedicated page"),
            _item("About & services pages found", 10 if (has_about and has_services) else 0, 10,
                  "dedicated about + services pages crawled" if (has_about and has_services)
                  else "missing a dedicated about or services page",
                  "Add an About page and a Services page"),
        ]
    # ---- I · Business information (20) ------------------------------------
    i_items = [
        _item("Company description present", 8 if len(desc) >= 60 else 0, 8,
              f"{len(desc)} characters of description" if desc else "no description found",
              "Improve the company description with what the business does"),
        _item("Office address found", 5 if addresses else 0, 5,
              (addresses[0].get("value") or "")[:80] if addresses else "no address found",
              "Publish the head-office address"),
        _item("Founded year known", 3 if c.get("founded") else 0, 3,
              f"founded {c.get('founded')}" if c.get("founded") else "no founding year found",
              "State the founding year"),
        _item("Team size known", 2 if c.get("employees") else 0, 2,
              f"{c.get('employees')} employees" if c.get("employees") else "team size not stated",
              "Mention the team size"),
        _item("Social profile linked", 2 if socials else 0, 2,
              ", ".join(x.get("platform", "") for x in socials[:4]) if socials else "no social profiles found",
              "Link at least one social profile (LinkedIn, X …)"),
    ]

    # ---- D · Decision makers (20) -----------------------------------------
    clevel = [p for p in people if p.get("is_clevel")]
    d_items = [
        _item("Decision maker identified", 10 if people else 0, 10,
              f"{people[0]['name']} — {people[0].get('designation', '')}".strip(" —") if people
              else "no named decision makers found",
              "Publish a leadership page with named executives"),
        _item("Founder or C-level identified", 5 if clevel else 0, 5,
              clevel[0]["name"] if clevel else "no founder or C-level executive found",
              "Name a founder or C-level executive"),
        _item("2+ decision makers", 5 if len(people) >= 2 else 0, 5,
              f"{len(people)} decision maker(s) identified",
              "List more than one decision maker"),
    ]

    dimensions = []
    for code, name, items, max_ in (
        ("C", "Contact completeness", c_items, 30),
        ("R", "Relevance", r_items, 30),
        ("I", "Business information", i_items, 20),
        ("D", "Decision makers", d_items, 20),
    ):
        score = sum(it["earned"] for it in items)
        dimensions.append({
            "code": code, "name": name, "score": score, "max": max_,
            "pct": _pct(score, max_),
            "items": [{k: it[k] for k in ("label", "detail", "ok", "earned", "max")} for it in items],
            "_advice": [it["advice"] for it in items if not it["ok"] and it.get("advice")],
        })

    total = sum(d["score"] for d in dimensions)
    grade, label = _grade(total)
    gaps = [adv for d in dimensions for adv in d["_advice"]][:4]
    for d in dimensions:
        d.pop("_advice", None)

    return {
        "total": total,
        "grade": grade,
        "grade_label": label,
        "formula": "C + R + I + D",
        "dimensions": dimensions,
        "gaps": gaps,
    }


# --------------------------------------------------------------------------
# Reporting helpers
# --------------------------------------------------------------------------
STATUS_LABEL = {"high": "High confidence", "likely": "Likely", "review": "Needs review"}


def _pct_str(conf) -> str:
    try:
        return f"{round(float(conf) * 100)}%"
    except (TypeError, ValueError):
        return "—"


def _cell(text) -> str:
    """Make text safe inside a markdown table cell."""
    return str(text or "").replace("|", "\\|").replace("\n", " ").strip() or "—"


def _link(url: str, label: str | None = None) -> str:
    if not url:
        return "—"
    label = label or url
    return f"[{label}]({url})"


def _short(url: str) -> str:
    try:
        u = re.sub(r"^https?://(www\.)?", "", str(url or ""))
        return u.rstrip("/") or str(url)
    except Exception:
        return str(url)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def executive_summary(c: dict) -> str:
    name = c.get("name") or "This company"
    industry = (c.get("industry") or "").strip()
    if industry and industry != "General business":
        ind_phrase = f"{'an' if industry[0].lower() in 'aeiou' else 'a'} {industry} company"
    else:
        ind_phrase = "a business"
    town = f", headquartered at {c['address']}" if c.get("address") else ""
    score = c.get("score") or {}
    desc = (c.get("description") or "").strip()

    out = [f"{name} is {ind_phrase}{town}."]
    if desc:
        out.append(desc if desc.endswith(".") else desc + ".")

    contacts = c.get("contacts") or []
    people = c.get("people") or []
    partners = c.get("partners") or []
    clients = c.get("clients") or []
    services = c.get("services") or []

    pages_n = len(c.get("pages") or [])
    found = []
    if contacts:
        found.append(_plural(len(contacts), "contact record"))
    if people:
        found.append(_plural(len(people), "decision maker"))
    if partners:
        found.append(_plural(len(partners), "partner reference"))
    if clients:
        found.append(_plural(len(clients), "client reference"))
    if services:
        found.append(_plural(len(services), "service"))
    if found:
        out.append(f"Web Intelligence analysed {_plural(pages_n, 'public page')} and found " + ", ".join(found) + ".")
    else:
        out.append(f"Web Intelligence analysed {_plural(pages_n, 'public page')}.")

    if score:
        out.append(f"The lead score is {score.get('total', 0)}/100 ({score.get('grade_label', '—')}), "
                   f"scored as {score.get('formula', 'C + R + I + D')}.")

    strengths = []
    if any((x.get("kind") == "email") for x in contacts):
        strengths.append("a public email channel")
    if people:
        strengths.append("named leadership")
    if services:
        strengths.append("clearly listed services")
    if partners or clients:
        strengths.append("evidence-backed business relationships")
    if strengths:
        out.append("Strongest signals: " + ", ".join(strengths) + ".")

    gaps = score.get("gaps") or []
    if gaps:
        out.append("Main gaps: " + "; ".join(g.rstrip(".").lower() for g in gaps[:2]) + ".")

    return " ".join(out)


# --------------------------------------------------------------------------
# Full Markdown report
# --------------------------------------------------------------------------
def build_report_md(c: dict) -> str:
    L: list[str] = []
    name = c.get("name") or "Unknown company"
    score = c.get("score") or {}
    stats = c.get("stats") or {}
    lines: list[str] = []

    def add(s: str = "") -> None:
        lines.append(s)

    add(f"# {name}")
    add("### Web Intelligence Report")
    add()
    add(f"**Website:** {_link(c.get('url') or '', c.get('domain') or c.get('url') or '')} · "
        f"**Industry:** {c.get('industry') or 'Unclassified'} · "
        f"**Lead score:** {score.get('total', 0)}/100 ({score.get('grade_label', '—')})")
    gen = (c.get("meta") or {}).get("generated_at") or c.get("created_at") or ""
    try:
        when = _dt.datetime.fromisoformat(gen.replace("Z", "+00:00")).strftime("%d %b %Y, %H:%M UTC")
    except (ValueError, AttributeError):
        when = gen[:16]
    add(f"Generated {when} · {stats.get('pages', 0)} pages analysed · Web Intelligence")
    add()
    add("---")
    add()
    add("## Executive summary")
    add()
    add(executive_summary(c))
    add()

    findings: list[str] = []
    emails = [x for x in (c.get("contacts") or []) if x.get("kind") == "email"]
    phones = [x for x in (c.get("contacts") or []) if x.get("kind") == "phone"]
    if emails:
        preferred = next((e for e in emails
                          if (e.get("label") or "").lower() in
                          ("general enquiries", "sales", "business development")), emails[0])
        findings.append(f"**Contact:** {_plural(len(emails), 'email')} and {_plural(len(phones), 'phone number')} — "
                        f"e.g. `{preferred['value']}` ({preferred.get('label', 'contact')}, "
                        f"{_pct_str(preferred.get('confidence'))} confidence)")
    if c.get("people"):
        plist = c["people"]
        first = plist[0]
        extra = f" (+{len(plist) - 1} more)" if len(plist) > 1 else ""
        findings.append(f"**Leadership:** {first['name']} — {first.get('designation', '')}{extra}")
    if c.get("partners"):
        findings.append("**Partners:** " + ", ".join(p["entity"] for p in c["partners"][:4]) +
                        (f" (+{len(c['partners']) - 4} more)" if len(c["partners"]) > 4 else ""))
    if c.get("clients"):
        findings.append("**Clients:** " + ", ".join(p["entity"] for p in c["clients"][:4]) +
                        (f" (+{len(c['clients']) - 4} more)" if len(c["clients"]) > 4 else ""))
    if c.get("services"):
        findings.append("**Services:** " + ", ".join(s["name"] for s in c["services"][:5]) +
                        (f" (+{len(c['services']) - 5} more)" if len(c["services"]) > 5 else ""))
    if c.get("tech"):
        findings.append("**Technology fingerprint:** " + ", ".join(c["tech"][:8]))
    if c.get("addresses"):
        findings.append("**Location:** " + c["addresses"][0]["value"])
    if findings:
        add("**Key findings**")
        add()
        for f in findings:
            add(f"- {f}")
        add()
    add("---")
    add()

    # ---- 1. Company profile -------------------------------------------------
    add("## 1. Company profile")
    add()
    add("| Field | Value |")
    add("| --- | --- |")
    add(f"| Company | {_cell(name)} |")
    add(f"| Website | {_cell(c.get('domain') or c.get('url'))} |")
    add(f"| Industry | {_cell(c.get('industry') or 'Unclassified')} · {_pct_str(c.get('industry_confidence'))} confidence |")
    add(f"| Founded | {_cell(c.get('founded') or '—')} |")
    add(f"| Team size | {_cell(str(c.get('employees')) + ' people' if c.get('employees') else '—')} |")
    add(f"| Headquarters | {_cell(c.get('address') or '—')} |")
    if c.get("icp"):
        add(f"| Target industry (ICP) | {_cell(c['icp'])} · {_cell(c.get('icp_match') or '—')} match |")
    add(f"| Description | {_cell(c.get('description') or '—')} |")
    add()

    # ---- 2. Lead score ------------------------------------------------------
    add("## 2. Lead score")
    add()
    add(f"**{score.get('total', 0)} / 100 — {score.get('grade_label', '—')}** · formula `{score.get('formula', 'C + R + I + D')}`")
    add()
    add("| Dimension | Score | Max | Coverage |")
    add("| --- | --- | --- | --- |")
    for d in score.get("dimensions") or []:
        add(f"| {d['code']} · {_cell(d['name'])} | {d['score']} | {d['max']} | {d['pct']}% |")
    add()
    for d in score.get("dimensions") or []:
        add(f"### {d['code']} · {d['name']} — {d['score']}/{d['max']}")
        add()
        for it in d.get("items") or []:
            box = "x" if it.get("ok") else " "
            detail = f" — {it['detail']}" if it.get("detail") else ""
            add(f"- [{box}] {it['label']}{detail} · {it['earned']}/{it['max']}")
        add()
    gaps = score.get("gaps") or []
    if gaps:
        add("### Next best actions")
        add()
        for g in gaps:
            add(f"- {g}")
        add()

    # ---- 3. Contacts ----------------------------------------------------------
    add("## 3. Contacts")
    add()
    contacts = c.get("contacts") or []
    if contacts:
        add("| Contact | Type | Category | Confidence | Status | Source |")
        add("| --- | --- | --- | --- | --- | --- |")
        for x in contacts:
            add(f"| `{_cell(x['value'])}` | {_cell(x.get('kind', '').title())} | {_cell(x.get('label'))} | "
                f"{_pct_str(x.get('confidence'))} | {STATUS_LABEL.get(x.get('status'), x.get('status'))} | "
                f"{_cell(_short(x.get('source_url')))} |")
        add()
        if emails:
            add("**Email addresses for outreach**")
            add()
            for x in emails:
                add(f"- `{x['value']}` — {x.get('label', 'contact')} ({_pct_str(x.get('confidence'))} confidence)")
            add()
    else:
        add("No public email addresses or phone numbers were found on the crawled pages.")
        add()

    # ---- 4. Decision makers -----------------------------------------------------
    add("## 4. Decision makers")
    add()
    people = c.get("people") or []
    if people:
        add("| Name | Designation | Confidence | Status | Source |")
        add("| --- | --- | --- | --- | --- |")
        for p in people:
            add(f"| {_cell(p['name'])} | {_cell(p.get('designation'))} | {_pct_str(p.get('confidence'))} | "
                f"{STATUS_LABEL.get(p.get('status'), p.get('status'))} | {_cell(_short(p.get('source_url')))} |")
        add()
        add("**Evidence**")
        add()
        for p in people[:6]:
            ev = (p.get("evidence") or "").strip()
            if ev:
                add(f"- **{p['name']}** — “{ev}” ({_link(p.get('source_url') or '', _short(p.get('source_url')))})")
        add()
    else:
        add("No named founders, executives or directors were publicly listed on the crawled pages.")
        add()

    # ---- 5. Partners -------------------------------------------------------------
    def rel_section(title: str, items: list[dict], empty_msg: str) -> None:
        add(f"## {title}")
        add()
        if not items:
            add(empty_msg)
            add()
            return
        add("| Entity | Relationship | Confidence | Status | Source |")
        add("| --- | --- | --- | --- | --- |")
        for p in items:
            add(f"| {_cell(p['entity'])} | {_cell(p.get('relationship_type'))} | {_pct_str(p.get('confidence'))} | "
                f"{STATUS_LABEL.get(p.get('status'), p.get('status'))} | {_cell(_short(p.get('source_url')))} |")
        add()
        add("**Evidence**")
        add()
        for p in items[:8]:
            ev = (p.get("evidence") or "").strip()
            if ev:
                add(f"- **{p['entity']}** — “{ev}” ({_link(p.get('source_url') or '', _short(p.get('source_url')))})")
        add()

    rel_section("5. Partners", c.get("partners") or [],
                "No partnership evidence was found on the crawled pages. "
                "Relationships are only reported when the surrounding context supports them.")
    rel_section("6. Clients", c.get("clients") or [],
                "No client or customer references were identified from public evidence on the crawled pages.")

    # ---- 7. Services ---------------------------------------------------------------
    add("## 7. Services & products")
    add()
    services = c.get("services") or []
    if services:
        add("| Service | Confidence | Evidence |")
        add("| --- | --- | --- |")
        for s in services:
            add(f"| {_cell(s['name'])} | {_pct_str(s.get('confidence'))} | {_cell(s.get('evidence'))} |")
        add()
    else:
        add("No services or products were clearly identified on the crawled pages.")
        add()

    # ---- 8. Digital footprint ---------------------------------------------------------
    add("## 8. Digital footprint")
    add()
    socials = c.get("socials") or []
    if socials:
        add("| Platform | Profile | Confidence |")
        add("| --- | --- | --- |")
        for s in socials:
            add(f"| {_cell(s.get('platform'))} | {_link(s.get('url') or '', s.get('url') or '')} | {_pct_str(s.get('confidence'))} |")
        add()
    else:
        add("No social profiles were linked from the crawled pages.")
        add()
    if c.get("tech"):
        add("**Technology fingerprint:** " + ", ".join(c["tech"]))
        add()
    if c.get("addresses") and len(c["addresses"]) > 1:
        add("**Other locations found**")
        add()
        for a in c["addresses"][1:]:
            add(f"- {a['value']} ({_pct_str(a.get('confidence'))} confidence)")
        add()

    # ---- 9. Pages analysed ---------------------------------------------------------------
    add("## 9. Pages analysed")
    add()
    pages = c.get("pages") or []
    if pages:
        add("| # | Page | Type | Words | URL |")
        add("| --- | --- | --- | --- | --- |")
        for i, p in enumerate(pages, 1):
            add(f"| {i} | {_cell(p.get('title') or '—')} | {_cell(p.get('page_type'))} | {p.get('words', 0)} | "
                f"{_cell(_short(p.get('url')))} |")
        add()

    # ---- 10. Method ------------------------------------------------------------------------
    add("## 10. Method, confidence & limits")
    add()
    add("- Every extracted record keeps its **source URL**, **extraction timestamp** and **confidence score**.")
    add("- **Status buckets** — High confidence (≥ 90%), Likely (≥ 68%), Needs review (< 68%).")
    add("- Web Intelligence reports only what public pages state. Missing information is left empty — nothing is invented.")
    add("- Confidence is not verification. Verify contact details independently before outreach.")
    add("- Only publicly accessible pages were analysed; robots.txt was respected and private/internal addresses were blocked.")
    add()

    L = lines
    return "\n".join(L).strip() + "\n"
