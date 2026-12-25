#!/bin/bash
# Qingyao（青瑶）macOS 启动脚本 —— 等价于 Windows 的 run.bat
# 做的事：找 Python 3.10+ → 建 .venv → 装依赖（含 PySide6）→ 起 Qt 界面
set -u
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"
mkdir -p logs

echo "============================================================"
echo "  Qingyao · macOS 启动（首次会自动建虚拟环境并装依赖）"
echo "  程序目录：$ROOT"
echo "============================================================"

# ---------- 1. 找 Python（3.10+） ----------
PY=""
for cand in "$ROOT/.venv/bin/python" "$(command -v python3.13)" "$(command -v python3.12)" "$(command -v python3)"; do
    [ -n "$cand" ] && [ -x "$cand" ] || continue
    if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        PY="$cand"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "[错误] 没找到 Python 3.10 或更高版本。"
    echo "       请先装 Python：https://www.python.org/downloads/macos/"
    echo "       或用 Homebrew：brew install python@3.13"
    exit 1
fi

# ---------- 2. 虚拟环境 ----------
if [ ! -x "$ROOT/.venv/bin/python" ]; then
    echo "[信息] 正在创建虚拟环境 .venv …"
    "$PY" -m venv "$ROOT/.venv" || { echo "[错误] 创建 .venv 失败"; exit 1; }
fi
VPY="$ROOT/.venv/bin/python"

# ---------- 3. 自检模式：./run.sh --check ----------
if [ "${1:-}" = "--check" ]; then
    echo "[信息] 运行环境自检（不装任何东西，缺什么写进日志）…"
    "$VPY" main.py --check
    echo
    echo "报告：$ROOT/logs/自检报告.txt"
    exit 0
fi

# ---------- 4. 装核心依赖（失败自动换国内镜像） ----------
echo "[信息] 检查并安装核心依赖…"
"$VPY" -m pip install -q --upgrade pip >/dev/null 2>&1
if ! "$VPY" -m pip install -q -r requirements.txt; then
    echo "[信息] 默认源安装失败，改用清华镜像重试…"
    "$VPY" -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple || {
        echo "[错误] 核心依赖安装失败，请手动执行："
        echo "       \"$VPY\" -m pip install -r requirements.txt"
        exit 1
    }
fi

# ---------- 5. Qt 界面依赖（macOS 上只有 Qt 界面） ----------
if ! "$VPY" -c 'import PySide6' >/dev/null 2>&1; then
    echo "[信息] 正在安装 Qt 界面依赖 PySide6（首次约 260MB，耐心等）…"
    if ! "$VPY" -m pip install -r requirements-ui.txt --log "$ROOT/logs/qt-install.log"; then
        echo "[信息] 默认源失败，改用清华镜像重试…"
        "$VPY" -m pip install -r requirements-ui.txt -i https://pypi.tuna.tsinghua.edu.cn/simple \
            --log "$ROOT/logs/qt-install.log" || {
            echo "[错误] PySide6 安装失败，界面起不来。日志：$ROOT/logs/qt-install.log"
            exit 1
        }
    fi
fi

# ---------- 6. 起界面 ----------
echo "[信息] 启动图形界面（Qt）…"
exec "$VPY" main.py "$@"
