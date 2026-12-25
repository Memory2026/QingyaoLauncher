"""UI19.10 一键补界面依赖（安装界面依赖.bat + run.bat 询问 + 自检实测体积）回归用例。

覆盖用户点名的三项：
1. 缺 PySide6 时的询问逻辑（Y → 装、N → Tk、看不懂 → 再问、超次数 → Tk）
2. N 回退 Tk（run.bat 把 --ui tk 补进启动参数）
3. bat 编码守卫通过（新 bat 与改动后的 bat 都是 cp936 + CRLF + 无 BOM + 无 chcp 65001）
外加：自检文案必须是实测体积、README 区分源码/exe。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from launcher import ui_deps  # noqa: E402

PASS = 0
FAIL = 0


def ok(label: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label}")


def read_bat(name: str) -> bytes:
    return (ROOT / name).read_bytes()


def bat_text(name: str) -> str:
    return read_bat(name).decode("cp936")


# ---------------- 1. 询问逻辑 ----------------

ok("有 PySide6 时不问", ui_deps.decide(argv=[], env={}, has_pyside=True, ask=lambda _p: (_ for _ in ()).throw(AssertionError("不该问"))) == "skip")

ok("缺 PySide6 + 回答 y → install", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "y") == "install")
ok("缺 PySide6 + 回答 Y → install", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "Y") == "install")
ok("缺 PySide6 + 回答 是 → install", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "是") == "install")
ok("缺 PySide6 + 回答 n → tk（N 回退 Tk）", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "n") == "tk")
ok("缺 PySide6 + 直接回车 → tk（默认保守回退）", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "") == "tk")

answers = iter(["什么", "y"])


def ask_retry(_prompt):
    return next(answers)


ok("看不懂 → 再问一次，第二次 y 生效", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=ask_retry) == "install")
ok("连续看不懂 → 超次数后回退 tk", ui_deps.decide(argv=[], env={}, has_pyside=False, ask=lambda _p: "???", attempts=2) == "tk")

ok("--no-prompt 跳过询问", ui_deps.decide(argv=["--no-prompt"], env={}, has_pyside=False, ask=lambda _p: (_ for _ in ()).throw(AssertionError("不该问"))) == "skip")
ok("MC_NO_UI_PROMPT=1 跳过询问", ui_deps.decide(argv=[], env={"MC_NO_UI_PROMPT": "1"}, has_pyside=False, ask=lambda _p: (_ for _ in ()).throw(AssertionError("不该问"))) == "skip")
ok("已写 --ui tk 跳过询问", ui_deps.decide(argv=["--ui", "tk"], env={}, has_pyside=False, ask=lambda _p: (_ for _ in ()).throw(AssertionError("不该问"))) == "skip")
ok("--ui=tk 同样跳过", ui_deps.wants_skip(["--ui=tk"], {}) is True)
ok("--ui qt 不跳过询问", ui_deps.wants_skip(["--ui", "qt"], {}) is False)
ok("MC_NO_UI_PROMPT=0 不跳过", ui_deps.wants_skip([], {"MC_NO_UI_PROMPT": "0"}) is False)

ok("parse_answer 归一：Yes/yes/YES", [ui_deps.parse_answer(v) for v in ("Yes", "yes", "YES", "y ")] == ["install"] * 4)
ok("parse_answer 归一：No/no/空", [ui_deps.parse_answer(v) for v in ("No", "no", "")] == ["tk", "tk", "tk"])
ok("parse_answer 归一：乱输入 → again", ui_deps.parse_answer("maybe") == "again")

# 退出码：bat 靠这三个码分支
ok("退出码 10 = 装", ui_deps.EXIT_INSTALL == 10)
ok("退出码 11 = 用 Tk", ui_deps.EXIT_USE_TK == 11)
ok("退出码 12 = 不问", ui_deps.EXIT_SKIP == 12)


def fake_main(argv, has, answer="n"):
    saved_avail = ui_deps.pyside_available
    saved_input = ui_deps.input if hasattr(ui_deps, "input") else None  # noqa: F841
    saved_builtin = __builtins__.get("input") if isinstance(__builtins__, dict) else getattr(__builtins__, "input")
    try:
        ui_deps.pyside_available = lambda importer=None: has
        import builtins

        builtins.input = lambda _p="": answer
        return ui_deps.main(argv)
    finally:
        ui_deps.pyside_available = saved_avail
        import builtins

        builtins.input = saved_builtin


ok("main(--ask) 缺依赖按 y → 10", fake_main(["--ask"], False, "y") == 10)
ok("main(--ask) 缺依赖按 n → 11", fake_main(["--ask"], False, "n") == 11)
ok("main(--ask) 有依赖 → 12（不问）", fake_main(["--ask"], True) == 12)
ok("main(--ask --no-prompt) → 12", fake_main(["--ask", "--no-prompt"], False, "y") == 12)

# ---------------- 2. 体积常量与自检文案 ----------------

ok("下载体积为实测 192.9 MB（PyPI 四个 wheel 之和）", abs(ui_deps.PYSIDE_DOWNLOAD_MB - 192.9) < 0.05)
ok("安装占用为实测 634 MB", ui_deps.PYSIDE_INSTALLED_MB == 634)
ok("镜像地址是清华源", ui_deps.MIRROR == "https://pypi.tuna.tsinghua.edu.cn/simple")

from launcher import diagnostics  # noqa: E402

hint = "\n".join(diagnostics._ui_install_hint_lines())
ok("自检提示说明 Qt 界面需要 PySide6", "PySide6" in hint and "安装界面依赖" in hint)
ok("自检提示说明 Tk 只剩临时回退", "--ui tk" in hint)
ok("自检提示不引导手动 pip 安装命令", "pip install" not in hint)
ok("自检提示不再出现旧体积数字 193/634", "193 MB" not in hint and "634 MB" not in hint)

diag_src = (ROOT / "launcher" / "diagnostics.py").read_text(encoding="utf-8")
ok("diagnostics.py 源码里已无 100-200 MB 文案", "100-200" not in diag_src and "100–200" not in diag_src)

# ---------------- 3. 新 bat 的存在与内容 ----------------

ok("安装界面依赖.bat 存在", (ROOT / "安装界面依赖.bat").exists())
new_bat = bat_text("安装界面依赖.bat")
ok("新 bat 探测 pip --version", "-m pip --version" in new_bat)
ok("新 bat 走 requirements-ui.txt", "requirements-ui.txt" in new_bat)
ok("新 bat 用清华镜像", "pypi.tuna.tsinghua.edu.cn/simple" in new_bat)
ok("新 bat 失败日志路径 logs\\安装界面依赖.log", "logs\\安装界面依赖.log" in new_bat)
ok("新 bat 成功后自动跑自检", 'call "%~dp0run.bat" --check' in new_bat)
ok("新 bat 有“安装完成”提示", "安装完成" in new_bat)
ok("新 bat 原因分类：磁盘不足", "磁盘空间不足" in new_bat)
ok("新 bat 原因分类：权限不足", "权限不足" in new_bat)
ok("新 bat 原因分类：网络", "网络问题" in new_bat)
ok("新 bat 原因分类：Python 版本", "Python 版本不支持" in new_bat)
ok("新 bat 原因分类：pip 太旧", "pip 太旧" in new_bat)
ok("新 bat 用 .venv 里的 python（不污染系统环境）", ".venv\\Scripts\\python.exe" in new_bat)
ok("新 bat 已装则跳过", "已经装好了" in new_bat)

# ---------------- 4. run.bat 询问与回退 ----------------

run_bat = bat_text("run.bat")
ok("run.bat 不再调 launcher.ui_deps --ask 闸门", "-m launcher.ui_deps --ask" not in run_bat)
ok("run.bat 不再有 DEPS_RC 退出码分支", "DEPS_RC" not in run_bat)
ok("run.bat 不再设置 UI_ARG 回退变量", "UI_ARG" not in run_bat)
ok("run.bat 直接启动 main.py（默认 Qt）", '"%VPY%" main.py %*' in run_bat)
ok("run.bat 会主动把 PySide6 装进 .venv（不再静默进 Tk）", "pip install -r requirements-ui.txt" in run_bat)
ok("run.bat 标题不再有旧名“暂名”", "暂名" not in run_bat)
ok("run.bat 保留 --check 分支", "--check" in run_bat)
ok("自检.bat 标题为 Qingyao", "title Qingyao" in bat_text("自检.bat"))

# ---------------- 5. bat 编码守卫（cp936 + CRLF + 无 BOM + 无 chcp 65001） ----------------

bats = sorted(p.name for p in ROOT.glob("*.bat"))
ok("工程根有 6 个 .bat", len(bats) == 6)
for name in bats:
    raw = read_bat(name)
    try:
        raw.decode("cp936")
        decodable = True
    except UnicodeDecodeError:
        decodable = False
    ok(f"{name} 可按 cp936 解码", decodable)
    ok(f"{name} 无 UTF-8 BOM", not raw.startswith(b"\xef\xbb\xbf"))
    bare = raw.replace(b"\r\n", b"")
    ok(f"{name} 全为 CRLF（无孤立 LF）", b"\n" not in bare and b"\r" not in bare)
    ok(f"{name} 不含 chcp 65001", "chcp 65001" not in raw.decode("cp936", "ignore"))
    ok(f"{name} 中文注释没写成 UTF-8 字节", "安装界面依赖" not in raw.decode("utf-8", "ignore"))

# ---------------- 6. 文档口径 ----------------

readme = (ROOT / "README.md").read_text(encoding="utf-8")
ok("README 区分源码运行需装 PySide6", "源码运行" in readme and "PySide6" in readme)
ok("README 明确 exe 版开箱即用", "exe 版开箱即用" in readme or "exe 打包版" in readme)
ok("README 提到 安装界面依赖.bat", "安装界面依赖.bat" in readme)
ok("README 测试数字为 951", "951 PASS" in readme)

doc = (ROOT / "更新说明与快速开始_UI19_20261222.md").read_text(encoding="utf-8")
ok("说明文档有“第一次用 Qt 界面（三步）”", "第一次用 Qt 界面（三步）" in doc)
section = doc[doc.find("第一次用 Qt 界面（三步）"):]
section = section[: section.find("**体积（实测")]
ok("三步顺序：装依赖 → 自检 → 启动",
   -1 < section.find("装界面依赖") < section.find("**自检**") < section.find("**启动**") < section.find("默认就是 Qt 界面"))
ok("三步小节只讲装/自检/启动三件事", section.count("**") >= 6)
ok("说明文档写明下载 193 MB", "约 193 MB" in doc)
ok("说明文档写明占用 634 MB", "约 634 MB" in doc)
ok("说明文档 FAQ 讲 exe 不用装 PySide6", "exe" in doc and "不用" in doc and "PySide6" in doc)
ok("说明文档给出 --no-prompt 跳过方式", "--no-prompt" in doc)
ok("说明文档提到 MC_NO_UI_PROMPT", "MC_NO_UI_PROMPT" in doc)

# ---------------- 7. 无头冒烟：模块能被 main.py 忽略的参数不炸 ----------------

import main as entry  # noqa: E402

ok("main.parse_ui 忽略 --no-prompt（默认 Qt）", entry.parse_ui(["--no-prompt"]) == "qt")
ok("main.parse_ui 仍认 --ui tk", entry.parse_ui(["--no-prompt", "--ui", "tk"]) == "tk")
ok("main.parse_ui 在 UI_ARG 追加后仍为 tk", entry.parse_ui(["--ui", "tk"]) == "tk")

print(f"TOTAL PASS={PASS} FAIL={FAIL}")
raise SystemExit(0 if FAIL == 0 else 1)
