"""Streaming importers that load the two enterprise sources into SQLite.

Importing a source is atomic: rows are first written into staging tables and
then swapped into the main tables inside one transaction. Re-importing the
same source replaces that source's data (i.e. "导入/更新").
"""
from __future__ import annotations

import os
import time
from typing import Callable, Dict, Iterator, Optional

from . import db, parsers

BATCH_SIZE = 5000

ProgressCb = Optional[Callable[[int, int, int], None]]


def _iter_records(source: str, path: str, progress_cb: ProgressCb) -> Iterator[Dict[str, str]]:
    if source == parsers.SOURCE_TYC:
        yield from parsers.iter_tyc(path, progress_cb)
    elif source == parsers.SOURCE_CN148:
        yield from parsers.iter_cn148(path, progress_cb)
    elif source == parsers.SOURCE_SF:
        yield from parsers.iter_sf_sql(path, progress_cb)
    elif source == parsers.SOURCE_WX:
        yield from parsers.iter_wx_txt(path, progress_cb)
    else:
        raise ValueError(f"unknown source: {source}")


# sources that only contribute contact/person rows (no company table)
CONTACT_ONLY_SOURCES = {parsers.SOURCE_SF, parsers.SOURCE_WX}


def import_source(
    conn,
    source: str,
    path: str,
    progress_cb: ProgressCb = None,
    batch_size: int = BATCH_SIZE,
) -> Dict:
    """Import (or replace) one source into the database.

    Returns stats: source, path, companies, contacts, skipped, elapsed.
    """
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)

    started = time.time()
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS stg_companies")
    cur.execute("DROP TABLE IF EXISTS stg_contacts")
    cur.executescript(db.STAGING_SCHEMA)

    comp_rows = []
    contact_rows = []
    companies = contacts = skipped = 0

    def flush():
        nonlocal comp_rows, contact_rows
        if comp_rows:
            cur.executemany(
                "INSERT INTO stg_companies(name, name_norm, legal_person, phone, email, "
                "reg_no, status, reg_cap, industry, province, city, address, insured, "
                "company_type, scope) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                comp_rows,
            )
            comp_rows = []
        if contact_rows:
            cur.executemany(
                "INSERT INTO stg_contacts(name, phone, email, role, company_name, company_norm, "
                "wxid, address) VALUES(?,?,?,?,?,?,?,?)",
                contact_rows,
            )
            contact_rows = []
        conn.commit()

    contact_only = source in CONTACT_ONLY_SOURCES

    try:
        for rec in _iter_records(source, path, progress_cb):
            if contact_only:
                name = (rec.get("name") or "").strip()
                if not name and not (rec.get("phone") or "").strip():
                    skipped += 1
                    continue
                contact_rows.append((
                    name,
                    (rec.get("phone") or "").strip(),
                    (rec.get("email") or "").strip(),
                    (rec.get("role") or "").strip(),
                    (rec.get("company") or "").strip(),
                    db.normalize_name(rec.get("company") or ""),
                    (rec.get("wxid") or "").strip(),
                    (rec.get("address") or "").strip(),
                ))
                contacts += 1
                if len(contact_rows) >= batch_size:
                    flush()
                continue
            company = (rec.get("company") or "").strip()
            if not company:
                skipped += 1
                continue
            norm = db.normalize_name(company)
            legal = (rec.get("legal_person") or "").strip()
            phone = (rec.get("phone") or "").strip()
            email = (rec.get("email") or "").strip()
            comp_rows.append((
                company, norm, legal, phone, email,
                (rec.get("reg_no") or "").strip(),
                (rec.get("status") or "").strip(),
                (rec.get("reg_cap") or "").strip(),
                (rec.get("industry") or "").strip(),
                (rec.get("province") or "").strip(),
                (rec.get("city") or "").strip(),
                (rec.get("address") or "").strip(),
                (rec.get("insured") or "").strip(),
                (rec.get("company_type") or "").strip(),
                (rec.get("scope") or "").strip(),
            ))
            companies += 1
            if legal and legal not in ("-", "null"):
                contact_rows.append((
                    legal, phone, email, "法定代表人", company, norm, "", ""
                ))
                contacts += 1
            if len(comp_rows) >= batch_size:
                flush()
        flush()
    except Exception:
        conn.rollback()
        raise

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    src_stat = os.stat(path)
    try:
        with conn:
            conn.execute("DELETE FROM contacts WHERE source = ?", (source,))
            conn.execute("DELETE FROM companies WHERE source = ?", (source,))
            # bulk insert is much faster without index maintenance; rebuild after
            for stmt in db.DROP_INDEXES.strip().split(";"):
                stmt = stmt.strip()
                if stmt:
                    conn.execute(stmt)
            conn.execute(
                "INSERT INTO companies(name, name_norm, legal_person, phone, email, reg_no, "
                "status, reg_cap, industry, province, city, address, insured, company_type, "
                "scope, source, imported_at) "
                "SELECT name, name_norm, legal_person, phone, email, reg_no, status, reg_cap, "
                "industry, province, city, address, insured, company_type, scope, ?, ? "
                "FROM stg_companies",
                (source, now),
            )
            conn.execute(
                "INSERT INTO contacts(name, phone, email, role, company_name, company_norm, "
                "wxid, address, source, imported_at) "
                "SELECT name, phone, email, role, company_name, company_norm, wxid, address, ?, ? "
                "FROM stg_contacts",
                (source, now),
            )
            with_phone = int(
                conn.execute(
                    "SELECT COUNT(*) FROM stg_contacts WHERE phone != ''"
                ).fetchone()[0]
            )
            conn.execute("DROP TABLE IF EXISTS stg_companies")
            conn.execute("DROP TABLE IF EXISTS stg_contacts")
            db.set_meta(conn, f"source:{source}:path", path)
            db.set_meta(conn, f"source:{source}:mtime", str(int(src_stat.st_mtime)))
            db.set_meta(conn, f"source:{source}:size", str(src_stat.st_size))
            db.set_meta(conn, f"source:{source}:imported_at", now)
            db.set_meta(conn, f"source:{source}:companies", str(companies))
            db.set_meta(conn, f"source:{source}:contacts", str(contacts))
            db.set_meta(conn, f"source:{source}:with_phone", str(with_phone))
            _create_indexes(conn)
    except Exception:
        conn.rollback()
        try:
            _create_indexes(conn)
        except Exception:
            pass
        raise

    try:
        conn.execute("PRAGMA optimize")
    except Exception:
        pass

    return {
        "source": source,
        "path": path,
        "companies": companies,
        "contacts": contacts,
        "skipped": skipped,
        "elapsed": round(time.time() - started, 1),
    }


def _create_indexes(conn) -> None:
    """(Re)create all lookup indexes; DDL runs outside the python transaction."""
    for stmt in db.INDEXES.strip().split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(stmt)
    conn.commit()


def import_auto(conn, path: str, progress_cb: ProgressCb = None) -> Dict:
    source = parsers.detect_source(path)
    if not source:
        raise ValueError(f"无法识别数据源类型: {path}")
    return import_source(conn, source, path, progress_cb)
