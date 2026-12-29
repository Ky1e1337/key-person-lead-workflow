"""Tkinter desktop GUI for key-person-lead-workflow (macOS friendly)."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

from . import config, db, importer, matcher, parsers

APP_TITLE = "关键人线索工作台"
UI_FONT = (
    "PingFang SC" if sys.platform == "darwin"
    else ("Microsoft YaHei UI" if sys.platform == "win32" else "Noto Sans CJK SC")
)
COLORS = {
    "bg": "#f5f6fa",
    "card": "#ffffff",
    "accent": "#2563eb",
    "accent_dark": "#1d4ed8",
    "text": "#111827",
    "muted": "#6b7280",
    "border": "#e5e7eb",
    "green": "#059669",
    "amber": "#d97706",
}


class App(tk.Tk):
    def __init__(self, db_path: str | None = None):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1080x760")
        self.minsize(960, 680)
        self.configure(bg=COLORS["bg"])
        self.db_path = db_path or config.db_path()
        self.conn = db.get_conn(self.db_path)
        db.init_db(self.conn)

        self.events: "queue.Queue[tuple]" = queue.Queue()
        self._build_style()
        self._build_ui()
        self.refresh_stats()
        self.after(100, self._poll_events)

    def report_callback_exception(self, exc, val, tb):  # noqa: N802 (Tk API name)
        """Log Tk callback errors and surface them instead of failing silently."""
        detail = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(self._log_path(), "a", encoding="utf-8") as f:
                f.write(detail + "\n")
        except OSError:
            pass
        try:
            messagebox.showerror(APP_TITLE, f"操作出错：{val}\n\n详细信息已写入：{self._log_path()}")
        except Exception:
            pass

    def _log_path(self) -> str:
        try:
            return os.path.join(os.path.dirname(os.path.abspath(self.db_path)), "app.log")
        except Exception:
            return "app.log"

    # ------------------------------------------------------------------ style
    def _build_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=COLORS["bg"])
        style.configure("Card.TFrame", background=COLORS["card"])
        style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=(UI_FONT, 12))
        style.configure("Title.TLabel", font=(UI_FONT, 18, "bold"), foreground=COLORS["text"])
        style.configure("Sub.TLabel", font=(UI_FONT, 11), foreground=COLORS["muted"])
        style.configure("CardTitle.TLabel", background=COLORS["card"], font=(UI_FONT, 13, "bold"))
        style.configure("CardBody.TLabel", background=COLORS["card"], font=(UI_FONT, 11), foreground=COLORS["muted"])
        style.configure("Accent.TButton", font=(UI_FONT, 12, "bold"), padding=(14, 8),
                        foreground="#ffffff", background=COLORS["accent"])
        style.map("Accent.TButton", background=[("active", COLORS["accent_dark"])])
        style.configure("TButton", font=(UI_FONT, 12), padding=(10, 6))
        style.configure("Treeview", font=(UI_FONT, 11), rowheight=28, background="#ffffff",
                        fieldbackground="#ffffff")
        style.configure("Treeview.Heading", font=(UI_FONT, 11, "bold"))
        style.configure("Horizontal.TProgressbar", troughcolor="#e5e7eb", background=COLORS["accent"])

    # --------------------------------------------------------------------- ui
    def _card(self, parent, title: str, body: str = "", **pack_kwargs) -> tk.Frame:
        outer = tk.Frame(parent, bg=COLORS["border"], bd=0, highlightthickness=0)
        outer.pack(**pack_kwargs)
        inner = tk.Frame(outer, bg=COLORS["card"], padx=18, pady=14)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(inner, text=title, bg=COLORS["card"], fg=COLORS["text"],
                 font=(UI_FONT, 13, "bold")).pack(anchor="w")
        if body:
            tk.Label(inner, text=body, bg=COLORS["card"], fg=COLORS["muted"],
                     font=(UI_FONT, 10), justify="left").pack(anchor="w", pady=(2, 6))
        return inner

    def _build_ui(self):
        header = tk.Frame(self, bg=COLORS["bg"])
        header.pack(fill="x", padx=24, pady=(18, 6))
        tk.Label(header, text=APP_TITLE, bg=COLORS["bg"], fg=COLORS["text"],
                 font=(UI_FONT, 20, "bold")).pack(side="left")
        tk.Label(header, text="导入企业库 · 姓名匹配电话与公司 · 表格回填导出", bg=COLORS["bg"],
                 fg=COLORS["muted"], font=(UI_FONT, 11)).pack(side="left", padx=(14, 0), pady=(6, 0))

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=20, pady=(6, 10))
        self.notebook = notebook
        self.tab_search = tk.Frame(notebook, bg=COLORS["bg"])
        self.tab_db = tk.Frame(notebook, bg=COLORS["bg"])
        self.tab_fill = tk.Frame(notebook, bg=COLORS["bg"])
        notebook.add(self.tab_search, text="  姓名匹配  ")
        notebook.add(self.tab_db, text="  数据库管理  ")
        notebook.add(self.tab_fill, text="  表格回填  ")

        self._build_search_tab()
        self._build_db_tab()
        self._build_fill_tab()

        self.status_var = tk.StringVar(value="就绪")
        status = tk.Label(self, textvariable=self.status_var, bg=COLORS["bg"], fg=COLORS["muted"],
                          font=(UI_FONT, 10), anchor="w")
        status.pack(fill="x", padx=24, pady=(0, 8))

    # ------------------------------------------------------------ search tab
    def _build_search_tab(self):
        card = self._card(self.tab_search, "按关键人姓名匹配",
                          "输入姓名（如：黄文喜），系统在天眼查 + 148万中国企业库中匹配电话号码、公司名称与职位。",
                          fill="x", padx=14, pady=12)

        row = tk.Frame(card, bg=COLORS["card"])
        row.pack(fill="x")
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(row, textvariable=self.search_var, font=(UI_FONT, 14),
                                     bd=1, relief="solid", highlightthickness=1,
                                     bg="#ffffff", fg=COLORS["text"], insertbackground=COLORS["text"],
                                     highlightbackground=COLORS["border"], highlightcolor=COLORS["accent"])
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.search_entry.bind("<Return>", lambda e: self.do_search())
        tk.Button(row, text="搜索", command=self.do_search, bg=COLORS["accent"], fg="#fff",
                  activebackground=COLORS["accent_dark"], activeforeground="#fff", relief="flat",
                  font=(UI_FONT, 13, "bold"), padx=22, pady=6, cursor="hand2").pack(side="left", padx=(10, 0))

        opt = tk.Frame(card, bg=COLORS["card"])
        opt.pack(fill="x", pady=(8, 0))
        self.mode_var = tk.StringVar(value="person")
        tk.Radiobutton(opt, text="按姓名（关键人/法人）", variable=self.mode_var, value="person",
                       bg=COLORS["card"], fg=COLORS["text"], selectcolor=COLORS["card"],
                       activebackground=COLORS["card"], activeforeground=COLORS["text"],
                       font=(UI_FONT, 11)).pack(side="left")
        tk.Radiobutton(opt, text="按公司名称", variable=self.mode_var, value="company",
                       bg=COLORS["card"], fg=COLORS["text"], selectcolor=COLORS["card"],
                       activebackground=COLORS["card"], activeforeground=COLORS["text"],
                       font=(UI_FONT, 11)).pack(side="left", padx=(14, 0))
        self.hint_var = tk.StringVar(value="")
        tk.Label(opt, textvariable=self.hint_var, bg=COLORS["card"], fg=COLORS["muted"],
                 font=(UI_FONT, 10)).pack(side="right")

        result_card = tk.Frame(self.tab_search, bg=COLORS["card"])
        result_card.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        cols = ("name", "phone", "company", "role", "extra", "source")
        self.tree = ttk.Treeview(result_card, columns=cols, show="headings", height=16)
        heads = {"name": ("姓名", 100), "phone": ("电话", 150), "company": ("公司名称", 270),
                 "role": ("职位/类型", 100), "extra": ("微信 / 地址", 230), "source": ("来源", 90)}
        for c, (label, width) in heads.items():
            self.tree.heading(c, text=label)
            self.tree.column(c, width=width, anchor="w")
        vsb = ttk.Scrollbar(result_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        vsb.pack(side="right", fill="y", pady=6)
        self.tree.bind("<Double-1>", self._copy_selected)
        tk.Label(self.tab_search, text="双击结果行可复制电话", bg=COLORS["bg"], fg=COLORS["muted"],
                 font=(UI_FONT, 10)).pack(anchor="w", padx=20, pady=(0, 6))

    def _copy_selected(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if vals and vals[1]:
            self.clipboard_clear()
            self.clipboard_append(vals[1])
            self.status_var.set(f"已复制电话: {vals[1]}")

    def do_search(self):
        """Run the search on a worker thread so the UI never freezes."""
        q = self.search_var.get().strip()
        if not q:
            return
        self._search_seq = getattr(self, "_search_seq", 0) + 1
        seq = self._search_seq
        mode = self.mode_var.get()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.hint_var.set("搜索中…")
        self.status_var.set(f"正在搜索 “{q}” …")
        db_path = self.db_path

        def worker():
            try:
                conn = db.get_conn(db_path)
                try:
                    if mode == "company":
                        rows = db.search_companies(conn, q, limit=100)
                    else:
                        rows = db.search_people(conn, q, limit=300)
                finally:
                    conn.close()
                self.events.put(("search_done", seq, q, mode, rows))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("search_error", seq, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _show_search_result(self, q, mode, rows):
        for item in self.tree.get_children():
            self.tree.delete(item)
        if mode == "company":
            self.hint_var.set(f"找到 {len(rows)} 家公司")
            for r in rows:
                self.tree.insert("", "end", values=(
                    r["legal_person"], r["phone"], r["name"],
                    "法定代表人" if r["legal_person"] else "", "", r["source"]))
        else:
            self.hint_var.set(f"找到 {len(rows)} 条匹配")
            for r in rows:
                extra = " / ".join(x for x in (r.get("wxid") or "", r.get("address") or "") if x)
                self.tree.insert("", "end", values=(
                    r["name"], r["phone"] or "（无电话）", r["company"], r["role"], extra,
                    parsers.SOURCE_LABELS.get(r["source"], r["source"])))
        self.status_var.set(f"搜索 “{q}” 完成，共 {len(rows)} 条")

    # ---------------------------------------------------------------- db tab
    def _build_db_tab(self):
        card = self._card(self.tab_db, "导入 / 更新企业数据库",
                          "支持：① 天眼查导出包（*.tar.gz，内含 Elasticsearch.txt）② 148万中国企业.csv（GBK）"
                          "③ 顺丰快递 SQL 脚本（*.sql，或 7z 压缩包 *.001）④ 微信开放社区数据（*.txt）。\n"
                          "重复导入同一数据源会自动替换旧数据（更新）。所有数据存放在本地 SQLite。",
                          fill="x", padx=14, pady=12)

        btn_row = tk.Frame(card, bg=COLORS["card"])
        btn_row.pack(fill="x")
        tk.Button(btn_row, text="导入天眼查数据 (.tar.gz)", command=lambda: self.pick_import(parsers.SOURCE_TYC),
                  bg=COLORS["accent"], fg="#fff", relief="flat", font=(UI_FONT, 12, "bold"),
                  padx=14, pady=6, cursor="hand2", activebackground=COLORS["accent_dark"]).pack(side="left")
        tk.Button(btn_row, text="导入 148万中国企业 (.csv)", command=lambda: self.pick_import(parsers.SOURCE_CN148),
                  bg=COLORS["accent"], fg="#fff", relief="flat", font=(UI_FONT, 12, "bold"),
                  padx=14, pady=6, cursor="hand2", activebackground=COLORS["accent_dark"]).pack(side="left", padx=(10, 0))
        tk.Button(btn_row, text="导入任意文件（自动识别）", command=lambda: self.pick_import(None),
                  relief="flat", font=(UI_FONT, 12), padx=14, pady=6, cursor="hand2",
                  bg="#e5e7eb", fg=COLORS["text"], activebackground="#d1d5db",
                  activeforeground=COLORS["text"]).pack(side="left", padx=(10, 0))

        self.progress = ttk.Progressbar(card, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(14, 4))
        self.progress_var = tk.StringVar(value="")
        tk.Label(card, textvariable=self.progress_var, bg=COLORS["card"], fg=COLORS["muted"],
                 font=(UI_FONT, 10), anchor="w").pack(fill="x")

        stats_card = self._card(self.tab_db, "数据库统计", fill="both", expand=True, padx=14, pady=(0, 12))
        self.stats_text = tk.Text(stats_card, height=14, font=(UI_FONT, 12), bd=0,
                                  bg=COLORS["card"], fg=COLORS["text"], highlightthickness=0)
        self.stats_text.pack(fill="both", expand=True, pady=(6, 0))
        tk.Button(stats_card, text="刷新统计", command=self.refresh_stats, relief="flat",
                  bg="#e5e7eb", fg=COLORS["text"], activebackground="#d1d5db",
                  activeforeground=COLORS["text"], font=(UI_FONT, 11), padx=12, pady=4,
                  cursor="hand2").pack(anchor="w", pady=(6, 0))

    def pick_import(self, source):
        if source == parsers.SOURCE_TYC:
            path = filedialog.askopenfilename(
                title="选择天眼查导出包", initialdir=os.path.expanduser("~/Downloads"),
                filetypes=[("天眼查导出包", "*.tar.gz *.tgz *.gz"), ("所有文件", "*.*")])
        elif source == parsers.SOURCE_SF:
            path = filedialog.askopenfilename(
                title="选择顺丰 SQL 数据", initialdir=os.path.expanduser("~/Downloads"),
                filetypes=[("顺丰 SQL / 压缩包", "*.sql *.001 *.7z"), ("所有文件", "*.*")])
        elif source == parsers.SOURCE_WX:
            path = filedialog.askopenfilename(
                title="选择微信数据文件", initialdir=os.path.expanduser("~/Downloads"),
                filetypes=[("文本文件", "*.txt *.csv"), ("所有文件", "*.*")])
        else:
            path = filedialog.askopenfilename(
                title="选择企业数据文件", initialdir=os.path.expanduser("~/Downloads"),
                filetypes=[("数据文件", "*.csv *.txt *.sql *.tar.gz *.001 *.7z"),
                           ("所有文件", "*.*")])
        if not path:
            return
        self.start_import(path, source)

    def start_import(self, path, source):
        self.progress["value"] = 0
        self.progress_var.set(f"准备导入: {os.path.basename(path)}")
        self.status_var.set("正在导入…")

        def worker():
            conn = db.get_conn(self.db_path)

            def progress(rows, done, total):
                pct = int(done * 100 / total) if total else 0
                self.events.put(("progress", pct, rows))

            try:
                db.init_db(conn)
                res = importer.import_source(conn, source, path, progress) if source else importer.import_auto(conn, path, progress)
                self.events.put(("done", res))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("error", str(exc)))
            finally:
                conn.close()

        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------- fill tab
    def _build_fill_tab(self):
        card = self._card(self.tab_fill, "回填线索表格",
                          "选择下载目录里的企业表格（列：公司名称 / 姓名 / 电话 / 职位 / 是否使用企业微信 / 重要级）。\n"
                          "系统按公司名称匹配本地库中的关键人，回填姓名、电话、职位，并另存为新文件，不改动原表。",
                          fill="x", padx=14, pady=12)

        row = tk.Frame(card, bg=COLORS["card"])
        row.pack(fill="x")
        self.xlsx_var = tk.StringVar(value=config.DEFAULT_XLSX if os.path.exists(config.DEFAULT_XLSX) else "")
        entry = tk.Entry(row, textvariable=self.xlsx_var, font=(UI_FONT, 11), bd=1, relief="solid",
                         bg="#ffffff", fg=COLORS["text"], insertbackground=COLORS["text"])
        entry.pack(side="left", fill="x", expand=True, ipady=6)
        tk.Button(row, text="选择表格…", command=self.pick_xlsx, relief="flat", bg="#e5e7eb",
                  fg=COLORS["text"], activebackground="#d1d5db", activeforeground=COLORS["text"],
                  font=(UI_FONT, 12), padx=12, pady=6, cursor="hand2").pack(side="left", padx=(10, 0))
        tk.Button(row, text="开始回填并导出", command=self.start_fill, bg=COLORS["green"], fg="#fff",
                  relief="flat", font=(UI_FONT, 12, "bold"), padx=16, pady=6, cursor="hand2").pack(side="left", padx=(10, 0))

        self.fill_progress = ttk.Progressbar(card, mode="determinate", maximum=100)
        self.fill_progress.pack(fill="x", pady=(14, 4))
        self.fill_var = tk.StringVar(value="")
        tk.Label(card, textvariable=self.fill_var, bg=COLORS["card"], fg=COLORS["muted"],
                 font=(UI_FONT, 10), anchor="w").pack(fill="x")

        log_card = self._card(self.tab_fill, "回填结果", fill="both", expand=True, padx=14, pady=(0, 12))
        self.fill_log = tk.Text(log_card, height=16, font=(UI_FONT, 12), bd=0,
                                bg=COLORS["card"], fg=COLORS["text"], highlightthickness=0)
        self.fill_log.pack(fill="both", expand=True, pady=(6, 0))

    def pick_xlsx(self):
        path = filedialog.askopenfilename(
            title="选择要回填的表格", initialdir=os.path.expanduser("~/Downloads"),
            filetypes=[("Excel 表格", "*.xlsx"), ("所有文件", "*.*")])
        if path:
            self.xlsx_var.set(path)

    def start_fill(self):
        path = self.xlsx_var.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showwarning(APP_TITLE, "请先选择有效的 Excel 表格")
            return
        self.fill_progress["value"] = 0
        self.fill_var.set("回填中…")
        self.fill_log.delete("1.0", "end")

        def worker():
            conn = db.get_conn(self.db_path)
            try:
                db.init_db(conn)

                def progress(done, total):
                    pct = int(done * 100 / total) if total else 0
                    self.events.put(("fill_progress", pct, done, total))

                res = matcher.fill_workbook(conn, path, progress_cb=progress)
                self.events.put(("fill_done", res))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("fill_error", str(exc)))
            finally:
                conn.close()

        threading.Thread(target=worker, daemon=True).start()

    # ---------------------------------------------------------------- events
    def _poll_events(self):
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "progress":
                    self.progress["value"] = ev[1]
                    self.progress_var.set(f"导入中 {ev[1]}%（已读取 {ev[2]:,} 行）")
                elif kind == "done":
                    res = ev[1]
                    self.progress["value"] = 100
                    self.progress_var.set(
                        f"导入完成：{res['source']} 公司 {res['companies']:,} / 联系人 {res['contacts']:,}（{res['elapsed']}s）")
                    self.status_var.set("导入完成")
                    self.refresh_stats()
                    messagebox.showinfo(APP_TITLE,
                                        f"导入完成\n\n数据源: {res['source']}\n公司: {res['companies']:,}\n"
                                        f"联系人: {res['contacts']:,}\n耗时: {res['elapsed']}s")
                elif kind == "error":
                    self.status_var.set("导入失败")
                    messagebox.showerror(APP_TITLE, f"导入失败：{ev[1]}")
                elif kind == "fill_progress":
                    self.fill_progress["value"] = ev[1]
                    self.fill_var.set(f"回填中 {ev[1]}%（{ev[2]}/{ev[3]}）")
                elif kind == "fill_done":
                    res = ev[1]
                    self.fill_progress["value"] = 100
                    self.fill_var.set(f"完成：匹配 {res['matched']}/{res['total']} 家，已保存 → {res['output']}")
                    self.fill_log.insert("end",
                                         f"输入: {res['input']}\n输出: {res['output']}\n"
                                         f"总数: {res['total']}\n匹配成功: {res['matched']}\n"
                                         f"未匹配: {res['unmatched']}\n"
                                         f"回填姓名: {res['filled_name']}，回填电话: {res['filled_phone']}\n")
                    if res["unmatched_samples"]:
                        self.fill_log.insert("end", "\n未匹配示例:\n" + "\n".join(res["unmatched_samples"]))
                    self.status_var.set("回填完成")
                    reveal = "在 Finder 中显示" if sys.platform == "darwin" else "打开所在文件夹"
                    if messagebox.askyesno(APP_TITLE,
                                           f"回填完成：匹配 {res['matched']}/{res['total']} 家\n\n"
                                           f"文件已保存到：\n{res['output']}\n\n是否{reveal}？"):
                        _reveal_in_file_manager(res["output"])
                elif kind == "fill_error":
                    self.status_var.set("回填失败")
                    messagebox.showerror(APP_TITLE, f"回填失败：{ev[1]}")
                elif kind == "search_done":
                    seq = ev[1]
                    if seq == getattr(self, "_search_seq", 0):
                        self._show_search_result(ev[2], ev[3], ev[4])
                elif kind == "search_error":
                    seq = ev[1]
                    if seq == getattr(self, "_search_seq", 0):
                        self.status_var.set("搜索失败")
                        messagebox.showerror(APP_TITLE, f"搜索失败：{ev[2]}")
        except queue.Empty:
            pass
        self.after(120, self._poll_events)

    def refresh_stats(self):
        st = db.stats(self.conn)
        self.stats_text.delete("1.0", "end")
        self.stats_text.insert("end", "数据总览\n")
        self.stats_text.insert("end", f"  公司总数：{st['totals']['companies']:,}\n")
        self.stats_text.insert("end", f"  联系人总数：{st['totals']['contacts']:,}\n")
        self.stats_text.insert("end", f"  其中带电话：{st['totals']['with_phone']:,}\n\n")
        for src, s in st["sources"].items():
            self.stats_text.insert("end", f"【{s['label']}】\n")
            self.stats_text.insert("end", f"  公司：{s['companies']:,}    联系人：{s['contacts']:,}\n")
            self.stats_text.insert("end", f"  最近更新：{s['imported_at'] or '尚未导入'}\n")
            if s["path"]:
                self.stats_text.insert("end", f"  源文件：{s['path']}\n")
            self.stats_text.insert("end", "\n")
        self.stats_text.insert("end", f"数据库文件：{self.db_path}\n")


def _reveal_in_file_manager(path: str) -> None:
    """Reveal a file in Finder / Explorer / file manager."""
    if sys.platform == "darwin":
        os.system(f"open -R '{path}'")
    elif sys.platform == "win32":
        os.system(f'explorer /select,"{os.path.normpath(path)}"')
    else:
        os.system(f"xdg-open '{os.path.dirname(os.path.abspath(path))}'")


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
