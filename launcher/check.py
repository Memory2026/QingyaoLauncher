"""环境自检：Python 版本、依赖、tkinter、配置目录可写、Java 探测、清单网络。

被 main.py --check 与 GUI 设置页“环境自检”按钮调用。
返回 [(检查项, 是否通过, 详情)]，不抛异常。
"""
from __future__ import annotations

import os
import sys
import tempfile

from . import branding
from . import config as cfg_mod


def _check_python() -> tuple[bool, str]:
    ok = sys.version_info >= (3, 10)
    return ok, f"Python {sys.version.split()[0]}（需要 3.10+）"


def _mclib_version(mcl: object) -> str:
    """优先读取模块版本；模块未暴露 __version__ 时回退到安装包元数据。"""
    module_version = getattr(mcl, "__version__", None)
    if module_version:
        return str(module_version)
    try:
        from importlib.metadata import PackageNotFoundError, version as package_version

        for distribution in ("minecraft-launcher-lib", "minecraft_launcher_lib"):
            try:
                return str(package_version(distribution))
            except PackageNotFoundError:
                continue
    except Exception:  # noqa: BLE001
        pass
    return "未知（包元数据不可读）"


def _check_mclib() -> tuple[bool, str]:
    try:
        import minecraft_launcher_lib as mcl

        version = _mclib_version(mcl)
        return True, f"minecraft-launcher-lib {version}"
    except Exception as exc:  # noqa: BLE001
        return False, f"未安装或导入失败：{type(exc).__name__}: {exc}（请运行 run.bat 安装依赖）"


def _check_requests() -> tuple[bool, str]:
    try:
        import requests

        return True, f"requests {requests.__version__}"
    except Exception as exc:  # noqa: BLE001
        return False, f"requests 不可用：{exc}"


def _check_tkinter() -> tuple[bool, str]:
    try:
        import tkinter

        return True, f"tkinter 可用（Tk {tkinter.TkVersion}）"
    except Exception as exc:  # noqa: BLE001
        if sys.platform == "darwin":
            # macOS 只有 Qt 一套界面，没有 tkinter 不是问题
            return True, "macOS 不需要 tkinter：界面走 Qt（PySide6），Tk 旧界面仅在 Windows 上可选"
        return False, f"tkinter 不可用：{exc}（Windows 官方 Python 自带；Linux 需安装 python3-tk）"


def _check_pillow() -> tuple[bool, str]:
    """Pillow 为可选依赖：缺失返回 False，但报告中归为“可选未装”，不判核心失败。"""
    try:
        import PIL

        return True, f"Pillow {PIL.__version__} 可用（背景图支持 JPG/WEBP/BMP、缩放与遮罩）"
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"未安装或导入失败：{type(exc).__name__}: {exc}。"
            "JPG/JPEG/WebP/BMP 等背景可能无法加载；当前仅支持 tkinter 原生 PNG/GIF 原图。"
            "可手动执行：python -m pip install Pillow"
        )


def _check_tkinterdnd2() -> tuple[bool, str]:
    """tkinterdnd2 为可选依赖：缺失返回 False，但报告中归为“可选未装”，不判核心失败。"""
    try:
        import tkinterdnd2

        version = getattr(tkinterdnd2, "__version__", "已安装")
        return True, f"tkinterdnd2 {version} 可用（整合包导入区支持系统文件拖拽）"
    except Exception as exc:  # noqa: BLE001
        return False, (
            f"未安装或导入失败：{type(exc).__name__}: {exc}。"
            "整合包导入仍可点击选择/选择文件夹。"
            "可手动执行：python -m pip install tkinterdnd2"
        )


def _check_config_writable() -> tuple[bool, str]:
    path = cfg_mod.config_path()
    try:
        os.makedirs(cfg_mod.project_root(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=cfg_mod.project_root(), suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            f.write("ok")
        os.remove(tmp)
        return True, f"配置目录可写：{os.path.dirname(path)}"
    except Exception as exc:  # noqa: BLE001
        return False, f"配置目录不可写：{exc}（请把工程解压到非系统保护目录，如 D:\\MCLauncher）"


def _check_java() -> tuple[bool, str]:
    try:
        from . import java_detect

        candidates = java_detect.find_java_candidates()
        if not candidates:
            return False, "未自动探测到 Java；可在界面手动选择 java.exe（新版 MC 通常需要 Java 17/21）"
        top = candidates[0]
        return True, f"探测到 {len(candidates)} 个 Java；首选 {top['major']}：{top['path']}"
    except Exception as exc:  # noqa: BLE001
        return False, f"Java 探测异常：{exc}"


def _check_manifest() -> tuple[bool, str]:
    try:
        import requests

        resp = requests.get(
            "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
            timeout=8,
            headers={"User-Agent": "mc-offline-launcher/1.0"},
        )
        resp.raise_for_status()
        return True, f"官方版本清单可达（HTTP {resp.status_code}，{len(resp.content)} 字节）"
    except Exception as exc:  # noqa: BLE001
        return False, f"官方清单暂不可达：{type(exc).__name__}: {exc}（可在界面切换 BMCLAPI 镜像，或检查网络/代理）"


def run_checks(include_network: bool = True) -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []
    for name, fn in (
        ("Python 版本", _check_python),
        ("minecraft-launcher-lib", _check_mclib),
        ("requests", _check_requests),
        ("tkinter 图形界面", _check_tkinter),
        ("Pillow（可选背景图）", _check_pillow),
        ("tkinterdnd2（可选拖拽导入）", _check_tkinterdnd2),
        ("配置目录权限", _check_config_writable),
        ("Java 运行时", _check_java),
    ):
        ok, detail = fn()
        checks.append((name, ok, detail))
    if include_network:
        ok, detail = _check_manifest()
        checks.append(("官方版本清单网络", ok, detail))
    return checks


OPTIONAL_CHECK_NAMES = {
    "Pillow（可选背景图）",
    "tkinterdnd2（可选拖拽导入）",
}


def format_report(checks: list[tuple[str, bool, str]]) -> str:
    required = [item for item in checks if item[0] not in OPTIONAL_CHECK_NAMES]
    optional = [item for item in checks if item[0] in OPTIONAL_CHECK_NAMES]
    required_failed = [item for item in required if not item[1]]
    optional_missing = [item for item in optional if not item[1]]

    lines = [f"{branding.VERSION_LABEL} 环境自检报告", "=" * 48]
    lines.append("【必需依赖 / 核心环境】")
    for name, ok, detail in required:
        lines.append(f"[{'通过' if ok else '失败'}] {name}: {detail}")

    lines.append("")
    lines.append("【可选增强依赖】")
    for name, ok, detail in optional:
        status = "可用" if ok else "可选未装"
        lines.append(f"[{status}] {name}: {detail}")

    lines.append("")
    lines.append("=" * 48)
    if required_failed:
        lines.append(f"核心环境有 {len(required_failed)} 项未通过，请先按上面的提示处理。")
    else:
        lines.append("核心环境检查通过；可选依赖缺失不会阻止启动器运行。")
    if optional_missing:
        lines.append(f"可选增强依赖有 {len(optional_missing)} 项未安装，仅影响背景格式或拖拽导入等增强能力。")
    lines.append("说明：网络与 Java 探测结果仅代表当前环境；Windows 实机以 run.bat 自检为准。")
    return "\n".join(lines)
