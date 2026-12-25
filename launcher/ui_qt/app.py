"""UI19 Qt 启动入口：创建 QApplication、应用主题、打开主窗口。

PySide6 缺失时给出中文提示与 pip 安装指引（不直接栈崩溃），并提示可回退 ``--ui tk``。
"""
from __future__ import annotations

import os
import sys

from .. import config as cfg_mod
from .. import diagnostics as diag_mod


def missing_pyside_message() -> str:
    from .. import ui_deps

    return (
        "Qt 界面需要 PySide6，但当前环境没有安装。\n\n"
        "请任选一种方式安装后重新运行：\n"
        "  python -m pip install -r requirements-ui.txt\n"
        f"  python -m pip install PySide6=={ui_deps.PYSIDE_PINNED_VERSION}\n\n"
        f"r8.0 定版：PySide6=={ui_deps.PYSIDE_PINNED_VERSION}"
        "（Windows + Python 3.14 实机验证通过），不要装 6.8.x——"
        "6.8.x 的 Requires-Python 是 <3.14，在 Python 3.14 上会报"
        "「Could not find a version」，那是版本链条断了，不是网络问题。\n\n"
        "暂时也可以用旧 Tk 界面：run.bat --ui tk\n"
    )


def _configure_platform() -> None:
    """无显示环境（如无头测试）自动回退 offscreen，避免直接报 xcb 错误。"""
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"


def preflight(timeout: int = 20) -> tuple[bool, str]:
    """启动前用子进程试一下 Qt 平台插件，避免主进程被 abort。

    返回 (可用, 说明)。失败时主进程还活着，main.py 可以干净地回退 Tk 并打印原因。
    """
    if os.environ.get("MC_SKIP_QT_PREFLIGHT") == "1":
        return True, "已跳过 Qt 预检（MC_SKIP_QT_PREFLIGHT=1）"
    _configure_platform()
    from .. import diagnostics as diag_mod

    try:
        probe = diag_mod.probe_qt_platform(force_offscreen=False, use_env=True, timeout=timeout)
    except BaseException as exc:  # noqa: BLE001 - 预检自身出错也不能卡死启动
        return True, f"Qt 预检异常，按可用处理：{type(exc).__name__}: {exc}"
    if probe.get("state") == "ok":
        return True, f"Qt 平台插件 {probe.get('platform') or '已加载'}"
    detail = probe.get("reason") or "Qt 平台插件初始化失败"
    tail = probe.get("stderr_tail") or ""
    if tail:
        detail += "\n" + "\n".join("  " + row.strip() for row in tail.splitlines()[-4:])
    return False, detail


def run(cfg: dict | None = None) -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except Exception:  # noqa: BLE001 - 缺依赖时给中文提示
        print(missing_pyside_message())
        return 3

    _configure_platform()
    from .window import MainWindow

    try:
        app = QApplication.instance() or QApplication(sys.argv)
    except BaseException as exc:  # noqa: BLE001 - 交给 main.py 回退 Tk
        print(f"Qt 界面初始化失败：{type(exc).__name__}: {exc}")
        return 4
    from .. import branding

    # macOS：Qt 的默认字体名会落到不存在的 "Sans Serif"（每次启动都报字体别名告警），
    # 显式指定系统正文字体，字号跟 QSS 的 13px 对齐。
    if sys.platform == "darwin":
        try:
            from PySide6.QtGui import QFont

            app.setFont(QFont("PingFang SC", 13))
        except Exception:  # noqa: BLE001 - 设不上就用系统默认，不影响启动
            pass
    app.setApplicationName(branding.APP_NAME)
    app.setApplicationDisplayName(branding.APP_NAME)
    app.setOrganizationName(branding.APP_NAME)
    icon = branding.window_icon()
    if icon is not None:
        app.setWindowIcon(icon)
    cfg = cfg or cfg_mod.load_config()
    diag = diag_mod.Diagnostics(app=None)
    try:
        from .. import ui_deps

        diag.write("info", "启动 Qt 界面", ui="qt", pyside=ui_deps.installed_pyside_version())
    except Exception:  # noqa: BLE001
        pass
    window = MainWindow(cfg=cfg, diag=diag)
    window.show()
    return int(app.exec())
