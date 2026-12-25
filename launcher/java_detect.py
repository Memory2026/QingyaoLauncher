"""Java 运行时探测、版本匹配与 Mojang 自带 runtime 封装。

已核实（minecraft-launcher-lib 8.0 源码）：
- java_utils.find_system_java_versions_information() 可扫描常见安装目录；
- runtime.install_jvm_runtime(component, minecraft_directory, callback=...) 可下载
  Mojang 自带 JRE；runtime.get_executable_path(component, minecraft_directory) 取路径；
- 版本 JSON 的 javaVersion.component / majorVersion 指明该版本需要的 Java 大版本。

本模块优先用自带扫描（不依赖 mclib 也能工作），mclib 的 runtime 下载为可选增强。
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys

from . import versions as ver_mod


def _exe_name() -> str:
    return "java.exe" if os.name == "nt" else "java"


def run_java_version(exe: str, timeout: int = 8) -> dict | None:
    """执行 `java -version` 并解析大版本号；失败返回 None。"""
    try:
        proc = subprocess.run(
            [exe, "-version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
        out = (proc.stderr or "") + (proc.stdout or "")
        match = re.search(r'version "(\d+)(?:\.(\d+))?', out)
        if not match:
            return None
        major = int(match.group(1))
        if major == 1 and match.group(2):  # 1.8 -> 8
            major = int(match.group(2))
        first_line = out.strip().splitlines()[0] if out.strip() else ""
        return {"major": major, "version_text": first_line}
    except Exception:
        return None


def _candidate_roots(game_dir: str | None = None) -> list[str]:
    roots: list[str] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        roots.append(java_home)
    if os.name == "nt":
        roots += [
            r"C:\Program Files\Java",
            r"C:\Program Files (x86)\Java",
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\Microsoft",
            r"C:\Program Files\Zulu",
            r"C:\Program Files\Amazon Corretto",
            r"C:\Program Files\BellSoft",
            r"C:\Program Files\Semeru",
        ]
        if game_dir:
            roots.append(os.path.join(game_dir, "runtime"))
    elif sys.platform == "darwin":
        # macOS：系统 JDK 统一装在 /Library/Java/JavaVirtualMachines/<jdk>.jdk/Contents/Home
        roots += [
            "/Library/Java/JavaVirtualMachines",
            os.path.expanduser("~/Library/Java/JavaVirtualMachines"),
            "/opt/homebrew/opt/openjdk",
            "/usr/local/opt/openjdk",
        ]
        if game_dir:
            roots.append(os.path.join(game_dir, "runtime"))
    else:
        roots += ["/usr/lib/jvm", "/usr/lib/sdk", "/opt/java", "/opt/jdk", "/usr/java"]
    return roots


def _mac_java_home_candidate() -> str | None:
    """macOS 专用：问一下 /usr/libexec/java_home，拿到当前默认 JDK 的 Home 目录。"""
    try:
        proc = subprocess.run(
            ["/usr/libexec/java_home"],
            capture_output=True,
            text=True,
            timeout=8,
            errors="replace",
        )
        home = (proc.stdout or "").strip()
        if proc.returncode == 0 and home and os.path.isdir(home):
            return home
    except Exception:  # noqa: BLE001
        pass
    return None


def find_java_candidates(game_dir: str | None = None) -> list[dict]:
    """返回去重后的 Java 候选列表，按大版本从高到低排序。

    每项：{"path", "major", "version_text", "source"}
    """
    seen: set[str] = set()
    result: list[dict] = []

    def add(exe: str, source: str) -> None:
        if not exe or not os.path.isfile(exe):
            return
        real = os.path.realpath(exe)
        if real in seen:
            return
        info = run_java_version(exe)
        if info is None:
            return
        seen.add(real)
        result.append(
            {
                "path": exe,
                "major": info["major"],
                "version_text": info["version_text"],
                "source": source,
            }
        )

    which = shutil.which("java") or shutil.which("javaw")
    if which:
        add(which, "PATH")

    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        add(os.path.join(java_home, "bin", _exe_name()), "JAVA_HOME")

    if sys.platform == "darwin":
        # macOS：/usr/libexec/java_home 报的当前默认 JDK 最可信，先收进来
        default_home = _mac_java_home_candidate()
        if default_home:
            add(os.path.join(default_home, "bin", _exe_name()), "系统默认 JDK")

    for base in _candidate_roots(game_dir):
        if not base or not os.path.isdir(base):
            continue
        direct = os.path.join(base, "bin", _exe_name())
        if os.path.isfile(direct):
            add(direct, "常见安装目录")
            continue
        # macOS 的 .jdk 包和 Mojang 自带 runtime 都把真正的 Home 埋几层，
        # 直接递归找 bin/java（Linux/Windows 同样适用）。
        try:
            for exe in glob.glob(os.path.join(base, "**", "bin", _exe_name()), recursive=True):
                add(exe, "常见安装目录")
        except OSError:
            continue

    # 大版本优先；同版本时优先真实 JDK 目录里的 java，而不是 /usr/bin/java 这个转发壳
    result.sort(key=lambda x: (x["major"], 0 if x["path"].startswith("/usr/bin/") else 1, x["path"]),
                reverse=True)
    return result


def resolve_java(cfg: dict, game_dir: str | None = None) -> dict | None:
    """按配置手动路径 -> 自动探测的顺序返回可用 Java；没有则 None。"""
    manual = (cfg.get("java", {}) or {}).get("executable_path", "")
    # 配置可能被写成非字符串（例如误存了 Java 候选 dict）；os.path.isfile 只接受路径字符串，
    # 这里先做类型守卫，避免在自动探测前抛 TypeError。
    if isinstance(manual, str) and manual and os.path.isfile(manual):
        info = run_java_version(manual)
        if info:
            return {"path": manual, "major": info["major"], "version_text": info["version_text"], "source": "手动选择"}
    candidates = find_java_candidates(game_dir)
    return candidates[0] if candidates else None


def required_java_major(game_dir: str, version: str) -> int | None:
    """从已安装版本 JSON 读取要求的 Java 大版本；读不到返回 None。"""
    data = ver_mod.read_version_json(game_dir, version)
    if not data:
        return None
    java_version = data.get("javaVersion") or {}
    major = java_version.get("majorVersion")
    try:
        return int(major) if major is not None else None
    except (TypeError, ValueError):
        return None


def recommend_java(candidates: list[dict], required_major: int | None) -> dict | None:
    """挑一个最合适的 Java。

    * 有 ``required_major``：在「够新」的候选里挑**版本最接近**的那个
      （MC 1.20.1 要 17 时别直接塞 Java 26——新版 JVM 更容易把老版本模组带崩）；
    * 没有可用要求：返回版本最高的候选；
    * 全都不够新：返回最高的那个，由界面提示可能不兼容。
    """
    if not candidates:
        return None
    if required_major is None:
        return candidates[0]
    suitable = [c for c in candidates if c["major"] >= required_major]
    if suitable:
        return min(suitable, key=lambda c: (c["major"], c["path"]))
    return candidates[0]


def auto_java_for_version(game_dir: str, version: str) -> dict | None:
    """按版本 JSON 要求的 Java 大版本，自动挑一个够用且最接近的 Java。"""
    candidates = find_java_candidates(game_dir)
    return recommend_java(candidates, required_java_major(game_dir, version))


def ensure_runtime_for_version(version: str, game_dir: str, callback: dict | None = None) -> str | None:
    """可选增强：通过 mclib 下载/定位 Mojang 自带 JVM runtime。

    返回 java 可执行文件路径；失败返回 None。
    注意：runtime 清单 URL 与组件名来自 mclib 8.0 源码，跨版本可能变化；
    本函数在云端未实际下载验证，Windows 上首次使用需联网。
    """
    try:
        from minecraft_launcher_lib import runtime as mcl_runtime
    except Exception:
        return None
    data = ver_mod.read_version_json(game_dir, version)
    if not data:
        return None
    component = (data.get("javaVersion") or {}).get("component")
    if not component:
        return None
    existing = mcl_runtime.get_executable_path(component, game_dir)
    if existing and os.path.isfile(existing):
        return existing
    try:
        mcl_runtime.install_jvm_runtime(component, game_dir, callback=callback)
    except Exception:
        return None
    path = mcl_runtime.get_executable_path(component, game_dir)
    return path if path and os.path.isfile(path) else None
