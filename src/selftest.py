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
    conn.execute(
        "INSERT INTO contacts(name, phone, email, role, company_name, company_norm, wxid, address, source, imported_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        ("李四", "13900139000", "", "顺丰收件人", "", "", "", "测试地址", "sf", "2026-01-01"),
    )
    conn.execute(
        "INSERT INTO contacts(name, phone, email, role, company_name, company_norm, wxid, address, source, imported_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        ("王五", "", "", "微信", "", "", "wxid_test", "", "wx", "2026-01-01"),
    )
    conn.commit()

    sf_people = db.search_people(conn, "李四")
    assert sf_people and sf_people[0]["address"] == "测试地址", sf_people
    wx_people = db.search_people(conn, "王五")
    assert wx_people and wx_people[0]["wxid"] == "wxid_test", wx_people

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

        def walk(w):
            yield w
            for child in w.winfo_children():
                yield from walk(child)

        def texts(root):
            found = []
            for w in walk(root):
                try:
                    t = w.cget("text")
                except Exception:
                    continue
                if t:
                    found.append((str(t), w))
            return found

        # 关键控件必须真实可见（曾经 _card 未 pack 导致卡片全部不可见）
        assert app.search_entry.winfo_ismapped(), "搜索输入框未显示"
        mapped_texts = [t for t, w in texts(app.tab_search) if w.winfo_ismapped()]
        assert any("搜索" in t for t in mapped_texts), f"搜索按钮未显示: {mapped_texts}"

        app.notebook.select(app.tab_db)
        app.update()
        db_texts = [t for t, w in texts(app.tab_db) if w.winfo_ismapped()]
        assert any("导入天眼查数据" in t for t in db_texts), f"导入按钮未显示: {db_texts}"
        assert any("导入 148万中国企业" in t for t in db_texts), "148万导入按钮未显示"

        app.notebook.select(app.tab_fill)
        app.update()
        fill_texts = [t for t, w in texts(app.tab_fill) if w.winfo_ismapped()]
        assert any("开始回填并导出" in t for t in fill_texts), f"回填按钮未显示: {fill_texts}"

        app.notebook.select(app.tab_search)
        app.update()
        app.search_var.set("张三")
        import time as _time

        t0 = _time.time()
        app.do_search()
        dispatch = _time.time() - t0
        assert dispatch < 1.0, f"do_search blocked the UI thread for {dispatch:.2f}s"
        deadline = _time.time() + 5
        rows = 0
        while _time.time() < deadline:
            app.update()
            rows = len(app.tree.get_children())
            if rows:
                break
            _time.sleep(0.02)
        assert rows >= 1, "GUI search returned no rows"
        app.destroy()
        result["gui_rows"] = rows
        result["gui_controls_visible"] = True
        result["gui_search_dispatch_seconds"] = round(dispatch, 4)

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
