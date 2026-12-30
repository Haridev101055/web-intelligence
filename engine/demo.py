"""
Web Intelligence — bundled demo company website (Nexora Technologies).

A small, fully fictional company site that powers the zero-network demo
mode.  The same HTML is served under ``/demo-site/`` so every "source"
link in a demo report opens the exact page the record came from.

All content is fictional and deterministic, crafted to exercise every
extractor: JSON-LD organisation data, mailto/tel links, leadership
cards, evidence-backed partners and clients, services, socials.
"""
from __future__ import annotations

DEMO_START_URL = "https://nexoratech.io/"
DEMO_DOMAIN = "nexoratech.io"
DEMO_NAME = "Nexora Technologies"

_ORG_JSONLD = """{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "Nexora Technologies",
  "url": "https://nexoratech.io",
  "description": "Nexora Technologies helps enterprises modernise cloud infrastructure, unlock data analytics and deploy applied AI solutions that deliver measurable business outcomes.",
  "foundingDate": "2018",
  "numberOfEmployees": {"@type": "QuantitativeValue", "value": "150"},
  "address": {
    "@type": "PostalAddress",
    "streetAddress": "123 Innovation Drive, Suite 400",
    "addressLocality": "San Francisco",
    "addressRegion": "CA",
    "postalCode": "94105",
    "addressCountry": "US"
  },
  "founder": [
    {"@type": "Person", "name": "Sofia Alvarez", "jobTitle": "Founder & CEO"}
  ],
  "contactPoint": {
    "@type": "ContactPoint",
    "contactType": "sales",
    "telephone": "+1-415-555-0198",
    "email": "sales@nexoratech.io"
  },
  "sameAs": [
    "https://www.linkedin.com/company/nexora-technologies",
    "https://x.com/nexoratech",
    "https://github.com/nexoratech"
  ]
}"""

_CSS = """
:root{--bg:#070b16;--panel:#0e1526;--line:#1d2a44;--txt:#e7ecf7;--mut:#93a1bd;--acc:#38bdf8;--acc2:#818cf8}
*{box-sizing:border-box}
body{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
background:radial-gradient(900px 500px at 85% -10%,#16224a 0%,var(--bg) 55%);color:var(--txt);line-height:1.6}
a{color:var(--acc);text-decoration:none}
a:hover{text-decoration:underline}
.demo-bar{background:#0b1224;border-bottom:1px solid var(--line);font-size:12px;color:var(--mut);
padding:8px 24px;text-align:center;letter-spacing:.04em}
.demo-bar b{color:var(--acc2)}
.site-head{display:flex;align-items:center;justify-content:space-between;gap:24px;
padding:18px 40px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.brand{font-weight:800;font-size:18px;color:var(--txt);letter-spacing:-.02em}
.brand span{color:var(--acc)}
.site-head nav{display:flex;gap:20px;flex-wrap:wrap;font-size:14px}
.site-head nav a{color:var(--mut)}
.site-head nav a.active,.site-head nav a:hover{color:var(--txt)}
main{max-width:1060px;margin:0 auto;padding:48px 28px 80px}
.eyebrow{font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--acc);font-weight:700}
h1{font-size:44px;line-height:1.12;letter-spacing:-.03em;margin:10px 0 18px}
h2{font-size:26px;letter-spacing:-.02em;margin:44px 0 10px}
h3{font-size:18px;margin:0 0 6px}
.lede{font-size:19px;color:#c6d2e8;max-width:760px}
.note{color:var(--mut);max-width:760px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin-top:18px}
.card,.person{background:linear-gradient(180deg,#101a31,#0c1426);border:1px solid var(--line);border-radius:14px;padding:20px}
.card p,.person p{color:var(--mut);margin:0;font-size:14.5px}
.person .role{color:var(--acc2);font-weight:600;font-size:13.5px;letter-spacing:.02em;margin:0 0 8px}
.people{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin-top:18px}
.logo-wall{display:flex;gap:14px;flex-wrap:wrap;margin-top:18px}
.logo-wall img{height:44px;width:auto;background:#0b1224;border:1px solid var(--line);border-radius:10px;padding:10px 14px}
ul{margin:8px 0;padding-left:20px}li{margin:6px 0}
address{font-style:normal;background:#0d1528;border:1px solid var(--line);border-radius:12px;padding:16px 18px;max-width:420px}
.btn{display:inline-block;margin-top:18px;background:linear-gradient(90deg,var(--acc),var(--acc2));color:#04101f;
font-weight:700;padding:10px 18px;border-radius:10px}
footer{border-top:1px solid var(--line);padding:28px 40px 44px;color:var(--mut);font-size:13.5px}
footer address{background:none;border:0;padding:0;max-width:none;color:var(--mut);margin-bottom:8px}
"""

_NAV = [
    ("/demo-site/services", "Services"),
    ("/demo-site/about", "About"),
    ("/demo-site/team", "Leadership"),
    ("/demo-site/partners", "Partners"),
    ("/demo-site/clients", "Clients"),
    ("/demo-site/careers", "Careers"),
    ("/demo-site/contact", "Contact"),
]


def _layout(title: str, description: str, body: str, active: str = "", extra_head: str = "") -> str:
    nav_items = []
    for href, label in _NAV:
        cls = ' class="active"' if href == active else ""
        nav_items.append(f'<a href="{href}"{cls}>{label}</a>')
    nav = "\n".join(nav_items)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<meta property="og:site_name" content="Nexora Technologies">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
{extra_head}
<style>{_CSS}</style>
</head>
<body>
<div class="demo-bar">DEMO WEBSITE · <b>Nexora Technologies</b> is a fictional company bundled with Web Intelligence</div>
<header class="site-head">
  <a class="brand" href="/demo-site/">Nexora<span>.</span>Technologies</a>
  <nav>
{nav}
  </nav>
</header>
<main>
{body}
</main>
<footer>
  <address>123 Innovation Drive, Suite 400, San Francisco, CA 94105, United States</address>
  <p>Talk to us: <a href="mailto:hello@nexoratech.io">hello@nexoratech.io</a> · <a href="tel:+14155550198">+1 (415) 555-0198</a></p>
  <p>© 2026 Nexora Technologies, Inc. All rights reserved.</p>
</footer>
</body>
</html>"""


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
_HOME = _layout(
    "Nexora Technologies — Enterprise AI, Cloud & Data Analytics",
    "Nexora Technologies helps enterprises modernise cloud infrastructure, unlock data analytics and deploy applied AI solutions that deliver measurable business outcomes.",
    """
<section class="hero">
  <p class="eyebrow">Enterprise AI · Cloud · Data</p>
  <h1>Nexora Technologies</h1>
  <p class="lede">Founded in 2018, Nexora Technologies helps mid-market and enterprise teams modernise cloud infrastructure, unlock data analytics and deploy applied AI that delivers measurable business outcomes.</p>
  <p class="note">Trusted by teams at Global Finance Corp, HealthStream Inc and Retail Giants LLC.</p>
</section>
<section>
  <h2>What we do</h2>
  <div class="cards">
    <article class="card"><h3>Cloud Migration</h3><p>Assessment, landing-zone design and zero-downtime migration to AWS, Azure and Google Cloud.</p></article>
    <article class="card"><h3>Data Analytics</h3><p>Modern data platforms, warehouses and dashboards that turn raw events into confident decisions.</p></article>
    <article class="card"><h3>AI Consulting</h3><p>Applied AI strategy, LLM enablement and production machine learning for real business workflows.</p></article>
  </div>
  <p><a class="btn" href="/demo-site/services">Explore our services</a></p>
</section>
""",
    active="/demo-site/",
    extra_head=(
        f'<script type="application/ld+json">\n{_ORG_JSONLD}\n</script>\n'
        '<script defer src="/demo-site/assets/vendor/googletagmanager.js"></script>\n'
        '<script defer src="/demo-site/assets/vendor/hotjar.js"></script>'
    ),
)

_ABOUT = _layout(
    "About — Nexora Technologies",
    "Nexora Technologies was founded in 2018 to help enterprises turn cloud and data investments into measurable outcomes. Headquartered in San Francisco.",
    """
<p class="eyebrow">About us</p>
<h1>About Nexora Technologies</h1>
<p class="lede">Nexora Technologies was founded in 2018 to help mid-market and enterprise teams turn cloud and data investments into measurable outcomes.</p>
<p>Based in San Francisco, our team of 150 professionals spans cloud architecture, data engineering and applied AI. We have delivered programmes for organisations across North America and Europe.</p>
<h2>Our mission</h2>
<p>Make enterprise technology simpler, faster to adopt and accountable to the business. Every engagement starts with a measurable goal and ends with a system the team can run on its own.</p>
<h2>How we work</h2>
<ul>
  <li><strong>Assess first.</strong> We map the current estate and agree the outcome before writing a line of code.</li>
  <li><strong>Build together.</strong> Small senior teams embed with your engineers and transfer knowledge as they go.</li>
  <li><strong>Operate for value.</strong> We stay accountable for reliability, cost and adoption after launch.</li>
</ul>
<h2>Milestones</h2>
<ul>
  <li>2018 — Nexora Technologies founded in San Francisco</li>
  <li>2020 — First enterprise data platform launches in production</li>
  <li>2022 — Applied AI practice opens</li>
  <li>2025 — 150 people across San Francisco and Austin</li>
</ul>
""",
    active="/demo-site/about",
)

_SERVICES = _layout(
    "Services — Nexora Technologies",
    "Cloud migration, data analytics, AI consulting, managed cloud operations and data platform engineering from Nexora Technologies.",
    """
<p class="eyebrow">Services</p>
<h1>Services</h1>
<p class="lede">Nexora Technologies runs three practice areas — cloud, data and applied AI — supported by managed operations.</p>
<div class="cards">
  <article class="card"><h2>Cloud Migration</h2>
    <p>Assessment, landing-zone design and zero-downtime migrations across AWS, Azure and Google Cloud.</p></article>
  <article class="card"><h2>Data Analytics</h2>
    <p>Modern data platforms, warehouse design and executive dashboards built on trusted data.</p></article>
  <article class="card"><h2>AI Consulting</h2>
    <p>Applied AI strategy, LLM enablement and production machine learning for real business workflows.</p></article>
  <article class="card"><h2>Managed Cloud Operations</h2>
    <p>24/7 monitoring, cost optimisation and reliability engineering for cloud estates.</p></article>
  <article class="card"><h2>Data Platform Engineering</h2>
    <p>Streaming pipelines, governance and analytics-ready data models.</p></article>
  <article class="card"><h2>AI Strategy &amp; Enablement</h2>
    <p>Roadmaps, governance and team enablement for responsible AI adoption.</p></article>
</div>
""",
    active="/demo-site/services",
)

_TEAM = _layout(
    "Leadership — Nexora Technologies",
    "Meet the leadership team of Nexora Technologies: Sofia Alvarez, Marcus Chen, Priya Nair and Daniel Okafor.",
    """
<p class="eyebrow">Leadership</p>
<h1>Leadership team</h1>
<p class="lede">Nexora Technologies is led by operators, engineers and scientists who have built and scaled enterprise platforms.</p>
<div class="people">
  <article class="person">
    <h2>Sofia Alvarez</h2>
    <p class="role">Founder &amp; CEO</p>
    <p>Sofia founded Nexora Technologies in 2018 after a decade leading cloud programmes in financial services.</p>
  </article>
  <article class="person">
    <h2>Marcus Chen</h2>
    <p class="role">Chief Technology Officer</p>
    <p>Marcus leads the engineering and data science teams and has shipped large-scale analytics platforms across three continents.</p>
  </article>
  <article class="person">
    <h2>Priya Nair</h2>
    <p class="role">VP of Engineering</p>
    <p>Priya is responsible for delivery quality and platform reliability across every client engagement.</p>
  </article>
  <article class="person">
    <h2>Daniel Okafor</h2>
    <p class="role">Head of Customer Success</p>
    <p>Daniel makes sure every engagement lands measurable value and long-term adoption.</p>
  </article>
</div>
""",
    active="/demo-site/team",
)

_PARTNERS = _layout(
    "Technology Partners — Nexora Technologies",
    "Nexora Technologies partners with Amazon Web Services, Microsoft Azure, Google Cloud, Snowflake, Databricks and Datadog.",
    """
<p class="eyebrow">Partners</p>
<h1>Technology partners</h1>
<p class="lede">Nexora Technologies builds on mature, well-supported platforms so our clients are never locked in.</p>

<h2>Cloud partners</h2>
<p>Our technology partners include Amazon Web Services, Microsoft Azure and Google Cloud.</p>
<p>Nexora Technologies is an AWS Advanced Technology Partner.</p>
<p>The company is a certified Microsoft Azure Partner.</p>

<h2>Data &amp; AI partners</h2>
<p>Snowflake is a certified technology partner of Nexora Technologies.</p>
<p>Databricks is a consulting partner of Nexora Technologies.</p>
<p>Datadog is a monitoring partner of Nexora Technologies.</p>

<div class="logo-wall">
  <img src="/demo-site/assets/hashicorp.svg" alt="HashiCorp logo" width="120" height="44">
  <img src="/demo-site/assets/cloudflare.svg" alt="Cloudflare logo" width="120" height="44">
</div>
""",
    active="/demo-site/partners",
)

_CLIENTS = _layout(
    "Clients — Nexora Technologies",
    "Nexora Technologies works with mid-market and enterprise clients across finance, healthcare and retail.",
    """
<p class="eyebrow">Clients</p>
<h1>Our clients</h1>
<p class="lede">Mid-market and enterprise organisations across finance, healthcare and retail rely on Nexora Technologies.</p>
<h2>Client references</h2>
<p>Trusted by Global Finance Corp, HealthStream Inc and Retail Giants LLC.</p>
<p>Our clients include Meridian Health Group, Northwind Logistics and BlueSky Retail.</p>
<div class="logo-wall">
  <img src="/demo-site/assets/apex.svg" alt="Apex Manufacturing logo" width="160" height="44">
  <img src="/demo-site/assets/summit.svg" alt="Summit Energy logo" width="140" height="44">
</div>
""",
    active="/demo-site/clients",
)

_CONTACT = _layout(
    "Contact — Nexora Technologies",
    "Contact Nexora Technologies: hello@nexoratech.io, sales@nexoratech.io, support@nexoratech.io or +1 (415) 555-0198.",
    """
<p class="eyebrow">Contact</p>
<h1>Contact Nexora Technologies</h1>
<p class="lede">Tell us about your cloud, data or AI goals — we reply within one business day.</p>

<div class="cards">
  <div class="card">
    <h2>General enquiries</h2>
    <p>Email: <a href="mailto:hello@nexoratech.io">hello@nexoratech.io</a></p>
  </div>
  <div class="card">
    <h2>Sales</h2>
    <p>Email: <a href="mailto:sales@nexoratech.io">sales@nexoratech.io</a></p>
    <p>Phone: <a href="tel:+14155550198">+1 (415) 555-0198</a></p>
  </div>
  <div class="card">
    <h2>Support</h2>
    <p>Email: <a href="mailto:support@nexoratech.io">support@nexoratech.io</a></p>
  </div>
</div>

<h2>Headquarters</h2>
<address>123 Innovation Drive, Suite 400, San Francisco, CA 94105, United States</address>
<p>Office hours: Monday to Friday, 9:00–18:00 Pacific Time.</p>
""",
    active="/demo-site/contact",
)

_CAREERS = _layout(
    "Careers — Nexora Technologies",
    "Careers at Nexora Technologies: open roles in engineering, data and design.",
    """
<p class="eyebrow">Careers</p>
<h1>Careers at Nexora Technologies</h1>
<p class="lede">We are growing our team across engineering, data and design.</p>
<h2>Life at Nexora</h2>
<p>Nexora Technologies is a remote-first company with hubs in San Francisco and Austin. Small senior teams, clear ownership and time to do the work properly.</p>
<h2>Benefits</h2>
<ul>
  <li>Comprehensive health, dental and vision cover</li>
  <li>A yearly learning and conference budget</li>
  <li>Flexible hours and a remote-first team</li>
  <li>Equity for every full-time employee</li>
</ul>
<h2>Open roles</h2>
<ul>
  <li>Senior Data Engineer — San Francisco</li>
  <li>Cloud Solutions Architect — Remote</li>
  <li>Product Designer — Austin</li>
</ul>
<p>Send your CV to <a href="mailto:careers@nexoratech.io">careers@nexoratech.io</a>.</p>
""",
    active="/demo-site/careers",
)

# --------------------------------------------------------------------------
# Site map (path → html) used by the /demo-site/ static route
# --------------------------------------------------------------------------
DEMO_SITE: dict[str, str] = {
    "/": _HOME,
    "/about": _ABOUT,
    "/services": _SERVICES,
    "/team": _TEAM,
    "/partners": _PARTNERS,
    "/clients": _CLIENTS,
    "/contact": _CONTACT,
    "/careers": _CAREERS,
}

# Order matters: most valuable pages first (matches the crawler's priorities).
_DEMO_ORDER = [
    ("/", "home"),
    ("/about", "about"),
    ("/services", "services"),
    ("/team", "team"),
    ("/contact", "contact"),
    ("/partners", "partners"),
    ("/clients", "clients"),
    ("/careers", "careers"),
]


def demo_page_url(path: str) -> str:
    path = path or "/"
    return DEMO_START_URL.rstrip("/") + (path if path.startswith("/") else "/" + path)


def get_demo_pages(max_pages: int = 12):
    """Return the bundled demo site as parsed :class:`engine.page.Page` objects."""
    from .page import Page

    pages = []
    for path, page_type in _DEMO_ORDER[:max(1, int(max_pages or 12))]:
        pages.append(Page(demo_page_url(path), DEMO_SITE[path], page_type=page_type))
    return pages


def get_demo_site() -> dict[str, str]:
    """The raw demo website (path → HTML) for the /demo-site/ route."""
    return dict(DEMO_SITE)
