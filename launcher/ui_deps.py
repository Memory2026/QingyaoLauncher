"""Qt 界面依赖（PySide6）的探测与“首次启动要不要现在装”的询问逻辑。

为什么要单独一个模块：``run.bat`` 是 cmd 脚本，分支写多了容易出错、也没法自动测试。
这里把“判断是否需要问、问完该干什么”做成纯函数，bat 只负责：
``"%VPY%" -m launcher.ui_deps --ask`` → 看退出码决定装依赖 / 回退 Tk / 直接启动。

退出码约定（bat 只看这个）：

* ``10`` 用户选择「现在安装」→ bat 调用 ``安装界面依赖.bat``
* ``11`` 用户选择「先用旧界面 / 或直接跳过」→ bat 用 ``--ui tk`` 启动
* ``12`` 不用问：PySide6 已装、已显式指定 ``--ui tk``、或带了 ``--no-prompt`` / 环境变量跳过

测量说明（对应自检文案里的数字）：
* PySide6 在 Windows 上要下载 4 个 wheel：PySide6 0.5 MB + shiboken6 1.1 MB
  + PySide6_Essentials 69 MB + PySide6_Addons 122 MB ≈ **193 MB**（PyPI 元数据量级，
  6.8.1 实测 192.9 MB，6.11–6.12 同量级）；
* 装完占用明显更大：本机（Linux）实测 PySide6 目录 633.2 MB + shiboken6 0.4 MB，
  Windows 通常同量级，具体以实机为准。
"""
from __future__ import annotations

import os
import sys

#: 量级参考（MB）：PySide6 四个 Windows wheel 之和
PYSIDE_DOWNLOAD_MB = 192.9
#: 实测安装后占用（MB）：本机 Linux site-packages 实际字节数
PYSIDE_INSTALLED_MB = 634
REQUIREMENTS_FILE = "requirements-ui.txt"
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

#: 支持的 PySide6 区间（与 requirements-ui.txt 保持同一条线）
#: 下限 6.11.3：从这里开始 wheel 是 cp310-abi3，Python 3.10–3.14 都能装；
#: 上限 6.13（不含）：不盲吃未验证的新版本；6.8.x 之所以被换掉，是因为它
#: 的 Requires-Python 是 <3.14，Python 3.14 上 pip 会报「找不到满足 6.8.1 的版本」。
PYSIDE_PINNED_VERSION = "6.12.1"   # requirements-ui.txt 锁定的版本（用户 Windows+Py3.14 实测通过）
PYSIDE_MIN_VERSION = "6.11.3"
PYSIDE_MAX_EXCLUSIVE = "6.13"
#: 低于这个版本就算「太老，建议升级」（与下限一致，单列一个名字便于自检文案引用）
PYSIDE_TOO_OLD_BELOW = "6.11.3"

EXIT_INSTALL = 10
EXIT_USE_TK = 11
EXIT_SKIP = 12

PROMPT_TEXT = (
    "检测到 Qt 界面依赖（PySide6）还没安装。\n"
    f"装它要下载约 {PYSIDE_DOWNLOAD_MB:.0f} MB，装完占用约 {PYSIDE_INSTALLED_MB} MB。\n"
    "是否现在安装界面依赖？(Y/N) "
)


def parse_version(text: str) -> tuple[int, ...]:
    """把 ``6.12.1`` / ``6.8.1.dev0`` 这类字符串切成可比较的数字元组。

    只取开头的数字段，遇到非数字就停（``6.12.1rc1`` → ``(6, 12, 1)``），
    够用且不引入第三方依赖。
    """
    parts: list[int] = []
    for chunk in str(text or "").strip().split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def pyside_version_support(version: str) -> str:
    """判断一个 PySide6 版本号落在哪个区间。

    返回 ``ok`` / ``too_old`` / ``too_new`` / ``unknown``。
    """
    parsed = parse_version(version)
    if not parsed:
        return "unknown"
    if parsed < parse_version(PYSIDE_TOO_OLD_BELOW):
        return "too_old"
    if parsed >= parse_version(PYSIDE_MAX_EXCLUSIVE):
        return "too_new"
    return "ok"


def pyside_version_hint(version: str) -> str:
    """自检/安装脚本用的一句人话结论。"""
    state = pyside_version_support(version)
    if state == "ok":
        tail = " ✓ 与锁定版本一致" if parse_version(version) == parse_version(PYSIDE_PINNED_VERSION) else ""
        return (f"PySide6 {version} 可用（{PYSIDE_MIN_VERSION} ≤ 版本 < {PYSIDE_MAX_EXCLUSIVE}，"
                f"requirements 锁定 {PYSIDE_PINNED_VERSION}{tail}）")
    if state == "too_old":
        return (f"PySide6 {version} 太旧：请升级到 {PYSIDE_MIN_VERSION} 以上"
                f"（python -m pip install -U -r requirements-ui.txt）")
    if state == "too_new":
        return (f"PySide6 {version} 高于已验证上限 {PYSIDE_MAX_EXCLUSIVE}："
                "可能能用但未验证，出问题请先降回区间内")
    return "PySide6 版本号无法解析"


def installed_pyside_version() -> str:
    """返回当前解释器里的 PySide6 版本号；没装返回空串。不构造 QApplication。

    三级兜底（踩过的坑）：
    1. ``importlib.metadata.version("PySide6")`` —— 最可靠，任何版本都有；
    2. ``PySide6.__version__`` —— 6.8.x 有，**6.12 起这个属性被移除了**，
       直接读会 AttributeError（安装脚本曾在 6.12 上打印失败）；
    3. ``PySide6.QtCore.qVersion()`` —— 最后兜底，拿的是 Qt 版本，同号段可用。
    """
    try:
        from importlib.metadata import version as _meta_version

        text = str(_meta_version("PySide6") or "").strip()
        if text:
            return text
    except Exception:  # noqa: BLE001 - 元数据缺失/未装都继续往下试
        pass
    try:
        import PySide6

        text = str(getattr(PySide6, "__version__", "") or "").strip()
        if text:
            return text
        from PySide6 import QtCore

        return str(QtCore.qVersion() or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def pyside_available(importer=None) -> bool:
    """PySide6 能不能导入。测试里传入假的 importer，不依赖真实环境。"""
    if importer is not None:
        try:
            importer("PySide6")
            return True
        except Exception:  # noqa: BLE001
            return False
    try:
        import PySide6  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def wants_skip(argv=None, env=None) -> bool:
    """带了 --no-prompt、设了 MC_NO_UI_PROMPT=1、或已经显式 --ui tk，就不问。"""
    argv = list(sys.argv[1:] if argv is None else argv)
    env = os.environ if env is None else env
    if "--no-prompt" in argv:
        return True
    if str(env.get("MC_NO_UI_PROMPT") or "").strip() in ("1", "true", "yes", "on"):
        return True
    for index, item in enumerate(argv):
        lowered = str(item).lower()
        if lowered in ("--ui",) and index + 1 < len(argv) and str(argv[index + 1]).lower() == "tk":
            return True
        if lowered in ("--ui=tk", "-ui=tk"):
            return True
    return False


def parse_answer(text: str) -> str:
    """把用户输入归一成 ``install`` / ``tk`` / ``again``（看不懂就再问一次）。"""
    value = str(text or "").strip().lower()
    if value in ("y", "yes", "是", "好", "1"):
        return "install"
    if value in ("n", "no", "否", "不", "2"):
        return "tk"
    if value == "":
        return "tk"
    return "again"


def decide(argv=None, env=None, has_pyside=None, ask=None, attempts: int = 3) -> str:
    """返回 ``install`` / ``tk`` / ``skip``。``ask`` 用来注入假的输入，方便测试。"""
    argv = list(sys.argv[1:] if argv is None else argv)
    env = os.environ if env is None else env
    if has_pyside is None:
        has_pyside = pyside_available()
    if has_pyside:
        return "skip"
    if wants_skip(argv, env):
        return "skip"
    ask = ask or (lambda prompt: input(prompt))
    for _ in range(max(1, attempts)):
        answer = parse_answer(ask(PROMPT_TEXT))
        if answer == "install":
            return "install"
        if answer == "tk":
            return "tk"
        print("看不懂这个回答，请输入 Y（现在安装）或 N（先用旧界面）。")
    return "tk"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--ask" not in argv:
        # 手动运行时的自述：告诉用户这个模块干嘛的，不弹交互
        print(APP_BANNER)
        print(f"PySide6 是否可用：{'是' if pyside_available() else '否'}")
        print(f"下载体积：约 {PYSIDE_DOWNLOAD_MB:.0f} MB；装完占用：约 {PYSIDE_INSTALLED_MB} MB")
        return 0 if pyside_available() else EXIT_SKIP
    choice = decide(argv=[item for item in argv if item != "--ask"])
    if choice == "install":
        print("好的，开始安装界面依赖……")
        return EXIT_INSTALL
    if choice == "tk":
        print("先用旧 Tk 界面启动。以后想用新界面：双击「安装界面依赖.bat」，再双击 run.bat。")
        return EXIT_USE_TK
    return EXIT_SKIP


APP_BANNER = "Qingyao 界面依赖助手：判断 PySide6 是否可用、要不要询问安装。"

if __name__ == "__main__":
    raise SystemExit(main())
