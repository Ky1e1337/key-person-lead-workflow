#!/usr/bin/env python3
"""GUI entry point (used by PyInstaller and `python3 run_gui.py`)."""
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _log_path() -> str:
    try:
        from src import config

        return os.path.join(config._writable_data_dir(), "app.log")
    except Exception:
        return os.path.join(os.path.expanduser("~"), "kplw_app.log")


def _log(message: str) -> None:
    try:
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(message.rstrip() + "\n")
    except OSError:
        pass


def _show_fatal(message: str) -> None:
    """Show a fatal error even in a windowed (no console) build."""
    _log(message)
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(0, message[:2000], "关键人线索工作台", 0x10)
            return
        except Exception:
            pass
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("关键人线索工作台", message[:2000])
        root.destroy()
    except Exception:
        pass


def _run_selftest(args) -> int:
    out_path = None
    include_gui = "--selftest-core" not in args
    if "--selftest-out" in args:
        try:
            out_path = args[args.index("--selftest-out") + 1]
        except IndexError:
            out_path = None
    from src import selftest

    if out_path:
        code = selftest.selftest_to_file(out_path, include_gui=include_gui)
    else:
        try:
            res = selftest.run_selftest(include_gui=include_gui)
            print(json.dumps(res, ensure_ascii=False))
            code = 0
        except Exception:
            print(traceback.format_exc())
            code = 1
    return code


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args or "--selftest-core" in args:
        return _run_selftest(args)

    try:
        from src import gui

        app = gui.App()
        app.mainloop()
        return 0
    except Exception:
        detail = traceback.format_exc()
        _show_fatal(
            "启动失败，请把下面的日志发给开发者：\n\n"
            + detail[-1500:]
            + "\n\n日志文件：" + _log_path()
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
