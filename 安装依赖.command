#!/bin/bash
# 双击：只安装 / 修复依赖，不启动界面
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"
if [ ! -x ".venv/bin/python" ]; then
  PY="$(command -v python3.13 || command -v python3.12 || command -v python3)"
  [ -z "$PY" ] && { echo "没找到 python3，请先安装 Python 3.10+"; read -r _; exit 1; }
  "$PY" -m venv .venv || exit 1
fi
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -r requirements.txt -r requirements-ui.txt || \
  .venv/bin/python -m pip install -r requirements.txt -r requirements-ui.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
echo
echo "依赖处理完成。按回车关闭窗口…"
read -r _
