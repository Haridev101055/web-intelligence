"""
Web Intelligence — FastAPI application.

One service serves everything:

    /                     the dashboard (static/index.html)
    /static/*             app.js, styles.css, favicon.svg
    /demo-site/*          the bundled fictional demo website (Nexora Technologies)
    /api/v1/*             the REST API used by the dashboard

Run it with:

    python3 app.py
    # or
    uvicorn app:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import os
import re
import threading
import time
import urllib.parse
import uuid
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import extract
from engine.crawler import crawl_site
from engine.demo import (
    DEMO_DOMAIN, DEMO_NAME, DEMO_START_URL, get_demo_pages, get_demo_site,
)
from engine.fetch import FetchError, normalize_site_url, validate_url
from engine.intelligence import build_report_md, classify_industry, icp_match, score_lead
from engine.store import (
    delete_company as store_delete_company,
    get_company as store_get_company,
    init_db,
    list_companies,
    save_company,
    stats as store_stats,
)

VERSION = "1.0.0"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

init_db()

app = FastAPI(
    title="Web Intelligence API",
    description="Turn any website URL into a structured, source-backed business intelligence report.",
    version=VERSION,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================================================
# Static frontend + bundled demo website
# ==========================================================================
if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

_DEMO_SITE = get_demo_site()
_DEMO_IMAGES = {
    "hashicorp.svg": "HashiCorp",
    "cloudflare.svg": "Cloudflare",
    "apex.svg": "Apex Manufacturing",
    "summit.svg": "Summit Energy",
}


def _brand_svg(label: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="180" height="44" viewBox="0 0 180 44">'
        '<rect width="180" height="44" rx="9" fill="#0b1224"/>'
        f'<text x="90" y="27" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="12.5" font-weight="600" fill="#93a1bd">{label}</text></svg>'
    )


@app.get("/", include_in_schema=False)
def serve_index():
    index = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index):
        return FileResponse(index, media_type="text/html")
    return HTMLResponse("<h1>Web Intelligence</h1><p>Frontend files missing (static/index.html).</p>")


@app.get("/favicon.ico", include_in_schema=False)
def serve_favicon():
    icon = os.path.join(STATIC_DIR, "favicon.svg")
    if os.path.exists(icon):
        return FileResponse(icon, media_type="image/svg+xml")
    return Response(status_code=204)


@app.get("/demo-site", include_in_schema=False)
def demo_site_redirect():
    return RedirectResponse(url="/demo-site/", status_code=307)


@app.get("/demo-site/", include_in_schema=False)
def demo_site_home():
    return HTMLResponse(_DEMO_SITE["/"])


@app.get("/demo-site/{path:path}", include_in_schema=False)
def demo_site_page(path: str):
    key = "/" + path.strip("/")
    if key in _DEMO_SITE:
        return HTMLResponse(_DEMO_SITE[key])
    if key.startswith("/assets/"):
        name = key.rsplit("/", 1)[-1]
        if name.endswith(".js"):
            # harmless stubs so the demo site's analytics <script> tags resolve
            return Response(content="/* Web Intelligence demo stub */\n", media_type="application/javascript")
        label = _DEMO_IMAGES.get(name, name.replace(".svg", "").title())
        return Response(content=_brand_svg(label), media_type="image/svg+xml")
    return HTMLResponse(
        "<!doctype html><html><body style='font-family:sans-serif;padding:48px'>"
        "<h1>404 — page not found on the demo site</h1>"
        "<p><a href='/demo-site/'>Back to Nexora Technologies home</a></p></body></html>",
        status_code=404,
    )


# ==========================================================================
# Job machinery
# ==========================================================================
JOBS: Dict[str, dict] = {}
BULK_GROUPS: Dict[str, dict] = {}

STEPS = [
    ("Resolve & validate website", "URL safety check"),
    ("Crawl public pages", "Discovering the most relevant pages"),
    ("Extract entities", "Emails, phones, socials, addresses, tech"),
    ("Identify decision makers", "Founders, executives and leadership"),
    ("Map relationships", "Partner & client references with evidence"),
    ("Score & build report", "Lead score, report and exports"),
]


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _new_job(url: str, is_demo: bool) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "url": url,
        "is_demo": is_demo,
        "status": "queued",
        "pct": 0,
        "steps": [{"label": label, "status": "pending", "detail": ""} for label, _hint in STEPS],
        "log": [],
        "company_id": None,
        "error": None,
        "created_at": _now_iso(),
    }


def _log(job: dict, kind: str, message: str) -> None:
    job["log"].append({"t": time.strftime("%H:%M:%S"), "k": kind, "m": message})
    if len(job["log"]) > 500:
        job["log"] = job["log"][-500:]


def _set_step(job: dict, index: int, status: str, detail: Optional[str] = None) -> None:
    steps = job.get("steps") or []
    if 0 <= index < len(steps):
        steps[index]["status"] = status
        if detail is not None:
            steps[index]["detail"] = detail


def _set_pct(job: dict, pct: int) -> None:
    job["pct"] = max(int(job.get("pct") or 0), int(pct))


def _fail(job: dict, step_index: int, message: str) -> None:
    job["status"] = "failed"
    job["error"] = message
    _set_step(job, step_index, "error", message)
    _log(job, "err", message)


def _opt(options: dict, key: str, default: bool = True) -> bool:
    if key not in options:
        return default
    value = options.get(key, default)
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "off", "")
    return bool(value)


def _blank_profile(site_domain: str) -> dict:
    base = (site_domain or "").split(".")[0].replace("-", " ").title()
    return {
        "name": base or "Unknown company",
        "name_confidence": 0.3, "name_source": "",
        "domain": site_domain, "description": "", "description_confidence": 0.0,
        "address": "", "addresses": [], "founded": "", "employees": "",
    }


# ==========================================================================
# The analysis pipeline
# ==========================================================================
def run_analysis(job_id: str, url: str, options: Optional[dict] = None, is_demo: bool = False) -> None:
    """Run the full pipeline for one website and update the job as it goes."""
    options = options or {}
    job = JOBS.get(job_id)
    if job is None:
        return
    started = time.time()
    job["status"] = "processing"

    # ---- Step 0 · resolve & validate -------------------------------------
    _set_step(job, 0, "active", "Checking URL & safety rules")
    try:
        if is_demo:
            url = DEMO_START_URL
            _log(job, "info", "Demo mode — using the bundled Nexora Technologies website")
        else:
            url = normalize_site_url(url)
            validate_url(url)
            _log(job, "info", f"URL accepted — {url}")
        _set_step(job, 0, "done", url)
        _set_pct(job, 8)
    except FetchError as err:
        _fail(job, 0, str(err))
        return

    # ---- Step 1 · crawl -----------------------------------------------------
    _set_step(job, 1, "active", "Fetching the homepage")
    try:
        max_pages = int(options.get("max_pages") or 12)
    except (TypeError, ValueError):
        max_pages = 12
    max_pages = max(1, min(max_pages, 30))

    try:
        if is_demo:
            pages = get_demo_pages(max_pages)
            links_discovered = len(pages)
            home_headers: dict = {}
            _log(job, "ok", f"Loaded {len(pages)} bundled demo pages ({DEMO_NAME})")
        else:
            def emit(kind: str, message: str) -> None:
                _log(job, kind, message)
                fetched = sum(1 for entry in job["log"] if entry["m"].startswith("Fetched "))
                if fetched:
                    _set_pct(job, min(55, 12 + int(43 * min(fetched, max_pages) / max_pages)))

            result = crawl_site(url, max_pages=max_pages, emit=emit)
            pages = result["pages"]
            links_discovered = result.get("links_discovered") or len(pages)
            home_headers = result.get("home_headers") or {}
        _set_step(job, 1, "done", f"{len(pages)} page(s) crawled · {links_discovered} links discovered")
        _set_pct(job, 55)
    except FetchError as err:
        _fail(job, 1, str(err))
        return
    except Exception as err:  # pragma: no cover - defensive
        _fail(job, 1, f"Could not crawl the website: {err}")
        return

    # ---- Step 2 · extract entities -------------------------------------------
    _set_step(job, 2, "active", "Parsing HTML & JSON-LD")
    try:
        if is_demo:
            site_domain = DEMO_DOMAIN
        else:
            site_domain = (urllib.parse.urlsplit(url).hostname or "").lower()
            if site_domain.startswith("www."):
                site_domain = site_domain[4:]

        if _opt(options, "company_profile"):
            profile = extract.extract_company(pages, site_domain)
        else:
            profile = _blank_profile(site_domain)
        company_name = profile.get("name") or site_domain

        if _opt(options, "contacts"):
            emails = extract.extract_emails(pages, site_domain)
            phones = extract.extract_phones(pages)
        else:
            emails, phones = [], []
        contacts = emails + phones

        socials = extract.extract_socials(pages) if _opt(options, "social_links") else []
        services = extract.extract_services(pages, company_name) if _opt(options, "services") else []
        tech = extract.extract_tech(pages, home_headers)
        addresses = profile.get("addresses") or []

        _log(job, "ok", f"{len(emails)} email(s), {len(phones)} phone(s), {len(socials)} social profile(s) found")
        if services:
            _log(job, "info", "Services: " + ", ".join(s["name"] for s in services[:5]))
        _set_step(job, 2, "done", f"{len(contacts)} contact record(s) · {len(services)} service(s)")
        _set_pct(job, 68)
    except Exception as err:  # pragma: no cover - defensive
        _fail(job, 2, f"Entity extraction failed: {err}")
        return

    # ---- Step 3 · decision makers ----------------------------------------------
    _set_step(job, 3, "active", "Scanning leadership signals")
    try:
        people = extract.extract_people(pages, company_name) if _opt(options, "leadership") else []
        if people:
            _log(job, "ok", f"{len(people)} decision maker(s) — " +
                 ", ".join(f"{p['name']} ({p.get('designation', '')})" for p in people[:3]))
        else:
            _log(job, "warn", "No named decision makers were found on the crawled pages")
        _set_step(job, 3, "done", f"{len(people)} decision maker(s)")
        _set_pct(job, 78)
    except Exception as err:  # pragma: no cover - defensive
        _fail(job, 3, f"Leadership extraction failed: {err}")
        return

    # ---- Step 4 · relationships --------------------------------------------------
    _set_step(job, 4, "active", "Looking for evidence-backed relationships")
    try:
        rel = extract.extract_relationships(pages, company_name,
                                            known_people=[p["name"] for p in people])
        partners = rel.get("partners") or [] if _opt(options, "partners") else []
        clients = rel.get("clients") or [] if _opt(options, "clients") else []
        _log(job, "ok", f"{len(partners)} partner reference(s), {len(clients)} client reference(s)")
        _set_step(job, 4, "done", f"{len(partners)} partner(s) · {len(clients)} client(s)")
        _set_pct(job, 88)
    except Exception as err:  # pragma: no cover - defensive
        _fail(job, 4, f"Relationship mapping failed: {err}")
        return

    # ---- Step 5 · score & finalise ------------------------------------------------
    _set_step(job, 5, "active", "Scoring the lead and building the report")
    try:
        if _opt(options, "company_profile"):
            industry, industry_confidence = classify_industry(profile, services, pages)
        else:
            industry, industry_confidence = "Unclassified", 0.0
        icp = str(options.get("icp") or "").strip()

        company_id = str(uuid.uuid4())
        created_at = _now_iso()
        company: Dict[str, Any] = {
            "id": company_id,
            "name": company_name,
            "domain": site_domain,
            "url": url,
            "is_demo": bool(is_demo),
            "industry": industry,
            "industry_confidence": round(float(industry_confidence), 2),
            "description": profile.get("description") or "",
            "address": profile.get("address") or "",
            "founded": profile.get("founded") or "",
            "employees": profile.get("employees") or "",
            "addresses": addresses,
            "contacts": contacts,
            "people": people,
            "partners": partners,
            "clients": clients,
            "services": services,
            "socials": socials,
            "tech": tech,
            "pages": [
                {"url": p.url, "page_type": p.page_type, "title": p.title,
                 "words": len(p.text.split())}
                for p in pages
            ],
            "icp": icp,
            "icp_match": icp_match(industry, icp) if icp else "",
            "stats": {
                "pages": len(pages),
                "contacts": len(contacts),
                "emails": len(emails),
                "phones": len(phones),
                "people": len(people),
                "partners": len(partners),
                "clients": len(clients),
                "services": len(services),
                "socials": len(socials),
                "links_discovered": int(links_discovered),
            },
            "meta": {
                "generated_at": created_at,
                "elapsed_ms": int((time.time() - started) * 1000),
                "options": {k: options.get(k) for k in
                            ("max_pages", "icp", "company_profile", "contacts", "leadership",
                             "partners", "clients", "services", "social_links")},
                "engine_version": VERSION,
            },
            "created_at": created_at,
        }
        company["score"] = score_lead(company, icp)
        save_company(company)

        _log(job, "ok", f"Lead score {company['score']['total']}/100 ({company['score']['grade_label']})")
        _log(job, "ok", "Report saved — Excel · CSV · JSON · Markdown exports available")
        _set_step(job, 5, "done", f"Lead score {company['score']['total']}/100")
        _set_pct(job, 100)
        job["status"] = "completed"
        job["company_id"] = company_id
    except Exception as err:  # pragma: no cover - defensive
        _fail(job, 5, f"Scoring failed: {err}")
        return


# ==========================================================================
# Request models + API routes
# ==========================================================================
class AnalyzeRequest(BaseModel):
    url: str = ""
    options: Dict[str, Any] = Field(default_factory=dict)


class DemoRequest(BaseModel):
    options: Dict[str, Any] = Field(default_factory=dict)


class BulkRequest(BaseModel):
    urls: List[str] = Field(default_factory=list)
    options: Dict[str, Any] = Field(default_factory=dict)


def _err(message: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status_code)


@app.get("/api/v1/health")
def api_health():
    st = store_stats()
    return {"status": "ok", "version": VERSION,
            "stats": {"companies": st["companies"], "contacts": st["contacts"]}}


@app.post("/api/v1/scrape")
def api_scrape(req: AnalyzeRequest, bg: BackgroundTasks):
    url = (req.url or "").strip()
    if not url:
        return _err("Enter a website URL first", 400)
    job = _new_job(url, is_demo=False)
    JOBS[job["id"]] = job
    bg.add_task(run_analysis, job["id"], url, req.options or {}, False)
    return {"job_id": job["id"], "status": "queued"}


@app.post("/api/v1/demo")
def api_demo(bg: BackgroundTasks, req: Optional[DemoRequest] = None):
    options = (req.options if req is not None else {}) or {}
    job = _new_job(DEMO_START_URL, is_demo=True)
    JOBS[job["id"]] = job
    bg.add_task(run_analysis, job["id"], DEMO_START_URL, options, True)
    return {"job_id": job["id"], "status": "queued"}


@app.get("/api/v1/jobs/{job_id}")
def api_job(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        return _err("Job not found", 404)
    return job


@app.get("/api/v1/companies/{company_id}")
def api_company(company_id: str):
    company = store_get_company(company_id)
    if company is None:
        return _err("Company not found", 404)
    return company


@app.delete("/api/v1/companies/{company_id}")
def api_delete_company(company_id: str):
    if not store_delete_company(company_id):
        return _err("Company not found", 404)
    return {"status": "deleted", "id": company_id}


@app.get("/api/v1/history")
def api_history():
    return {"companies": list_companies()}


@app.get("/api/v1/reports/{company_id}")
def api_report(company_id: str):
    company = store_get_company(company_id)
    if company is None:
        return _err("Company not found", 404)
    return {"markdown": build_report_md(company)}


# --------------------------------------------------------------------------
# Bulk mode
# --------------------------------------------------------------------------
def _run_bulk_group(group_id: str) -> None:
    group = BULK_GROUPS.get(group_id)
    if group is None:
        return
    for item in group["jobs"]:
        run_analysis(item["id"], item["url"], group.get("options") or {}, False)
    group["status"] = "completed"


@app.post("/api/v1/bulk")
def api_bulk(req: BulkRequest, bg: BackgroundTasks):
    urls = [str(u).strip() for u in (req.urls or []) if str(u or "").strip()][:8]
    if not urls:
        return _err("Provide at least one URL", 400)
    group_id = str(uuid.uuid4())
    items = []
    for raw in urls:
        job = _new_job(raw, is_demo=False)
        JOBS[job["id"]] = job
        items.append({"id": job["id"], "url": raw})
    BULK_GROUPS[group_id] = {
        "id": group_id, "status": "running", "jobs": items,
        "options": req.options or {}, "created_at": _now_iso(),
    }
    threading.Thread(target=_run_bulk_group, args=(group_id,), daemon=True).start()
    return {"group_id": group_id, "jobs": [{"job_id": it["id"], "url": it["url"]} for it in items]}


@app.get("/api/v1/bulk/{group_id}")
def api_bulk_status(group_id: str):
    group = BULK_GROUPS.get(group_id)
    if group is None:
        return _err("Bulk group not found", 404)
    jobs = []
    for item in group["jobs"]:
        job = JOBS.get(item["id"]) or {}
        jobs.append({
            "id": item["id"],
            "url": item["url"],
            "status": job.get("status", "queued"),
            "pct": job.get("pct", 0),
            "company_id": job.get("company_id"),
            "error": job.get("error"),
        })
    done = all(j["status"] in ("completed", "failed") for j in jobs)
    return {"id": group_id, "status": "completed" if done else "running", "jobs": jobs}


# --------------------------------------------------------------------------
# Exports: JSON · CSV · Markdown · Excel
# --------------------------------------------------------------------------
def _slug(company: dict) -> str:
    raw = (company.get("domain") or company.get("name") or "company").lower()
    return re.sub(r"[^a-z0-9]+", "-", raw).strip("-") or "company"


def _csv_text(company: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Company", "Domain", "Kind", "Contact", "Category", "Confidence",
                     "Status", "Source URL", "Evidence"])
    contacts = company.get("contacts") or []
    if contacts:
        for c in contacts:
            writer.writerow([
                company.get("name") or "", company.get("domain") or "",
                c.get("kind", ""), c.get("value", ""), c.get("label", ""),
                round(float(c.get("confidence") or 0), 2), c.get("status", ""),
                c.get("source_url", ""), c.get("evidence", ""),
            ])
    else:
        writer.writerow([company.get("name") or "", company.get("domain") or "",
                         "", "", "", "", "", "", ""])
    return buf.getvalue()


def _xlsx_bytes(company: dict) -> bytes:
    """Build a multi-sheet Excel workbook for a company report."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="0F1B2D")
    head_font = Font(bold=True, color="FFFFFF")
    title_font = Font(bold=True, size=14, color="0F1B2D")

    def sheet(title: str, headers: list[str], rows: list[list], first: bool = False, widths=None):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append(headers)
        for col in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col)
            cell.fill = head_fill
            cell.font = head_font
            cell.alignment = Alignment(vertical="center")
        for row in rows:
            ws.append(["" if v is None else v for v in row])
        ws.freeze_panes = "A2"
        for i, h in enumerate(headers, 1):
            width = (widths or {}).get(h) or max(14, min(52, len(str(h)) + 14))
            ws.column_dimensions[get_column_letter(i)].width = width
        return ws

    score = company.get("score") or {}
    stats = company.get("stats") or {}
    meta = company.get("meta") or {}

    # --- Overview ---------------------------------------------------------
    ws = wb.active
    ws.title = "Overview"
    ws["A1"] = f"{company.get('name') or 'Company'} — Web Intelligence Report"
    ws["A1"].font = title_font
    overview_rows = [
        ("Company", company.get("name")),
        ("Website", company.get("url")),
        ("Domain", company.get("domain")),
        ("Industry", company.get("industry")),
        ("Industry confidence", f"{round(float(company.get('industry_confidence') or 0) * 100)}%"),
        ("Founded", company.get("founded")),
        ("Team size", company.get("employees")),
        ("Headquarters", company.get("address")),
        ("Description", company.get("description")),
        ("Lead score", f"{score.get('total', 0)}/100"),
        ("Grade", score.get("grade_label")),
        ("Score formula", score.get("formula")),
        ("Target industry (ICP)", company.get("icp") or "—"),
        ("ICP match", company.get("icp_match") or "—"),
        ("Pages analysed", stats.get("pages", 0)),
        ("Contact records", stats.get("contacts", 0)),
        ("Emails", stats.get("emails", 0)),
        ("Phones", stats.get("phones", 0)),
        ("Decision makers", stats.get("people", 0)),
        ("Partners", stats.get("partners", 0)),
        ("Clients", stats.get("clients", 0)),
        ("Services", stats.get("services", 0)),
        ("Generated at", meta.get("generated_at") or company.get("created_at")),
        ("Generated by", f"Web Intelligence v{VERSION}"),
    ]
    r = 3
    ws.cell(row=r, column=1, value="Field").font = head_font
    ws.cell(row=r, column=1).fill = head_fill
    ws.cell(row=r, column=2, value="Value").font = head_font
    ws.cell(row=r, column=2).fill = head_fill
    for label, value in overview_rows:
        r += 1
        ws.cell(row=r, column=1, value=label).font = Font(bold=True)
        ws.cell(row=r, column=2, value=value if value not in (None, "") else "—")
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 90

    # --- Score ------------------------------------------------------------
    rows = []
    for d in score.get("dimensions") or []:
        for it in d.get("items") or []:
            rows.append([d.get("code"), d.get("name"), d.get("score"), d.get("max"),
                         f"{d.get('pct', 0)}%", it.get("label"), it.get("detail", ""),
                         "yes" if it.get("ok") else "no", it.get("earned", 0), it.get("max", 0)])
    sheet("Score", ["Code", "Dimension", "Score", "Max", "Coverage", "Criterion",
                    "Criterion detail", "Met", "Earned", "Max points"], rows)

    # --- Contacts -----------------------------------------------------------
    rows = [[c.get("kind", ""), c.get("value", ""), c.get("label", ""),
             round(float(c.get("confidence") or 0), 2), c.get("status", ""),
             c.get("source_url", ""), c.get("evidence", "")]
            for c in (company.get("contacts") or [])]
    sheet("Contacts", ["Kind", "Contact", "Category", "Confidence", "Status",
                       "Source URL", "Evidence"], rows)

    # --- Decision makers ------------------------------------------------------
    rows = [[p.get("name", ""), p.get("designation", ""),
             round(float(p.get("confidence") or 0), 2), p.get("status", ""),
             "yes" if p.get("is_clevel") else "no", p.get("source_url", ""), p.get("evidence", "")]
            for p in (company.get("people") or [])]
    sheet("Decision Makers", ["Name", "Designation", "Confidence", "Status",
                              "C-level", "Source URL", "Evidence"], rows)

    # --- Partners / Clients -----------------------------------------------------
    for name, key in (("Partners", "partners"), ("Clients", "clients")):
        rows = [[p.get("entity", ""), p.get("relationship_type", ""),
                 round(float(p.get("confidence") or 0), 2), p.get("status", ""),
                 p.get("source_url", ""), p.get("evidence", "")]
                for p in (company.get(key) or [])]
        sheet(name, ["Entity", "Relationship", "Confidence", "Status",
                     "Source URL", "Evidence"], rows)

    # --- Services -----------------------------------------------------------------
    rows = [[s.get("name", ""), round(float(s.get("confidence") or 0), 2),
             s.get("status", ""), s.get("evidence", ""), s.get("source_url", "")]
            for s in (company.get("services") or [])]
    sheet("Services", ["Service", "Confidence", "Status", "Evidence", "Source URL"], rows)

    # --- Pages ---------------------------------------------------------------------
    rows = [[i, p.get("page_type", ""), p.get("title", ""), p.get("words", 0), p.get("url", "")]
            for i, p in enumerate(company.get("pages") or [], 1)]
    sheet("Pages", ["#", "Type", "Title", "Words", "URL"], rows)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@app.get("/api/v1/export/{company_id}")
def api_export(company_id: str, format: str = "json"):  # noqa: A002 - public API name
    company = store_get_company(company_id)
    if company is None:
        return _err("Company not found", 404)
    fmt = (format or "json").strip().lower()
    slug = _slug(company)
    if fmt == "json":
        body = JSONResponse(content=company)
        body.headers["Content-Disposition"] = f'attachment; filename="web-intelligence-{slug}-report.json"'
        return body
    if fmt == "md":
        return Response(
            content=build_report_md(company), media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="web-intelligence-{slug}-report.md"'},
        )
    if fmt == "csv":
        return Response(
            content=_csv_text(company), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="web-intelligence-{slug}-contacts.csv"'},
        )
    if fmt in ("xlsx", "excel"):
        return Response(
            content=_xlsx_bytes(company),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="web-intelligence-{slug}-report.xlsx"'},
        )
    return _err("Unsupported export format — use json, csv, md or xlsx", 400)


# ==========================================================================
# Entrypoint
# ==========================================================================
if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    print(f"Web Intelligence — starting on http://0.0.0.0:{port}")
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)
