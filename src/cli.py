"""Command line interface for key-person-lead-workflow."""
from __future__ import annotations

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import config, db, importer, matcher, parsers  # noqa: E402


def _fmt_stats(conn) -> str:
    st = db.stats(conn)
    lines = ["数据库统计："]
    lines.append(f"  公司总数: {st['totals']['companies']:,}   联系人数: {st['totals']['contacts']:,}   有电话: {st['totals']['with_phone']:,}")
    for src, s in st["sources"].items():
        lines.append(
            f"  [{src}] {s['label']}: 公司 {s['companies']:,} / 联系人 {s['contacts']:,} "
            f"更新 {s['imported_at'] or '尚未导入'}"
        )
        if s["path"]:
            lines.append(f"      源文件: {s['path']}")
    return "\n".join(lines)


def cmd_stats(args):
    conn = db.get_conn(args.db)
    db.init_db(conn)
    print(_fmt_stats(conn))
    conn.close()


def cmd_import(args):
    conn = db.get_conn(args.db)
    db.init_db(conn)
    progress_state = {"last": 0}

    def progress(rows, done, total):
        pct = int(done * 100 / total) if total else 0
        if pct >= progress_state["last"] + 5:
            progress_state["last"] = pct
            print(f"\r  导入中 {pct}% ({rows:,} 行)", end="", flush=True)

    res = importer.import_source(conn, args.source, args.path, progress) if args.source else importer.import_auto(conn, args.path, progress)
    print()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    conn.close()


def cmd_search(args):
    conn = db.get_conn(args.db)
    db.init_db(conn)
    if args.company:
        rows = db.search_companies(conn, args.query, limit=args.limit)
        print(f"公司匹配 {len(rows)} 条:")
        for r in rows:
            print(f"- {r['name']} | 法人: {r['legal_person']} | 电话: {r['phone'] or '-'} | {r['status']} | {r['source']}")
    else:
        rows = db.search_people(conn, args.query, limit=args.limit)
        print(f"关键人匹配 {len(rows)} 条:")
        for r in rows:
            extra = " | ".join(x for x in (r.get("wxid") or "", r.get("address") or "") if x)
            print(f"- {r['name']} | {r['phone'] or '(无电话)'} | {r['company'] or '-'} | {r['role']} "
                  f"| {extra + ' | ' if extra else ''}{r['source']}")
    conn.close()


def cmd_fill(args):
    conn = db.get_conn(args.db)
    db.init_db(conn)
    res = matcher.fill_workbook(conn, args.xlsx, args.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    conn.close()


def cmd_gui(args):
    from src import gui

    gui.main()


def build_parser():
    p = argparse.ArgumentParser(prog="kplw", description="关键人线索工作台")
    p.add_argument("--db", default=None, help="SQLite 数据库路径（默认 data/leads.db）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("stats", help="查看数据库统计")
    sp.set_defaults(func=cmd_stats)

    sp = sub.add_parser("import", help="导入/更新企业数据库")
    sp.add_argument("path")
    sp.add_argument("--source", choices=list(parsers.SOURCE_LABELS.keys()), default=None)
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser("search", help="按姓名或公司搜索")
    sp.add_argument("query")
    sp.add_argument("--company", action="store_true", help="按公司搜索")
    sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=cmd_search)

    sp = sub.add_parser("fill", help="回填下载目录里的企业表格")
    sp.add_argument("xlsx")
    sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_fill)

    sp = sub.add_parser("gui", help="打开桌面界面")
    sp.set_defaults(func=cmd_gui)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
