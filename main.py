"""Qingyao 入口。

用法：
    python main.py                 启动图形界面（默认 Qt 界面；缺 PySide6 时回退 Tk 并在控制台大字说明）
    python main.py --ui qt         强制 Qt 界面（缺 PySide6 时同样会回退，但会打印原因）
    python main.py --ui tk         临时回到旧 Tk 界面
    python main.py --check         仅运行环境自检并打印报告（含 Qt 环境段，同时写入 logs/自检报告.txt）
"""
from __future__ import annotations

import os
import sys

UI_CHOICES = ("qt", "tk")
DEFAULT_UI = "qt"  # r8.1：默认就是 Qt 界面；Tk 只在缺 PySide6 或显式 --ui tk 时使用


def parse_ui(argv: list[str]) -> str:
    """解析 --ui qt|tk；未指定时用默认值，非法值回退默认。"""
    for index, item in enumerate(argv):
        if item == "--ui" and index + 1 < len(argv):
            value = argv[index + 1].strip().lower()
            return value if value in UI_CHOICES else DEFAULT_UI
        if item.startswith("--ui="):
            value = item.split("=", 1)[1].strip().lower()
            return value if value in UI_CHOICES else DEFAULT_UI
    return DEFAULT_UI


def report_path() -> str:
    root = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(root, "logs", "自检报告.txt")


def write_report(text: str) -> str:
    """把自检报告落盘（UTF-8 BOM，Windows 记事本直接可读）。"""
    path = report_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8-sig", newline="\r\n") as handle:
            handle.write(text)
    except OSError as exc:
        return f"（报告写入失败：{type(exc).__name__}: {exc}）"
    return path


def run_check() -> int:
    """环境自检：任何一段崩掉都要把报告写完、退出码保持 0，方便用户看完再关窗口。"""
    sections: list[str] = []
    try:
        from launcher import check

        try:
            sections.append(check.format_report(check.run_checks(include_network=True)))
        except BaseException as exc:  # noqa: BLE001 - 单段失败不影响整份报告
            sections.append(f"【基础环境自检】采集失败：{type(exc).__name__}: {exc}")
    except BaseException as exc:  # noqa: BLE001
        sections.append(f"【基础环境自检】模块导入失败：{type(exc).__name__}: {exc}")

    try:
        from launcher import diagnostics
    except BaseException as exc:  # noqa: BLE001
        diagnostics = None  # type: ignore[assignment]
        sections.append(f"【诊断模块】导入失败：{type(exc).__name__}: {exc}")

    if diagnostics is not None:
        for label, func in (
            ("运行环境定位", diagnostics.runtime_location_report),
            ("渲染环境", diagnostics.render_environment_report),
            ("Qt 环境", diagnostics.qt_environment_report),
        ):
            try:
                sections.append(func())
            except BaseException as exc:  # noqa: BLE001 - 含 SystemExit/abort 级异常
                sections.append(f"【{label}】采集失败：{type(exc).__name__}: {exc}")

    text = "\n".join(sections).rstrip() + "\n"
    print(text)
    path = write_report(text)
    print(f"报告已保存到：{path}")
    print("提示：自检失败也不影响启动；默认界面是 Qt（缺 PySide6 才回退 Tk）。")
    return 0


def startup_line() -> str:
    """启动第一行：版本、程序目录、配置文件、当前主题（用户一眼看出跑的是哪一份）。"""
    from launcher import branding, config as cfg_mod

    try:
        program = branding.program_dir()
    except Exception:  # noqa: BLE001
        program = "未知"
    try:
        cfg_path = cfg_mod.config_path()
    except Exception:  # noqa: BLE001
        cfg_path = "未知"
    try:
        theme = str((cfg_mod.load_config().get("appearance") or {}).get("theme") or "bright")
    except Exception:  # noqa: BLE001
        theme = "bright"
    return (f"[{branding.VERSION_LABEL}] 程序目录={program} | 配置文件={cfg_path} | 主题={theme}")


def missing_ui_deps_message() -> str:
    """Qt 起不来（多数是 .venv 里缺 PySide6）时的提示：一句原因 + 一条能照做的修复。"""
    if sys.platform == "darwin":
        return "\n".join((
            "原因：项目自带的 .venv 里没有装 PySide6（macOS 上只有 Qt 界面，Tk 回退不可用）。",
            "修复：在项目文件夹里执行",
            "      .venv/bin/python -m pip install -r requirements-ui.txt",
            "      然后重新双击「启动.command」（或执行 ./run.sh）即可进入界面。",
        ))
    return "\n".join((
        ">>> 现在显示的是旧 Tk 界面，不是 r8.1 的新界面 —— 你报的闪白/滚轮问题只有新界面才修好。",
        "原因：项目自带的 .venv 里没有装 PySide6。",
        "修复：双击文件夹里的「安装界面依赖.bat」（会把 PySide6 6.12.1 装进 .venv），",
        "      等价命令：.venv\\Scripts\\python.exe -m pip install -r requirements-ui.txt",
        "      然后重新双击 run.bat 即可进新界面。",
    ))


UI_LABEL = {"qt": "Qt（PySide6）", "tk": "Tk（旧界面·回退）"}


def ui_banner(ui: str) -> str:
    """控制台也标明当前界面 + 构建标识（界面上另有徽标与底栏）。"""
    from launcher import branding

    tail = "" if sys.platform == "darwin" else " ｜ 临时回退旧界面：python main.py --ui tk"
    return f"当前界面：{UI_LABEL.get(ui, ui)} ｜ 构建 {branding.build_stamp()}{tail}"


def main() -> int:
    print(startup_line(), flush=True)
    print(ui_banner(parse_ui(sys.argv[1:])), flush=True)
    if "--check" in sys.argv:
        return run_check()

    ui = parse_ui(sys.argv[1:])
    if ui == "qt":
        qt_ok, qt_detail = False, "Qt 界面模块不可用"
        try:
            from launcher import ui_qt

            qt_ok, qt_detail = ui_qt.preflight()
            if qt_ok:
                code = int(ui_qt.run())
                if code not in (3, 4):
                    return code
                qt_ok, qt_detail = False, f"Qt 界面未能启动（返回码 {code}），见上方输出"
        except ImportError as exc:
            qt_ok, qt_detail = False, f"缺少 PySide6：{exc}"
        except BaseException as exc:  # noqa: BLE001 - Qt 侧任何异常都回退 Tk
            qt_ok, qt_detail = False, f"{type(exc).__name__}: {exc}"
        if not qt_ok:
            print("=" * 60)
            print("!! 注意：Qt 界面未能启动，已自动回退到旧 Tk 界面（这不是 r8.1 的新界面）!!")
            print(f"原因：{qt_detail}")
            print(missing_ui_deps_message())
            print("装好依赖后重新双击 run.bat，就会进 r8.1 新界面。")
            print("=" * 60)
            print()

    try:
        from launcher.gui import run_gui
    except ImportError as exc:
        # macOS 的 python 通常不带 tkinter（Homebrew 需要单独装 python-tk），
        # Tk 回退在这里必然失败：直接说清楚缺什么，不要甩一堆 traceback。
        print("=" * 60)
        print("Qt 界面没起来，Tk 旧界面也起不来：当前 Python 没有 tkinter。")
        print(f"原因：{exc}")
        if sys.platform == "darwin":
            print("macOS 上请装好 PySide6 后重新启动（只有 Qt 界面）：")
            print("  .venv/bin/python -m pip install -r requirements-ui.txt")
        else:
            print("请装好 PySide6 后重新启动：")
            print("  .venv\\Scripts\\python.exe -m pip install -r requirements-ui.txt")
            print("  （或双击「安装界面依赖.bat」）")
        print("=" * 60)
        return 5

    run_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
