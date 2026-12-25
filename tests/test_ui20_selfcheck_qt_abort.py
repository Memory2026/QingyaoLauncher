"""UI20：自检不再被 Qt abort 打死 + Qt 启动失败自动回退 Tk。

本轮针对用户反馈“自检打不开”：
* 根因：``diagnostics.qt_environment_report()`` 在主进程里 ``QGuiApplication([])``，
  平台插件初始化失败时 Qt 走 qFatal()/abort()，``except Exception`` 抓不住，自检被整段杀掉。
* 修法：Qt 采集搬到子进程（``probe_qt_platform``），主进程只读 stdout/退出码；
  ``main.py --check`` 无论哪段失败都写 ``logs/自检报告.txt`` 并返回 0；
  ``main.py`` 启动 Qt 前先跑同样的子进程预检，失败自动回退 Tk。

全部无头运行（QT_QPA_PLATFORM=offscreen），不弹真实窗口。
"""
import inspect
import io
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


from launcher import diagnostics  # noqa: E402
import main as entry  # noqa: E402


class _FakeProc:
    def __init__(self, returncode: int, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _patched_run(fake):
    def _run(*args, **kwargs):
        return fake

    return _run


ABORT_STDERR = """qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin.
qt.qpa.plugin: Could not load the Qt platform plugin "xcb" in "" even though it was found.
This application failed to start because no Qt platform plugin could be initialized. Reinstalling the application may fix this problem.

Available platform plugins are: eglfs, linuxfb, minimal, offscreen, xcb.
"""

# ---------------------------------------------------------------- 1. 主进程不得构造 QGuiApplication
src = (inspect.getsource(diagnostics.qt_environment_report)
       + inspect.getsource(diagnostics._qt_environment_report_body))
check("QGuiApplication(" not in src, "qt_environment_report 源码不含 QGuiApplication( 构造")
check("probe_qt_platform" in src, "qt_environment_report 改走子进程 probe_qt_platform")
check("QGuiApplication" in diagnostics.QT_PROBE_CODE, "探测代码里才有 QGuiApplication（子进程内）")
real_probe = diagnostics.probe_qt_platform(force_offscreen=True, timeout=30)
check(real_probe["state"] in ("ok", "broken", "missing"),
      f"真实子进程探测可调用（state={real_probe['state']}，退出码 {real_probe['returncode']}）")

# ---------------------------------------------------------------- 2. 子进程 abort（rc=134）仍出完整报告
_orig_run = subprocess.run
subprocess.run = _patched_run(_FakeProc(134, "", ABORT_STDERR))
try:
    broken = diagnostics.probe_qt_platform(force_offscreen=True)
    check(broken["state"] == "broken", "rc=134 → state=broken")
    check("平台插件初始化失败" in broken["reason"], f"reason 含原因：{broken['reason'][:40]}")
    check(broken["returncode"] == 134, "退出码原样带回父进程")
    check("xcb-cursor0" in broken["stderr_tail"], "stderr 末尾几行被保留")
    text = diagnostics.qt_environment_report()
    check("【UI19 Qt 环境】" in text, "报告段标题存在")
    check("已安装，平台插件初始化失败" in text or "已安装但平台插件初始化失败" in text
          or "平台插件初始化失败" in text, "报告写明「已安装但平台插件失败」态")
    check("失败原因" in text or "探测：" in text, "报告给出失败原因行")
    check("run.bat --ui tk" in text, "报告提示可用 --ui tk 回退")
    check("xcb-cursor0" in text, "报告内嵌 Qt 原始报错")
finally:
    subprocess.run = _orig_run

# ---------------------------------------------------------------- 3. 未安装 / 可用 两态
subprocess.run = _patched_run(_FakeProc(
    3, diagnostics.QT_PROBE_MARKER + '{"ok": false, "stage": "import", "error": "ModuleNotFoundError: PySide6"}', ""))
try:
    miss = diagnostics.probe_qt_platform(force_offscreen=True)
    check(miss["state"] == "missing", f"导入失败 → state=missing（{miss['reason'][:30]}）")
    text = diagnostics.qt_environment_report()
    check("未安装" in text and "requirements-ui.txt" in text, "缺 PySide6 报告给安装命令")
finally:
    subprocess.run = _orig_run

OK_PAYLOAD = diagnostics.QT_PROBE_MARKER + (
    '{"ok": true, "pyside": "6.8.1", "qt": "6.8.1", "platform": "offscreen",'
    ' "screen": "1920x1080", "dpi": 96.0, "ratio": 1.0, "physical_dpi": 100.0}'
)
subprocess.run = _patched_run(_FakeProc(0, OK_PAYLOAD, ""))
try:
    ok = diagnostics.probe_qt_platform(force_offscreen=True)
    check(ok["state"] == "ok", "rc=0 + ok 载荷 → state=ok")
    check(ok.get("platform") == "offscreen", "平台插件名被解析")
    check(abs(float(ok.get("dpi", 0)) - 96.0) < 1e-6, "DPI 被解析")
    text = diagnostics.qt_environment_report()
    check("Qt 界面状态：可用" in text, "可用态报告明确写「可用」")
    check("offscreen 探测：退出码 0" in text, "报告带探测退出码")
finally:
    subprocess.run = _orig_run

# ---------------------------------------------------------------- 4. 探测子进程自身异常/超时也不能炸
subprocess.run = lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("qt", 15))
try:
    t = diagnostics.probe_qt_platform(force_offscreen=True, timeout=1)
    check(t["state"] == "broken" and "超时" in t["reason"], f"超时 → broken 且说明超时：{t['reason'][:20]}")
finally:
    subprocess.run = _orig_run
subprocess.run = lambda *a, **k: (_ for _ in ()).throw(OSError("spawn denied"))
try:
    t2 = diagnostics.probe_qt_platform(force_offscreen=True)
    check(t2["state"] == "broken" and "无法启动" in t2["reason"], "子进程起不来 → broken 而非抛异常")
finally:
    subprocess.run = _orig_run

# ---------------------------------------------------------------- 5. --check 全流程退出码 0 + 落盘
_orig_qt_report = diagnostics.qt_environment_report


def _boom() -> str:
    raise SystemExit(134)


diagnostics.qt_environment_report = _boom
old_argv = sys.argv[:]
sys.argv = ["main.py", "--check"]
buf = io.StringIO()
old_stdout = sys.stdout
sys.stdout = buf
try:
    rc = entry.run_check()
finally:
    sys.stdout = old_stdout
    sys.argv = old_argv
    diagnostics.qt_environment_report = _orig_qt_report
out = buf.getvalue()
check(rc == 0, f"自检段落抛 SystemExit 时 run_check 仍返回 0（实际 {rc}）")
path = entry.report_path()
check(os.path.isfile(path), f"报告已落盘：{path}")
saved = open(path, encoding="utf-8-sig").read() if os.path.isfile(path) else ""
check("报告已保存到" in out, "控制台打印「报告已保存到」")
check("Qt 环境" in saved and "采集失败" in saved, "落盘报告含 Qt 段失败说明（不会半截中断）")
check(saved.count("【UI19 Qt 环境】") <= 1, "落盘报告 Qt 段不重复")

# ---------------------------------------------------------------- 6. Qt 启动失败自动回退 Tk
import launcher.ui_qt as ui_qt_pkg  # noqa: E402
import launcher.gui as gui_mod  # noqa: E402

calls = {}
_orig_preflight = ui_qt_pkg.preflight
_orig_run_gui = gui_mod.run_gui
ui_qt_pkg.preflight = lambda timeout=20: (False, "Qt 平台插件初始化失败（abort）")
gui_mod.run_gui = lambda *a, **k: calls.setdefault("tk", True)
old_argv = sys.argv[:]
sys.argv = ["main.py", "--ui", "qt"]
buf = io.StringIO()
old_stdout = sys.stdout
sys.stdout = buf
try:
    rc = entry.main()
finally:
    sys.stdout = old_stdout
    sys.argv = old_argv
    ui_qt_pkg.preflight = _orig_preflight
    gui_mod.run_gui = _orig_run_gui
out = buf.getvalue()
check(rc == 0 and calls.get("tk"), "--ui qt 预检失败时自动回退 Tk 并正常返回")
check("已自动回退到旧 Tk 界面" in out and "abort" in out, "回退时打印中文原因")
check("requirements-ui.txt" in out, "回退提示里给出修复命令")

_orig_preflight = ui_qt_pkg.preflight
_orig_qt_run = ui_qt_pkg.run
ui_qt_pkg.preflight = lambda timeout=20: (True, "ok")
ui_qt_pkg.run = lambda cfg=None: 4
calls.clear()
gui_mod.run_gui = lambda *a, **k: calls.setdefault("tk", True)
old_argv = sys.argv[:]
sys.argv = ["main.py"]
buf = io.StringIO()
old_stdout = sys.stdout
sys.stdout = buf
try:
    rc = entry.main()
finally:
    sys.stdout = old_stdout
    sys.argv = old_argv
    ui_qt_pkg.preflight = _orig_preflight
    ui_qt_pkg.run = _orig_qt_run
    gui_mod.run_gui = _orig_run_gui
check(calls.get("tk"), "QApplication 创建失败（返回码 4）也回退 Tk")

# ---------------------------------------------------------------- 7. bat 脚本行为
run_bat = open(os.path.join(ROOT, "run.bat"), encoding="cp936").read()
self_bat = open(os.path.join(ROOT, "自检.bat"), encoding="cp936").read()
check("--check" in run_bat and "自检报告.txt" in run_bat, "run.bat 自检分支打印报告路径")
check(run_bat.index("--check") < run_bat.index("pip install -r requirements.txt"),
      "run.bat 自检分支在装依赖之前（不会先下 PySide6）")
check("main.py %*" in run_bat, "run.bat 正常启动透传参数（--ui tk 可用）")
check("pause" in run_bat, "run.bat 有 pause，窗口不闪退")
check("MC_CHECK_NO_PAUSE" in run_bat and "MC_CHECK_NO_PAUSE" in self_bat,
      "自检.bat 与 run.bat 共用一个 pause 控制，不会连按两次")
check("pause" in self_bat and "自检报告.txt" in self_bat, "自检.bat 自己也会 pause 并给报告路径")
check("Qt" in self_bat and "默认 Tk" not in self_bat,
      "自检.bat 说明本版只有 Qt 一套界面（r9 起没有默认 Tk）")

build_bat = open(os.path.join(ROOT, "build_exe.bat"), encoding="cp936").read()
spec_src = open(os.path.join(ROOT, "mc_offline_launcher.spec"), encoding="utf-8").read()
check("qwindows.dll" in build_bat and "_internal" in build_bat,
      "build_exe.bat 打包后校验 qwindows.dll 是否收集")
check("requirements-ui.txt" in build_bat, "build_exe.bat 提示装 PySide6 再打包")
check("qwindows.dll" in spec_src, "spec 注释写明 Qt 插件校验点")

doc = open(os.path.join(ROOT, "更新说明与快速开始_UI19_20261222.md"), encoding="utf-8").read()
check("自检修补" in doc and "abort" in doc.lower(), "当前唯一说明文档含自检修补与 abort 根因")
check("logs/自检报告.txt" in doc or "logs\\自检报告.txt" in doc, "文档写明报告落盘路径")
heads = [line for line in doc.splitlines() if line.startswith("## ")]
check(len(heads) == len(set(heads)), "说明文档章节标题无重号/重名")
check(sum(1 for line in heads if "验收清单" in line) == 1, "说明文档含唯一一份交付验收清单")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
