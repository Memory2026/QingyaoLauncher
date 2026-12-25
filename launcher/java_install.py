"""r8.7：Java 自动下载安装（Adoptium / Eclipse Temurin）。

口径：

* 只按 **官方 Adoptium API** 取 Windows x64 的 JRE 压缩包，不做第三方镜像；
* 装到启动器自己的目录（``<launcher_root>/runtime/java-<大版本>``），不污染系统 PATH；
* 每一大版本（8 / 17 / 21 / 25）只装一次，装过就直接复用；
* 整个流程是「查 API → 下载 → 解压 → 找 java.exe」，任何一步失败都抛异常，由界面翻译成中文。
"""
from __future__ import annotations

import os
import platform
import shutil
import sys
import tarfile
import zipfile

import requests

ADOPTIUM_API = "https://api.adoptium.net/v3/assets/latest/{major}/hotspot"

#: MC 版本 → 建议 Java 大版本（按官方发布要求粗分，够日常用）
#: 1.20.5 起要求 21；1.18–1.20.4 用 17；1.17 及更早用 8
_JAVA_RULES = (
    (21, ("1.20.5", "1.20.6", "1.21", "1.22", "26.")),
    (17, ("1.18", "1.19", "1.20")),
    (8, ("1.17", "1.16", "1.15", "1.14", "1.13", "1.12", "1.11", "1.10", "1.9", "1.8", "1.7")),
)


def recommended_major(mc_version: str) -> int:
    """按 MC 版本号给出建议的 Java 大版本；认不出来给 21（现代版本最常用）。"""
    text = str(mc_version or "").strip()
    if not text:
        return 21
    for major, prefixes in _JAVA_RULES:
        for prefix in prefixes:
            if text.startswith(prefix):
                return major
    return 21


def fetch_asset(major: int, timeout: int = 25) -> dict:
    """取 Adoptium 最新 JRE 包信息：{link, name, size, release, major}。

    按当前系统给出 os / arch / image_type：
    - Windows：os=windows，zip 包；
    - macOS：os=mac，arm64 / x64，tar.gz 包（Apple Silicon 用 aarch64）；
    - 其它：按 linux 处理。
    """
    if os.name == "nt":
        target_os, arch, image_type = "windows", "x64", "jre"
    elif sys.platform == "darwin":
        target_os = "mac"
        arch = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
        image_type = "jre"
    else:
        target_os, arch, image_type = "linux", "x64", "jre"
    params = {
        "architecture": arch,
        "image_type": image_type,
        "os": target_os,
        "vendor": "eclipse",
        "project": "jdk",
    }
    resp = requests.get(ADOPTIUM_API.format(major=int(major)), params=params, timeout=timeout)
    resp.raise_for_status()
    rows = resp.json() or []
    if not rows:
        raise RuntimeError(f"Adoptium 没有 Java {major} 的安装包")
    row = rows[0]
    binary = row.get("binary") or {}
    package = binary.get("package") or {}
    link = str(package.get("link") or "")
    if not link:
        raise RuntimeError("Adoptium 返回的下载链接为空")
    return {
        "link": link,
        "name": str(package.get("name") or f"java-{major}.zip"),
        "size": int(package.get("size") or 0),
        "release": str(row.get("release_name") or ""),
        "major": int(major),
    }


def _download(url: str, target: str, progress=None, timeout: int = 60) -> str:
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with requests.get(url, stream=True, timeout=timeout) as resp:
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
                    progress(done, total, "下载 Java 运行时…")
    os.replace(tmp, target)
    return target


def install(major: int, runtime_root: str, progress=None) -> str:
    """下载并解压 Java 到 ``runtime_root/java-<major>``，返回 java 可执行文件路径。"""
    folder = os.path.join(runtime_root, f"java-{int(major)}")
    existing = find_java(folder)
    if existing:
        return existing
    asset = fetch_asset(major)
    zip_path = os.path.join(runtime_root, asset["name"])
    if progress:
        progress(0, asset["size"], f"准备下载 Java {major}（{asset['size'] // 1048576} MB）…")
    _download(asset["link"], zip_path, progress=progress)
    if progress:
        progress(1, 1, "解压 Java 运行时…")
    os.makedirs(folder, exist_ok=True)
    if asset["name"].lower().endswith((".tar.gz", ".tgz")):
        # macOS / Linux：Adoptium 给的是 tar.gz，包内自带顶层目录（jdk-xx/… 或 jdk-xx.jdk/Contents/Home）
        with tarfile.open(zip_path, "r:gz") as tf:
            tf.extractall(folder)
    else:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(folder)
    try:
        os.remove(zip_path)
    except OSError:
        pass
    java = find_java(folder)
    if not java:
        raise RuntimeError("解压后没找到 java 可执行文件")
    return java


def find_java(folder: str) -> str:
    """在解压目录里找 java(.exe)。"""
    if not folder or not os.path.isdir(folder):
        return ""
    exe = "java.exe" if os.name == "nt" else "java"
    for root, _dirs, files in os.walk(folder):
        if exe in files and os.path.basename(root) == "bin":
            return os.path.join(root, exe)
    return ""


def runtime_root(launcher_root: str) -> str:
    return os.path.join(launcher_root, "runtime")


def purge(folder: str) -> None:
    """删掉装坏的运行时（手动重装用）。"""
    if folder and os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)
