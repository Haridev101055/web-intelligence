# Web Intelligence

**🌐 Live demo: [https://keralawebintelli.onrender.com](https://keralawebintelli.onrender.com)** *(free instance — first load after inactivity may take ~50 s)*

**Turn any company website into a structured, scored, exportable lead record — with a source URL, a timestamp and a confidence score behind every data point.**

Web Intelligence crawls the public pages of a website you point it at (respecting `robots.txt`), extracts the
company's contacts, decision makers, partners, clients, services, social profiles and tech stack,
then scores the lead 0–100 and writes a full report you can export as CSV / XLSX / JSON / Markdown.

Nothing is invented: every contact, person and relationship carries an `evidence` snippet, a
`source_url`, an `extracted_at` timestamp and a confidence value (`high` / `likely` / `review`).

---

## ✨ What it does

```
URL ─▶ validate (SSRF guard) ─▶ polite crawl ─▶ parse HTML
        ─▶ extract entities ─▶ identify decision makers ─▶ map relationships
        ─▶ score the lead ─▶ save + report + exports
```

| Stage | What happens |
|---|---|
| **1 · Resolve & validate** | URL normalised, scheme restricted to `http(s)`, DNS resolved and every address checked against private / loopback / link-local / reserved ranges (SSRF guard). |
| **2 · Crawl** | Home page first, then internal links ranked by value (`about` › `contact` › `services` › `team` › `partners` › `clients` › `products` › `case-studies` …). `robots.txt` honoured, small politeness delay, `max_pages` budget (default 12, max 30). Sub-domains are not crawled. Diversity caps keep the budget spread over page types. |
| **3 · Parse** | `html.parser` based reader: title, meta description, headings, text blocks, lists/tables, `mailto:` / `tel:` links, JSON-LD / schema.org nodes, `<address>`, generator meta and script URLs. Nav / header / footer chrome is excluded from text so it does not pollute extraction. |
| **4 · Extract** | Emails (level: syntax → domain → MX-style domain check), phones, social profiles, tech stack (GTM, Hotjar, HubSpot, AWS, …), addresses, founded year, head-count, services. |
| **5 · Decision makers** | People found on team / leadership / about pages with their role, plus a seniority ranking (founder / C-level → VP → Director → Manager). |
| **6 · Relationships** | Partners & clients with a relationship type (technology partner, cloud partner, client, …) and evidence sentence. Low-confidence mentions are marked `review` so you know what to verify. |
| **7 · Score** | 0–100 lead score from four weighted dimensions (below), with plain-language gaps telling you what is missing on the website. |
| **8 · Report & export** | 10-section Markdown report + CSV (contacts) + 8-sheet Excel workbook + JSON. |

### Lead score model

| Dimension | Max | Signals |
|---|---:|---|
| **C · Contactability** | 30 | number of email channels, role-based inboxes (sales@, hello@ …), phone number, contact records |
| **R · Reach / relevance** | 30 | industry confidence, number of services, presence of about + services pages |
| **I · Identity** | 20 | description quality, address, founded year, head-count, social profiles |
| **D · Decision access** | 20 | named decision makers and their seniority |

Grades: **high** ≥ 75 · **good** ≥ 55 · **moderate** ≥ 35 · **low** < 35.

---

## 🔐 Guardrails & ethics

- **Public pages only** — no logins, no paywalls, no CAPTCHAs, no auth bypass.
- **`robots.txt` is respected** by default; a page disallowed by robots is skipped and logged.
- **SSRF protection** — private, loopback, link-local (169.254.x.x) and reserved addresses are
  blocked *after* DNS resolution, so redirect tricks do not work.
- **Politeness** — 0.2 s default delay between requests, small page budget per run.
- **Confidence ≠ verification** — every extracted fact ships with its evidence sentence, source URL
  and a confidence level. "review" items should be checked by a human before outreach.
- No email deliverability probing, no cold-emailing through the app.

---

## 🚀 Quick start

Requirements: Python 3.11+ (3.10 works too).

```bash
cd web-intelligence
python3 -m venv .venv && . .venv/bin/activate     # optional but recommended
pip install -r requirements.txt
python3 -m uvicorn app:app --host 0.0.0.0 --port 8000
```

…or let the bundled script do it:

```bash
./run.sh                 # http://localhost:8000
PORT=9000 ./run.sh       # custom port
```

Then open **http://localhost:8000** and click **“Try the demo”** to run the built-in Nexora
Technologies showcase (8 synthetic pages served by the app itself at `/demo-site/`).

### Docker

```bash
docker build -t web-intelligence .
docker run -p 8000:8000 -v web-intelligence-data:/app/data web-intelligence
```

### Render.com (one-click blueprint)

`render.yaml` is included: in Render choose **New → Blueprint** and point it at this repository.
The blueprint sets Python 3.11 and `WEBINTEL_CRAWL_DELAY` on the free plan (ephemeral filesystem —
history resets on redeploy/restart; attach a disk on a paid instance for persistence).
A `Procfile` (`web: uvicorn app:app --host 0.0.0.0 --port $PORT`) is included for Heroku-style hosts.

### Configuration

| Env var | Default | Meaning |
|---|---|---|
| `PORT` | `8000` | Listening port |
| `WEBINTEL_DB` | `data/web-intelligence.db` | SQLite file (history + companies) |
| `WEBINTEL_CRAWL_DELAY` | `0.2` | Seconds between page fetches |

---

## 🧭 The interface

Single-page app (vanilla JS, no build step, no CDNs — works offline):

- **Analyze** — paste a URL, choose crawl depth / page budget, optional ICP filter, run.
  A live job view shows the 6 pipeline stages, a progress bar and a timestamped log.
- **Report tabs** — Overview · Contacts · People · Relations · Score · Report (Markdown).
  Every row is clickable and shows evidence + source URL + confidence badge.
- **Bulk** — paste up to 8 URLs (or upload a `.txt`/`.csv` list) and run them as one group.
- **History** — every analysed company, with score, date and quick open / export / delete.
- **Exports** — one click: CSV contacts, XLSX workbook, JSON, Markdown report.
- **Demo** — `Try the demo` runs the bundled 8-page Nexora Technologies site end-to-end.

---

## 🔌 API reference

Base path: `/api/v1`

| Method | Path | Body / Query | Returns |
|---|---|---|---|
| `GET` | `/health` | — | `{status, version, stats}` |
| `POST` | `/scrape` | `{url, options?}` | `{job_id}` (job runs in the background) |
| `POST` | `/demo` | `{options?}` | `{job_id}` for the built-in demo site |
| `GET` | `/jobs/{job_id}` | — | `{status, pct, steps[], log[], company_id, error}` |
| `POST` | `/bulk` | `{urls: [≤8], options?}` | `{group_id, jobs:[{job_id, url}]}` |
| `GET` | `/bulk/{group_id}` | — | `{id, status, jobs[]}` |
| `GET` | `/companies/{id}` | — | full company object |
| `DELETE` | `/companies/{id}` | — | `{status:"deleted", id}` |
| `GET` | `/history` | — | `{companies:[summary…]}` |
| `GET` | `/reports/{id}` | — | `{markdown}` |
| `GET` | `/export/{id}` | `?format=csv\|xlsx\|json\|md` | file download |

`options`: `{max_pages, depth, respect_robots, icp}` — all optional.

### Company object (shape)

```jsonc
{
  "id": "…", "name": "Nexora Technologies", "domain": "nexoratech.io",
  "industry": "IT Services & Software", "industry_confidence": 0.95,
  "description": "…", "address": "…", "founded": 2018, "employees": "150",
  "addresses":   [{"value", "confidence"}],
  "contacts":    [{"kind": "email|phone", "value", "label", "confidence",
                   "status", "source_url", "extracted_at", "evidence", "validation"}],
  "people":      [{"name", "designation", "evidence", "status", "confidence", "source_url"}],
  "partners":    [{"entity", "relationship_type", "evidence", "status", "confidence", "source_url"}],
  "clients":     [{"entity", "relationship_type", "evidence", "status", "confidence", "source_url"}],
  "services":    [{"name", "evidence", "confidence", "status"}],
  "socials":     [{"platform", "url"}],
  "tech":        ["Google Tag Manager", "Hotjar"],
  "pages":       [{"url", "page_type", "title", "words"}],
  "score":       {"total": 100, "grade": "high", "grade_label": "High confidence",
                  "formula": "C30 + R30 + I20 + D20", "dimensions": […], "gaps": […]},
  "stats":       {"pages": 8, "contacts": 5, "emails": 4, "phones": 1, "people": 4,
                  "partners": 8, "clients": 8, "services": 6, "socials": 3},
  "meta": {…}, "icp": {…}, "icp_match": {…}, "created_at": "…"
}
```

### Example

```bash
curl -s -X POST http://localhost:8000/api/v1/demo -H 'content-type: application/json' -d '{}'
# → {"job_id":"…"}

curl -s http://localhost:8000/api/v1/jobs/<job_id>
# → {"status":"completed","pct":100,"company_id":"…", …}

curl -s "http://localhost:8000/api/v1/export/<company_id>?format=xlsx" -o report.xlsx
```

---

## 🗂 Project structure

```
web-intelligence/
├── app.py                     FastAPI app: routes, job pipeline, exports, static/demo serving
├── engine/
│   ├── fetch.py               SSRF-safe HTTP client, URL normalisation, robots.txt policy
│   ├── page.py                HTMLParser-based page reader (text, links, JSON-LD, mailto/tel…)
│   ├── crawler.py             Prioritised, polite crawler with page classification
│   ├── extract.py             Extraction heuristics (contacts, people, relationships, tech, …)
│   ├── intelligence.py        Industry classification, ICP match, lead score, report builder
│   ├── demo.py                Built-in 8-page demo site (Nexora Technologies) + demo crawl
│   └── store.py               SQLite persistence (companies, history, stats)
├── static/                    index.html · app.js · styles.css · favicon.svg (no build step)
├── data/                      web-intelligence.db (created on first run)
├── requirements.txt · Dockerfile · .dockerignore · run.sh · Procfile · render.yaml
└── README.md
```

Total: ~3,400 lines of Python + ~1,700 lines of HTML/CSS/JS, zero front-end dependencies.

---

## 🧪 Demo mode

`POST /api/v1/demo` crawls a synthetic 8-page company site that the app serves itself at
`/demo-site/` — home, about, services, team, contact, partners, clients, careers.
It contains structured data (JSON-LD), GTM + Hotjar scripts, an address, phone number,
4 inboxes, 4 named people, 8 partners and 8 clients, all with evidence — so the whole pipeline
(including scoring to 100/100) can be exercised offline and deterministically.

---

## ⚠️ Limits (by design)

- JavaScript-rendered content is not executed — only server-side HTML is read.
- Crawl budget defaults to 12 pages (max 30) so runs stay fast and polite.
- Relationship extraction is heuristic: it never invents names, but some low-confidence
  mentions on marketing-heavy sites land in `review` status — check the evidence before outreach.
- Scoring measures *data completeness/quality*, it is not a judgement of the company itself.
- SQLite is single-file; for multi-worker deployments swap it for Postgres in `engine/store.py`.

---

## 📄 License

Provided as-is for internal evaluation and demo purposes. Respect the terms of any site you crawl.
