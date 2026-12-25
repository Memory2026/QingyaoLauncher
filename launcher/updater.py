"""r8.7：启动器自更新。

做法（不依赖任何第三方服务）：

1. 在配置里填一个 **更新清单 URL**（自己的 GitHub Release / 网盘直链都行），清单是 JSON：
   ``{"version": "r8.8", "url": "https://.../qingyao-pc-qt-r8.8.zip", "sha256": "...", "notes": "..."}``
2. 「检查更新」拉清单，跟当前 ``branding.APP_RELEASE`` 比版本号；
3. 「下载并更新」把 zip 下到临时目录，校验 sha256，再写一个 ``update.bat``：
   等主程序退出 → 解压覆盖 → 重新启动 → 删自己；然后程序自己退出。

没配清单时只提示「未配置更新源」，不会假装检查过。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

import requests

from . import branding

DEFAULT_MANIFEST_KEY = "update"


def manifest_url(cfg: dict) -> str:
    return str(((cfg or {}).get(DEFAULT_MANIFEST_KEY) or {}).get("manifest_url") or "").strip()


def parse_version(text: str) -> tuple[int, ...]:
    """把 ``r8.10`` / ``8.10.2`` 这类字符串变成可比较的元组。"""
    digits = []
    current = ""
    for char in str(text or ""):
        if char.isdigit():
            current += char
        elif current:
            digits.append(int(current))
            current = ""
    if current:
        digits.append(int(current))
    return tuple(digits) or (0,)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def fetch_manifest(url: str, timeout: int = 20) -> dict:
    if not url:
        raise ValueError("未配置更新源")
    resp = requests.get(url, timeout=timeout, headers={"Cache-Control": "no-cache"})
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict) or not data.get("url"):
        raise ValueError("更新清单格式不对：至少要包含 version 与 url")
    return data


def check(cfg: dict) -> dict:
    """返回 {ok, latest, url, notes, sha256, message}；不抛异常，错误写进 message。"""
    url = manifest_url(cfg)
    if not url:
        return {"ok": False, "message": "还没配置更新源：在设置页填更新清单 URL（见交付说明）。"}
    try:
        data = fetch_manifest(url)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"检查更新失败：{type(exc).__name__}: {exc}"}
    latest = str(data.get("version") or "")
    current = branding.APP_RELEASE
    newer = is_newer(latest, current)
    return {
        "ok": True,
        "latest": latest,
        "current": current,
        "url": str(data.get("url") or ""),
        "sha256": str(data.get("sha256") or ""),
        "notes": str(data.get("notes") or ""),
        "newer": newer,
        "message": (f"发现新版本 {latest}（当前 {current}）" if newer
                    else f"已是最新版本（{current}）"),
    }


def download_and_stage(info: dict, work_dir: str, progress=None) -> str:
    """下载更新包到 work_dir 并校验 sha256，返回 zip 路径。"""
    url = str(info.get("url") or "")
    if not url:
        raise ValueError("更新清单里没有下载地址")
    os.makedirs(work_dir, exist_ok=True)
    name = os.path.basename(url.split("?")[0]) or "qingyao-update.zip"
    target = os.path.join(work_dir, name)
    with requests.get(url, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length") or 0)
        done = 0
        tmp = target + ".part"
        with open(tmp, "wb") as handle:
            for chunk in resp.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total, "下载更新包…")
    os.replace(tmp, target)
    expected = str(info.get("sha256") or "").lower()
    if expected:
        digest = hashlib.sha256()
        with open(target, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != expected:
            os.remove(target)
            raise ValueError("更新包 sha256 校验失败，已删除")
    return target


def apply(zip_path: str, app_root: str) -> str:
    """写一个「等主程序退出 → 解压覆盖 → 重新启动」的脚本并执行；返回脚本路径。

    Windows 写 ``update.bat``（cmd + PowerShell 解压）；
    macOS 写 ``update.command``（sh + 系统自带 unzip/ditto，双击也能跑）。
    调用方随后应退出程序。
    """
    if os.name == "nt":
        return _apply_windows(zip_path, app_root)
    if sys.platform == "darwin":
        return _apply_macos(zip_path, app_root)
    raise RuntimeError("自动替换目前只支持 Windows 与 macOS")


def _apply_windows(zip_path: str, app_root: str) -> str:
    bat = os.path.join(app_root, "update.bat")
    script = f"""@echo off
chcp 65001 >nul
echo 正在等待青瑶退出...
:wait
tasklist /fi "imagename eq python.exe" 2>nul | find /i "python.exe" >nul && (timeout /t 1 >nul & goto wait)
tasklist /fi "imagename eq Qingyao.exe" 2>nul | find /i "Qingyao.exe" >nul && (timeout /t 1 >nul & goto wait)
echo 正在解压新版本...
powershell -NoProfile -Command "Expand-Archive -LiteralPath '{zip_path}' -DestinationPath '{app_root}' -Force"
echo 更新完成，正在重新启动...
start "" "{os.path.join(app_root, 'run.bat')}"
del "%~f0"
"""
    with open(bat, "w", encoding="utf-8", newline="\r\n") as handle:
        handle.write(script)
    subprocess.Popen(["cmd", "/c", bat], cwd=app_root,
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    return bat


def _apply_macos(zip_path: str, app_root: str) -> str:
    """macOS：等本进程（PID）退出后用 ditto 解压覆盖，再启动 run.command。"""
    script_path = os.path.join(app_root, "update.command")
    wait_pid = os.getpid()
    # 路径里可能有空格/引号，统一用单引号转义后塞进 shell 脚本
    def q(text: str) -> str:
        return "'" + str(text).replace("'", "'\\''") + "'"

    restart = os.path.join(app_root, "run.command")
    if not os.path.isfile(restart):
        restart = os.path.join(app_root, "run.sh")
    script = f"""#!/bin/bash
# 青瑶自动更新脚本（程序退出后才会真正解压，避免覆盖正在运行的文件）
echo "正在等待青瑶退出…"
while kill -0 {wait_pid} 2>/dev/null; do sleep 1; done
echo "正在解压新版本…"
/usr/bin/ditto -x -k {q(zip_path)} {q(app_root)} || /usr/bin/unzip -o {q(zip_path)} -d {q(app_root)}
echo "更新完成，正在重新启动…"
/bin/chmod +x {q(restart)} 2>/dev/null
/usr/bin/open -a Terminal {q(restart)} 2>/dev/null || {q(restart)} &
sleep 1
rm -f "$0"
"""
    with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script)
    os.chmod(script_path, 0o755)
    subprocess.Popen(["/bin/bash", script_path], cwd=app_root,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return script_path


def update_work_dir(app_root: str) -> str:
    return os.path.join(app_root, "updates")


def app_root() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    from . import config as cfg_mod

    return cfg_mod.project_root()
