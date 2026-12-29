"""End-to-end self test used to verify a packaged build actually works.

Runs without user interaction: creates a temp SQLite DB, inserts sample
company/contact rows, searches by person name and company name, fills a
small workbook and finally creates the Tk app and performs a search.
"""
from __future__ import annotations

import json
import os
import tempfile
import traceback


def run_selftest(include_gui: bool = True) -> dict:
    from openpyxl import Workbook, load_workbook

    from . import config, db, matcher

    tmp = tempfile.mkdtemp(prefix="kplw_selftest_")
    db_path = os.path.join(tmp, "leads.db")
    conn = db.get_conn(db_path)
    db.init_db(conn)

    norm = db.normalize_name("测试科技有限公司")
    conn.execute(
        "INSERT INTO companies(name, name_norm, legal_person, phone, email, source, imported_at) "
        "VALUES(?,?,?,?,?,?,?)",
        ("测试科技有限公司", norm, "张三", "13800138000", "zs@example.com", "tyc", "2026-01-01"),
    )
    conn.execute(
        "INSERT INTO contacts(name, phone, email, role, company_name, company_norm, source, imported_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        ("张三", "13800138000", "zs@example.com", "法定代表人", "测试科技有限公司", norm, "tyc", "2026-01-01"),
    )
    conn.commit()

    people = db.search_people(conn, "张三")
    assert people and people[0]["phone"] == "13800138000", people
    comps = db.search_companies(conn, "测试科技")
    assert comps and comps[0]["legal_person"] == "张三", comps

    wb = Workbook()
    ws = wb.active
    ws.append(config.HEADERS)
    ws.append(["测试科技有限公司", None, None, None, None, "A"])
    src = os.path.join(tmp, "in.xlsx")
    out = os.path.join(tmp, "out.xlsx")
    wb.save(src)
    res = matcher.fill_workbook(conn, src, out)
    assert res["matched"] == 1, res
    wb2 = load_workbook(out)
    row = list(wb2.active.iter_rows(values_only=True))[1]
    assert row[1] == "张三" and str(row[2]) == "13800138000" and row[3] == "法定代表人", row

    result = {
        "ok": True,
        "matched": res["matched"],
        "filled_name": res["filled_name"],
        "filled_phone": res["filled_phone"],
        "db": db_path,
        "db_dir": config._writable_data_dir(),
    }

    if include_gui:
        from . import gui

        app = gui.App(db_path=db_path)
        app.update()
        app.search_var.set("张三")
        app.do_search()
        rows = len(app.tree.get_children())
        app.destroy()
        assert rows >= 1, "GUI search returned no rows"
        result["gui_rows"] = rows

    conn.close()
    return result


def selftest_to_file(out_path: str, include_gui: bool = True) -> int:
    try:
        res = run_selftest(include_gui=include_gui)
        text = json.dumps(res, ensure_ascii=False, indent=2)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        return 0
    except BaseException as exc:  # noqa: BLE001
        detail = traceback.format_exc()
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"ok": False, "error": str(exc), "trace": detail},
                                   ensure_ascii=False, indent=2))
        except OSError:
            pass
        return 1
