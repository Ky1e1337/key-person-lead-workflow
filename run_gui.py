#!/usr/bin/env python3
"""GUI entry point (used by PyInstaller and `python3 run_gui.py`)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import gui  # noqa: E402

if __name__ == "__main__":
    gui.main()
