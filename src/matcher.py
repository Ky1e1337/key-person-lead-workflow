"""Match companies in the downloaded workbook against the local database and
fill in key-person name / phone / position columns."""
from __future__ import annotations

import os
import time
from typing import Callable, Dict, Optional

from . import config, db


class WorkbookError(RuntimeError):
    pass


def fill_workbook(
    conn,
    xlsx_path: str,
    out_path: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Dict:
    """Backfill 姓名/电话/职位 for each company in the workbook.

    Keeps the original six columns and all other cells untouched; writes a
    new xlsx file (never modifies the source file in place).
    """
    import openpyxl

    xlsx_path = os.path.abspath(os.path.expanduser(xlsx_path))
    if not os.path.isfile(xlsx_path):
        raise FileNotFoundError(xlsx_path)
    out_path = out_path or config.default_output_path(xlsx_path)

    wb = openpyxl.load_workbook(xlsx_path)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise WorkbookError("表格为空")
    header = list(rows[0][:6])
    if [str(h).strip() if h is not None else "" for h in header][:4] != ["公司名称", "姓名", "电话", "职位"]:
        # tolerate extra columns / minor differences as long as first col is 公司名称
        if str(header[0]).strip() != "公司名称":
            raise WorkbookError(f"无法识别表头: {header}")

    import time as _time

    started = _time.time()
    total = len(rows) - 1
    matched = 0
    filled_name = 0
    filled_phone = 0
    unmatched_rows = []

    # map company name -> key person
    cache: Dict[str, Optional[Dict]] = {}

    for idx, row in enumerate(rows[1:], start=2):
        company = row[0]
        if company is None or str(company).strip() == "":
            continue
        company = str(company).strip()
        if company not in cache:
            norm = _resolve_company(conn, company)
            cache[company] = db.company_key_person(conn, norm) if norm else None
        person = cache[company]
        if not person:
            unmatched_rows.append(company)
            continue

        matched += 1
        name = (person.get("name") or "").strip()
        phone = db.primary_phone(person.get("phone") or "")
        role = (person.get("role") or "").strip()
        if name:
            ws.cell(row=idx, column=2).value = name
            filled_name += 1
        if phone:
            ws.cell(row=idx, column=3).value = phone
            filled_phone += 1
        if role:
            ws.cell(row=idx, column=4).value = role
        if progress_cb and idx % 50 == 0:
            progress_cb(idx - 1, total)

    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    wb.save(out_path)
    if progress_cb:
        progress_cb(total, total)

    return {
        "input": xlsx_path,
        "output": out_path,
        "total": total,
        "matched": matched,
        "unmatched": len(unmatched_rows),
        "filled_name": filled_name,
        "filled_phone": filled_phone,
        "unmatched_samples": unmatched_rows[:20],
        "elapsed": round(_time.time() - started, 1),
    }


def _variants(name_norm: str) -> list:
    """Name variants to try for exact lookups (brackets stripped etc.)."""
    import re

    out = [name_norm]
    stripped = re.sub(r"[\(\[\{【（].*?[\)\]\}】）]", "", name_norm)
    if stripped and stripped not in out:
        out.append(stripped)
    return out


def _resolve_company(conn, company: str) -> Optional[str]:
    """Resolve a workbook company name to a company_norm stored in the DB.

    Exact match first (indexed); then bracket-stripped variants; then an
    indexed prefix lookup restricted to 50 candidates and verified in Python
    (never a full-table LIKE scan).
    """
    norm = db.normalize_name(company)
    for variant in _variants(norm):
        if not variant:
            continue
        hit = conn.execute(
            "SELECT name_norm FROM companies WHERE name_norm = ? LIMIT 1", (variant,)
        ).fetchone()
        if hit:
            return hit["name_norm"]
        # contacts may exist even when companies row is absent
        hit = conn.execute(
            "SELECT company_norm FROM contacts WHERE company_norm = ? LIMIT 1", (variant,)
        ).fetchone()
        if hit:
            return hit["company_norm"]

    # indexed range lookup over name_norm (binary range scan, no LIKE scan)
    prefix = norm[:4]
    if len(prefix) >= 4:
        upper = prefix + "\uffff"
        cands = conn.execute(
            "SELECT name_norm FROM companies WHERE name_norm >= ? AND name_norm < ? LIMIT 200",
            (prefix, upper),
        ).fetchall()
        best = None
        best_score = 0.0
        for c in cands:
            cand = c["name_norm"]
            if norm in cand or cand in norm:
                score = min(len(norm), len(cand)) / max(len(norm), len(cand))
                if score > best_score:
                    best_score = score
                    best = cand
        if best and best_score >= 0.85:
            return best
    return None
