"""
Web Intelligence — SQLite persistence for analysed companies.

The dashboard copy says it: "Every report is persisted locally in SQLite".
Companies are stored as JSON documents plus a few indexed summary columns
so the History view stays fast.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("WEBINTEL_DB") or os.path.join(BASE_DIR, "data", "web-intelligence.db")

_lock = threading.RLock()


def _connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS companies (
                    id          TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    domain      TEXT,
                    industry    TEXT,
                    score       INTEGER DEFAULT 0,
                    grade       TEXT,
                    is_demo     INTEGER DEFAULT 0,
                    created_at  TEXT,
                    summary     TEXT,
                    payload     TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_companies_created ON companies(created_at)")
            conn.commit()
        finally:
            conn.close()


def build_summary(company: dict) -> dict:
    """The compact shape shown in the History list."""
    stats = company.get("stats") or {}
    score = company.get("score") or {}
    return {
        "id": company.get("id"),
        "name": company.get("name"),
        "domain": company.get("domain"),
        "url": company.get("url"),
        "industry": company.get("industry"),
        "is_demo": bool(company.get("is_demo")),
        "created_at": company.get("created_at"),
        "score": score.get("total", 0),
        "grade": score.get("grade", "low"),
        "grade_label": score.get("grade_label", ""),
        "stats": {
            "pages": stats.get("pages", 0),
            "contacts": stats.get("contacts", 0),
            "emails": stats.get("emails", 0),
            "phones": stats.get("phones", 0),
            "people": stats.get("people", 0),
            "partners": stats.get("partners", 0),
            "clients": stats.get("clients", 0),
            "services": stats.get("services", 0),
        },
    }


def save_company(company: dict) -> None:
    summary = build_summary(company)
    score = company.get("score") or {}
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO companies (id, name, domain, industry, score, grade, is_demo, created_at, summary, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, domain=excluded.domain, industry=excluded.industry,
                    score=excluded.score, grade=excluded.grade, is_demo=excluded.is_demo,
                    created_at=excluded.created_at, summary=excluded.summary, payload=excluded.payload
                """,
                (
                    company.get("id"), company.get("name") or "Unknown company",
                    company.get("domain"), company.get("industry"),
                    int(score.get("total", 0) or 0), score.get("grade"),
                    1 if company.get("is_demo") else 0, company.get("created_at"),
                    json.dumps(summary), json.dumps(company),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def get_company(company_id: str) -> dict | None:
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT payload FROM companies WHERE id = ?", (str(company_id),)).fetchone()
        finally:
            conn.close()
    if not row:
        return None
    try:
        return json.loads(row["payload"])
    except (TypeError, ValueError):
        return None


def list_companies() -> list[dict]:
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT summary FROM companies ORDER BY created_at DESC, rowid DESC"
            ).fetchall()
        finally:
            conn.close()
    out = []
    for row in rows:
        try:
            out.append(json.loads(row["summary"]))
        except (TypeError, ValueError):
            continue
    return out


def delete_company(company_id: str) -> bool:
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM companies WHERE id = ?", (str(company_id),))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def stats() -> dict:
    """Lightweight global counters for the ``/health`` endpoint."""
    companies = list_companies()
    contacts = 0
    for item in companies:
        try:
            contacts += int((item.get("stats") or {}).get("contacts") or 0)
        except (TypeError, ValueError):
            continue
    return {"companies": len(companies), "contacts": contacts}
