"""UI19.2 交付验收测试（冻结期：只验 bug，不加功能）。

对应交付验收清单 8 条，能在 Linux 无头环境自动验的都自动验；
Windows 实机才能验的（双击 .bat、真实窗口观感）在这里只做“脚本/参数/编码”层面的断言，
并在输出里明确标注为“需实机确认”，不冒充通过。

跑：QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_2_bat_encoding.py
"""
import glob
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


from tools import bat_guard  # noqa: E402

# ---------------------------------------------------------------- 验收 3：.bat 编码/换行
bat_files = bat_guard.iter_bat_files(ROOT)
check(len(bat_files) >= 5, f"工程内 .bat 数量 {len(bat_files)}（run/自检/安装可选依赖/build_exe/build_installer）")
names = {os.path.basename(p) for p in bat_files}
for expected in ("run.bat", "自检.bat", "安装可选依赖.bat", "build_exe.bat", "build_installer.bat"):
    check(expected in names, f"找到脚本 {expected}")

for path in bat_files:
    name = os.path.basename(path)
    raw = open(path, "rb").read()
    crlf = raw.count(b"\r\n")
    bare_lf = raw.count(b"\n") - crlf
    check(bare_lf == 0, f"{name}：无裸 LF（CRLF×{crlf}）")
    check(not raw.startswith(b"\xef\xbb\xbf"), f"{name}：无 UTF-8 BOM")
    try:
        text = raw.decode("cp936")
        ok_decode = True
    except UnicodeDecodeError as exc:
        ok_decode = False
        text = ""
        print("   解码错误：", exc)
    check(ok_decode, f"{name}：可按 cp936/GBK 解码")
    check("chcp 65001" not in text.lower(), f"{name}：无 chcp 65001")
    check(text.startswith("@echo off"), f"{name}：首行是 @echo off")
    check(not any(q in text for q in ("\u201c", "\u201d", "\u2018", "\u2019")),
          f"{name}：无全角引号")
    check("✓" not in text and "✅" not in text, f"{name}：无 emoji/对勾符号")

issues = bat_guard.check_tree(ROOT)[1]
check(not issues, f"bat_guard 汇总校验通过（问题 {len(issues)} 条）")

# 守卫本身要能抓坏文件：UTF-8+LF+chcp 65001 必须报错
bad = "@echo off\nchcp 65001 >nul\necho 中文\n".encode("utf-8")
bad_issues = bat_guard.check_bytes(bad, "坏样本.bat")
check(any("裸 LF" in row for row in bad_issues), "坏样本：能检出裸 LF")
check(any("chcp 65001" in row for row in bad_issues), "坏样本：能检出 chcp 65001")
check(any("BOM" in row for row in bat_guard.check_bytes(b"\xef\xbb\xbf" + bad, "bom.bat")),
      "坏样本：能检出 UTF-8 BOM")
utf8_rows = bat_guard.check_bytes("@echo off\r\necho 测试\r\n".encode("utf-8"), "utf8.bat")
check(any("UTF-8 编码" in row for row in utf8_rows),
      f"坏样本：能检出 UTF-8 中文（原始行：{utf8_rows[:1]}）")

# 打包脚本必须因坏脚本而中止
from tools import build_zip  # noqa: E402

tmp_root = tempfile.mkdtemp(prefix="mc_bad_")
os.makedirs(os.path.join(tmp_root, "pkg"), exist_ok=True)
with open(os.path.join(tmp_root, "pkg", "bad.bat"), "wb") as handle:
    handle.write(b"@echo off\nchcp 65001 >nul\n")
aborted = False
try:
    build_zip.build(os.path.join(tmp_root, "pkg"), os.path.join(tmp_root, "out.zip"))
except SystemExit as exc:
    aborted = "编码校验未通过" in str(exc)
check(aborted, "build_zip：遇到坏 .bat 直接中止打包")

# ---------------------------------------------------------------- 验收 4/8：自检与回退
env_broken = dict(os.environ)
env_broken["QT_QPA_PLATFORM"] = "xcb"  # 本机缺 xcb-cursor，正好模拟“Qt 插件损坏”
proc = subprocess.run([sys.executable, "main.py", "--check"], cwd=ROOT, env=env_broken,
                      capture_output=True, text=True, timeout=240)
out = proc.stdout
check(proc.returncode == 0, f"Qt 插件损坏时 --check 返回 0（实际 {proc.returncode}）")
check("【UI19 Qt 环境】" in out, "报告含【UI19 Qt 环境】段")
check(("平台插件初始化失败" in out) or ("Qt 界面状态：可用" in out),
      "Qt 段给出明确状态（失败原因 或 可用）")
check("报告已保存到" in out, "结束时打印报告路径")
report = os.path.join(ROOT, "logs", "自检报告.txt")
check(os.path.isfile(report), f"报告已落盘：{report}")
if os.path.isfile(report):
    saved = open(report, encoding="utf-8-sig").read()
    check(saved.count("【UI19 Qt 环境】") == 1, "落盘报告 Qt 段唯一")
    check(len(saved) > 1500, f"落盘报告完整（{len(saved)} 字符）")
    check("run.bat --ui tk" in saved or "Qt 界面状态：可用" in saved, "报告给出回退/可用结论")

# 缺 PySide6：模块级 ImportError → 中文提示 + pip 指引 + 回退 Tk
import main as entry  # noqa: E402
import launcher.ui_qt as ui_qt_pkg  # noqa: E402
import launcher.gui as gui_mod  # noqa: E402

_orig_import = ui_qt_pkg.preflight
_orig_gui = gui_mod.run_gui
calls = {}
ui_qt_pkg.preflight = lambda timeout=20: (_ for _ in ()).throw(ImportError("No module named 'PySide6'"))
gui_mod.run_gui = lambda *a, **k: calls.setdefault("tk", True)
old_argv, old_stdout = sys.argv[:], sys.stdout
sys.argv = ["main.py", "--ui", "qt"]  # 显式 Qt 路径：缺依赖时应回退 Tk
import io  # noqa: E402

buf = io.StringIO()
sys.stdout = buf
try:
    rc = entry.main()
finally:
    sys.stdout = old_stdout
    sys.argv = old_argv
    ui_qt_pkg.preflight = _orig_import
    gui_mod.run_gui = _orig_gui
out = buf.getvalue()
check(rc == 0 and calls.get("tk"), "缺 PySide6 → 自动回退 Tk 且正常退出")
check("已自动回退到旧 Tk 界面" in out, "缺 PySide6 有中文提示")
check("requirements-ui.txt" in out, "缺 PySide6 给出 pip 安装命令")

# ---------------------------------------------------------------- 验收 5：--ui tk 透传
check(entry.parse_ui(["--ui", "tk"]) == "tk", "parse_ui(--ui tk) == tk")
check(entry.parse_ui([]) == "qt", "无参数默认 qt（r8.1 起 Qt 是主线）")
run_bat = open(os.path.join(ROOT, "run.bat"), "rb").read().decode("cp936")
check("main.py %*" in run_bat, "run.bat 正常启动透传 %*（默认 Qt，--ui tk 临时回退）")
# Tk 回退版：run.bat 不再有 PySide6 询问闸门，也不擅自 pip 安装
check("ui_deps_gate" not in run_bat, "run.bat 不再走 UI 依赖闸门 :ui_deps_gate")
check("launcher.ui_deps --ask" not in run_bat, "run.bat 不再用 ui_deps --ask 询问 Y/N")
check("pip install -r requirements-ui.txt" in run_bat, "run.bat 启动链路会自动装 PySide6（不再静默进 Tk）")

# ---------------------------------------------------------------- 验收 2：自检脚本会停住
self_bat = open(os.path.join(ROOT, "自检.bat"), "rb").read().decode("cp936")
check("pause" in self_bat, "自检.bat 有 pause（窗口停住）")
check("自检报告.txt" in self_bat, "自检.bat 打印报告路径")
check("MC_CHECK_NO_PAUSE" in self_bat and "MC_CHECK_NO_PAUSE" in run_bat,
      "自检.bat 与 run.bat 只 pause 一次")
check(run_bat.index("--check") < run_bat.index("pip install -r requirements.txt"),
      "run.bat 自检分支在装依赖之前")

# ---------------------------------------------------------------- 验收 6：根目录只有一份说明
root_docs = sorted(
    name for name in os.listdir(ROOT)
    if name.lower().endswith((".md", ".txt")) and name != "requirements-optional.txt"
    and not name.startswith("requirements")
)
check(root_docs == ["NOTICE_素材来源_UI18.md", "README.md", "更新说明与快速开始_UI19_20261222.md"],
      f"根目录说明文件只有 3 个（README/NOTICE/唯一当前说明）：{root_docs}")
hist = glob.glob(os.path.join(ROOT, "docs", "历史说明", "*"))
check(len(hist) >= 16, f"docs/历史说明/ 保留 {len(hist)} 份历史文件")
check(not glob.glob(os.path.join(ROOT, "快速开始_*")), "根目录无 快速开始_* 残留")

# ---------------------------------------------------------------- 验收 7：切页一致（Qt 离屏已覆盖，Tk 实窗需实机）
qt_test = subprocess.run([sys.executable, "tests/test_ui19_qt_stage1.py"], cwd=ROOT,
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, timeout=180)
check("FAIL" not in qt_test.stdout and qt_test.returncode == 0,
      "Qt 离屏：四页切换/切回同实例/控件数与尺寸一致 全部 PASS")
tk_render = subprocess.run([sys.executable, "tests/test_ui18_5_render_and_switchback.py"], cwd=ROOT,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                           capture_output=True, text=True, timeout=180)
check("FAIL" not in tk_render.stdout and tk_render.returncode == 0,
      "Tk 渲染管线：脏标记/合并帧/切回 light 刷新 全部 PASS")
print("NOTE - 真实 Tk 窗口「切页一致性」日志需 Windows 实机（云端 Xvfb 会 XCB 中断）")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
