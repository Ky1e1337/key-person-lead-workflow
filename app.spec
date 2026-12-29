#!/usr/bin/env python3
"""PyInstaller spec for 关键人线索工作台 (KeyPersonLeadWorkflow)."""
import os
import sys

block_cipher = None
ROOT = os.path.abspath(".")

if sys.platform == "win32":
    APP_NAME = "KeyPersonLeadWorkflow"
else:
    APP_NAME = "KeyPersonLeadWorkflow"

a = Analysis(
    [os.path.join(ROOT, "run_gui.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=[
        "src", "src.gui", "src.db", "src.importer", "src.matcher",
        "src.parsers", "src.config", "src.cli", "src.selftest",
        "openpyxl",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "numpy", "pandas", "scipy", "matplotlib", "IPython", "jupyter",
        "notebook", "sqlalchemy", "PIL", "PyQt5", "PyQt6", "PySide2",
        "PySide6", "tkinter.test", "lxml",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if sys.platform == "win32":
    # Windows：单文件 exe（用户直接双击，不需要带 _internal 目录）
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )

    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=APP_NAME,
    )

    app = BUNDLE(
        coll,
        name="关键人线索工作台.app",
        icon=None,
        bundle_identifier="com.keypersonleadworkflow.app",
        info_plist={
            "CFBundleName": "关键人线索工作台",
            "CFBundleDisplayName": "关键人线索工作台",
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSPrincipalClass": "NSApplication",
        },
    )
