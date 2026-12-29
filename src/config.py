"""Paths and defaults used across CLI, GUI and tests."""
from __future__ import annotations

import os
import sys

APP_NAME = "KeyPersonLeadWorkflow"


def _project_root() -> str:
    # src/config.py -> project root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _writable_data_dir() -> str:
    env = os.environ.get("KPLW_DATA_DIR")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            root = os.environ.get("APPDATA") or os.path.expanduser("~")
            base = os.path.join(root, APP_NAME)
        else:
            base = os.path.join(os.path.expanduser("~/Library/Application Support"), APP_NAME)
        os.makedirs(base, exist_ok=True)
        return base
    base = os.path.join(_project_root(), "data")
    os.makedirs(base, exist_ok=True)
    return base


def db_path() -> str:
    env = os.environ.get("KPLW_DB")
    if env:
        os.makedirs(os.path.dirname(os.path.abspath(env)), exist_ok=True)
        return env
    return os.path.join(_writable_data_dir(), "leads.db")


DEFAULT_XLSX = os.path.expanduser(
    "~/Downloads/0-20人社保且实缴1000至3000万（已整理完成）.xlsx"
)

HEADERS = ["公司名称", "姓名", "电话", "职位", "是否使用企业微信", "重要级"]


def default_output_path(src_path: str) -> str:
    base, ext = os.path.splitext(src_path)
    return base + "_已回填" + (ext or ".xlsx")
