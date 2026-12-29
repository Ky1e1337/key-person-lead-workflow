#!/bin/bash
# 打包 macOS .app（PyInstaller + app.spec）
#   ./build_app.sh
# 产物：dist/关键人线索工作台.app
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"

echo "==> PyInstaller 打包"
"$PY" -m PyInstaller app.spec --noconfirm --clean

if [ -d "dist/关键人线索工作台.app" ]; then
  xattr -cr "dist/关键人线索工作台.app" 2>/dev/null || true
  echo "完成：dist/关键人线索工作台.app"
else
  echo "完成：dist/KeyPersonLeadWorkflow/"
fi
ls -la dist/ | head
