#!/bin/bash
set -e
cd "$(dirname "$0")/.."
if [ -x ".venv/bin/python" ]; then
  exec ".venv/bin/python" scripts/local_dongchedi_login.py "$@"
fi
echo "缺少本地 Python 环境 .venv，请先在项目目录执行："
echo "  uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python playwright==1.66.0 requests"
read -n 1 -s -r -p "按任意键关闭..."
exit 1
