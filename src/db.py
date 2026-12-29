"""SQLite storage for enterprises + key-person contacts."""
from __future__ import annotations

import os
import sqlite3
import time
from typing import Dict, List, Optional

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    name_norm TEXT NOT NULL DEFAULT '',
    legal_person TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    reg_no TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    reg_cap TEXT NOT NULL DEFAULT '',
    industry TEXT NOT NULL DEFAULT '',
    province TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    insured TEXT NOT NULL DEFAULT '',
    company_type TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    imported_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    company_name TEXT NOT NULL DEFAULT '',
    company_norm TEXT NOT NULL DEFAULT '',
    wxid TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    imported_at TEXT NOT NULL DEFAULT ''
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_companies_name ON companies(name);
CREATE INDEX IF NOT EXISTS idx_companies_name_norm ON companies(name_norm);
CREATE INDEX IF NOT EXISTS idx_companies_legal ON companies(legal_person);
CREATE INDEX IF NOT EXISTS idx_contacts_name ON contacts(name);
CREATE INDEX IF NOT EXISTS idx_contacts_company_norm ON contacts(company_norm);
CREATE INDEX IF NOT EXISTS idx_contacts_phone ON contacts(phone);
"""

DROP_INDEXES = """
DROP INDEX IF EXISTS idx_companies_name;
DROP INDEX IF EXISTS idx_companies_name_norm;
DROP INDEX IF EXISTS idx_companies_legal;
DROP INDEX IF EXISTS idx_contacts_name;
DROP INDEX IF EXISTS idx_contacts_company_norm;
DROP INDEX IF EXISTS idx_contacts_phone;
"""

STAGING_SCHEMA = """
CREATE TABLE stg_companies (
    name TEXT, name_norm TEXT, legal_person TEXT, phone TEXT, email TEXT,
    reg_no TEXT, status TEXT, reg_cap TEXT, industry TEXT, province TEXT,
    city TEXT, address TEXT, insured TEXT, company_type TEXT, scope TEXT
);
CREATE TABLE stg_contacts (
    name TEXT, phone TEXT, email TEXT, role TEXT, company_name TEXT, company_norm TEXT,
    wxid TEXT, address TEXT
);
"""


def normalize_name(name: str) -> str:
    """Normalize a company name for lookups (NFKC + strip whitespace)."""
    import unicodedata

    if not name:
        return ""
    s = unicodedata.normalize("NFKC", str(name))
    s = "".join(s.split())
    return s.lower()


def get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or config.db_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-200000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.executescript(INDEXES)
    conn.commit()


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced in later versions to existing databases."""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(contacts)")}
    for col in ("wxid", "address"):
        if col not in cols:
            conn.execute(f"ALTER TABLE contacts ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def _table_count(conn: sqlite3.Connection, table: str, source: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE source=?", (source,)).fetchone()
    return int(row["n"]) if row else 0


def stats(conn: sqlite3.Connection) -> Dict:
    """Database statistics.

    Uses counts recorded in meta (written at import time) instead of full
    table scans — with millions of rows a COUNT(*) takes seconds.
    """
    from .parsers import SOURCE_LABELS

    sources = {}
    total_companies = 0
    total_contacts = 0
    total_phone = 0
    for src, label in SOURCE_LABELS.items():
        companies = int(get_meta(conn, f"source:{src}:companies", "0") or 0)
        contacts = int(get_meta(conn, f"source:{src}:contacts", "0") or 0)
        with_phone = int(get_meta(conn, f"source:{src}:with_phone", "0") or 0)
        if companies == 0 and contacts == 0 and get_meta(conn, f"source:{src}:imported_at"):
            # meta missing (older db): fall back to a single COUNT on the source
            companies = _table_count(conn, "companies", src)
            contacts = _table_count(conn, "contacts", src)
        total_companies += companies
        total_contacts += contacts
        total_phone += with_phone
        sources[src] = {
            "label": label,
            "companies": companies,
            "contacts": contacts,
            "with_phone": with_phone,
            "path": get_meta(conn, f"source:{src}:path"),
            "imported_at": get_meta(conn, f"source:{src}:imported_at"),
            "mtime": get_meta(conn, f"source:{src}:mtime"),
        }
    totals = {
        "companies": total_companies,
        "contacts": total_contacts,
        "with_phone": total_phone,
    }
    return {"sources": sources, "totals": totals}


def search_people(conn: sqlite3.Connection, query: str, limit: int = 300) -> List[Dict]:
    """Search key persons by name: exact -> prefix (index range) -> bounded contains."""
    q = (query or "").strip()
    if not q:
        return []
    cols = (
        "name, phone, role, company_name AS company, source, email, wxid, address"
    )
    order = " ORDER BY (phone != '') DESC, source"
    # 1) exact match (uses idx_contacts_name)
    rows = conn.execute(
        f"SELECT {cols} FROM contacts WHERE name = ?{order} LIMIT ?", (q, limit)
    ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    # 2) prefix match via index range (LIKE 'q%' is case-insensitive and would NOT use the index)
    upper = q + "\uffff"
    rows = conn.execute(
        f"SELECT {cols} FROM contacts WHERE name >= ? AND name < ?{order} LIMIT ?",
        (q, upper, limit),
    ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    # 3) contains: scan bounded to at most N hits to avoid a full sort over huge match sets
    rows = conn.execute(
        f"SELECT * FROM (SELECT {cols} FROM contacts WHERE name LIKE ? LIMIT 2000)"
        f"{order} LIMIT ?",
        ("%" + q + "%", limit),
    ).fetchall()
    return [dict(r) for r in rows]


def search_companies(conn: sqlite3.Connection, query: str, limit: int = 100) -> List[Dict]:
    """Search companies by name: exact (name_norm) -> prefix range -> bounded contains."""
    q = (query or "").strip()
    if not q:
        return []
    nq = normalize_name(q)
    cols = (
        "name, legal_person, phone, email, reg_no, status, reg_cap, city, "
        "address, industry, company_type, source, name_norm"
    )
    order = " ORDER BY (phone != '') DESC, source"
    rows = conn.execute(
        f"SELECT {cols} FROM companies WHERE name_norm = ?{order} LIMIT ?", (nq, limit)
    ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    upper = nq + "\uffff"
    rows = conn.execute(
        f"SELECT {cols} FROM companies WHERE name_norm >= ? AND name_norm < ?{order} LIMIT ?",
        (nq, upper, limit),
    ).fetchall()
    if rows:
        return [dict(r) for r in rows]
    rows = conn.execute(
        f"SELECT * FROM (SELECT {cols} FROM companies WHERE name_norm LIKE ? LIMIT 500)"
        f"{order} LIMIT ?",
        ("%" + nq + "%", limit),
    ).fetchall()
    return [dict(r) for r in rows]


def company_key_person(conn: sqlite3.Connection, company_name: str) -> Optional[Dict]:
    """Return the best key-person contact for a company (phone preferred)."""
    if not company_name:
        return None
    norm = normalize_name(company_name)
    row = conn.execute(
        "SELECT name, phone, role, company_name AS company, source, email, wxid, address "
        "FROM contacts WHERE company_norm = ? AND name != '' "
        "ORDER BY (phone != '') DESC, (role = '法定代表人') DESC, source LIMIT 1",
        (norm,),
    ).fetchone()
    if row:
        return dict(row)
    # fall back to the company record itself (legal person) when contacts missing
    comp = conn.execute(
        "SELECT legal_person, phone, email, name, source FROM companies "
        "WHERE name_norm = ? AND legal_person != '' ORDER BY (phone != '') DESC LIMIT 1",
        (norm,),
    ).fetchone()
    if comp:
        return {
            "name": comp["legal_person"],
            "phone": comp["phone"],
            "role": "法定代表人",
            "company": comp["name"],
            "source": comp["source"],
            "email": comp["email"],
        }
    return None


def primary_phone(phone: str) -> str:
    """Pick the primary phone number from a multi-number string."""
    if not phone:
        return ""
    parts = [p.strip() for p in phone.replace(";", " ").split(" ") if p.strip()]
    if not parts:
        return phone.strip()
    # prefer 11-digit mobile numbers, otherwise the first one
    for p in parts:
        digits = "".join(ch for ch in p if ch.isdigit())
        if len(digits) == 11 and digits.startswith("1"):
            return p
    return parts[0]
