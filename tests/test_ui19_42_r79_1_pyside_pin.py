# -*- coding: utf-8 -*-
"""UI19.42 r7.9.1：Qt 依赖版本链条热修（Python 3.14 装不上 PySide6 6.8.1）。

用户实机报错（Windows + Python 3.14.10）：
    ERROR: Could not find a version that satisfies the requirement PySide6==6.8.1
           (from versions: 6.10.1, ..., 6.12.1)
    ERROR: No matching distribution found for PySide6==6.8.1

根因不是网络：6.8.x 的元数据是 Requires-Python >=3.8,<3.14，3.14 上无 wheel。
本测试断言修完后的四件事：

A  requirements-ui.txt：不再锁 6.8.1，改成 ==6.12.1（用户 Windows+Py3.14 实机验证的版本）；
B  launcher/ui_deps.py：版本解析/区间判定正确；取版本号不依赖 ``PySide6.__version__``
   （6.12 起该属性已被移除）；
C  安装界面依赖.bat：区分「版本不匹配」与「网络失败」（版本分支必须在网络分支之前，
   且网络分支不再含 Could not find a version），装完打印版本号，Python 3.15+ 提前拦；
D  自检 Qt 段：打印版本号 + 区间判定 + 「Qt 是可选增强、三页仍是占位页」的如实标注；
E  真机（若本环境装了 PySide6）：import 通过、版本落在可用区间、``__version__`` 缺失也不崩。
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import ui_deps  # noqa: E402

PASS = 0
FAIL = 0


def check(cond: bool, message: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


def read_text(rel: str) -> str:
    return io.open(os.path.join(ROOT, rel), encoding="utf-8").read()


def read_gbk(rel: str) -> bytes:
    return io.open(os.path.join(ROOT, rel), "rb").read()


# ================= A. requirements-ui.txt =================
req = read_text("requirements-ui.txt")
req_text = req
req_lines = [ln.strip() for ln in req.splitlines() if ln.strip() and not ln.strip().startswith("#")]
check(not any("6.8.1" in ln for ln in req_lines),
      "requirements-ui.txt 的有效依赖行里不再锁 6.8.1（注释里保留历史说明是为了说清根因）")
check(any(ln.replace(" ", "") == "PySide6==6.12.1" for ln in req_lines),
      f"依赖行钉死 PySide6==6.12.1（实际：{req_lines}）")
check(ui_deps.PYSIDE_PINNED_VERSION == "6.12.1",
      f"代码里的锁定版本常量 = {ui_deps.PYSIDE_PINNED_VERSION}")
check("6.12.1" in req_text and "3.14.10" in req_text,
      "requirements 注释里带实机依据（6.12.1 + Python 3.14.10）")
check("Successfully installed PySide6-6.12.1" in req_text,
      "requirements 注释里带实机 pip 成功输出")
check("3.14" in req and "Requires-Python" in req,
      "注释里写清 6.8.x 的 Requires-Python <3.14 与「跟网络无关」")
check(len(req_lines) == 1, "依赖文件只有一条有效依赖行，没有残留第二条 PySide6")


check(ui_deps.PYSIDE_MIN_VERSION == "6.11.3", f"代码里的下限 = {ui_deps.PYSIDE_MIN_VERSION}")
check(ui_deps.PYSIDE_MAX_EXCLUSIVE == "6.13", f"代码里的上限（不含）= {ui_deps.PYSIDE_MAX_EXCLUSIVE}")
check(f"=={ui_deps.PYSIDE_PINNED_VERSION}" in req_items
      if (req_items := req.replace(" ", "")) else False,
      "依赖锁定版本与 ui_deps 常量一致（同一处口径）")

# ================= B. 版本解析与区间判定 =================
cases = {
    "6.8.1": "too_old",
    "6.10.3": "too_old",
    "6.11.3": "ok",
    "6.11.3.dev0": "ok",
    "6.12.1": "ok",
    "6.12.1rc1": "ok",
    "6.13.0": "too_new",
    "7.0": "too_new",
    "": "unknown",
    "abc": "unknown",
}
for version, expect in cases.items():
    got = ui_deps.pyside_version_support(version)
    check(got == expect, f"pyside_version_support({version or '空'}) = {got}（期望 {expect}）")

check(ui_deps.parse_version("6.12.1") == (6, 12, 1), "parse_version('6.12.1') = (6,12,1)")
check("太旧" in ui_deps.pyside_version_hint("6.8.1"), "6.8.1 的提示语明确说「太旧，请升级」")
check("可用" in ui_deps.pyside_version_hint("6.12.1"), "6.12.1 的提示语说「可用」")
check("与锁定版本一致" in ui_deps.pyside_version_hint("6.12.1"), "6.12.1 命中锁定版本提示")

# 关键回归：6.12 起 PySide6 没有 __version__，取版本号不能靠它
ui_deps_src = read_text("launcher/ui_deps.py")
installed_fn = ui_deps_src[ui_deps_src.index("def installed_pyside_version("):]
installed_fn = installed_fn[:installed_fn.index("\ndef ", 10)] if "\ndef " in installed_fn[10:] else installed_fn
check('_meta_version("PySide6")' in installed_fn,
      "installed_pyside_version() 首选 importlib.metadata.version('PySide6')")
check("QtCore.qVersion()" in installed_fn,
      "installed_pyside_version() 有多级兜底（最后回退 QtCore.qVersion）")
check("6.12" in installed_fn and "__version__" in installed_fn,
      "函数注释写清「6.12 起 __version__ 被移除」这个坑")

# 模拟「元数据不可用 + 无 __version__」：必须仍能返回版本（走 qVersion）而不是抛异常
import importlib.metadata as _md  # noqa: E402

_orig_version = _md.version


def _boom(name):
    raise _md.PackageNotFoundError(name)


_md.version = _boom
try:
    fallback = ui_deps.installed_pyside_version()
finally:
    _md.version = _orig_version
check(isinstance(fallback, str), "元数据损坏时不抛异常，返回字符串")
if ui_deps.pyside_available():
    check(bool(fallback) and ui_deps.parse_version(fallback) >= (6, 3),
          f"兜底拿到的版本号可解析：{fallback or '(空)'}")

# ================= C. 安装脚本 =================
bat_raw = read_gbk("安装界面依赖.bat")
bat = bat_raw.decode("gbk")
check(b"\r\n" in bat_raw and bat_raw.count(b"\n") == bat_raw.count(b"\r\n"),
      "安装界面依赖.bat 仍是 GBK + 纯 CRLF（批处理不被 cmd 读错行）")
check("6.8.1" not in bat, "安装脚本里不再出现 6.8.1")
check("PySide6 6.12.1" in bat, "脚本里写明锁定版本 PySide6 6.12.1")
check("Python 3.10 - 3.14" in bat, "脚本里写明支持的 Python 区间 3.10 - 3.14")
check("sys.version_info<(3,15)" in bat, "PySide6 还没有 wheel 的 Python 3.15+ 会提前拦住并给建议")

explain = bat[bat.index(":explain"):]
ver_pos = explain.find("Could not find a version that satisfies")
requires_pos = explain.find("Requires-Python")
net_pos = explain.find("Temporary failure in name resolution")
check(ver_pos != -1, "错误解释里显式匹配 pip 的 Could not find a version that satisfies")
check(ver_pos < net_pos, "版本不匹配分支排在网络分支之前（以前顺序反了，才误报成网络问题）")
check("版本不匹配（不是网络问题）" in explain, "提示原文明确写「版本不匹配（不是网络问题）」")
net_block = explain[net_pos:net_pos + 400]
check("Could not find a version" not in net_block,
      "网络分支不再包含 Could not find a version（这是被误判的根源）")
check(requires_pos != -1 and requires_pos < net_pos, "Requires-Python 分支也排在网络分支之前")
check("no matching distribution found" in explain.lower(), "同时匹配 No matching distribution found")
check("ui_deps.installed_pyside_version()" in bat, "装完打印已安装版本号（走 ui_deps，避开 6.12 无 __version__）")
check("PySide6.__version__" not in bat, "脚本不再直接读 PySide6.__version__")
check("pyside_version_support(v)=='ok'" in bat, "装完校验版本是否落在支持区间，否则给升级提示")
check("[诊断] 本虚拟环境的 Python 版本" in bat, "失败时打印当前 Python 版本（诊断三件套之一）")
check('findstr /v /c:"#" "%UI_REQ%"' in bat, "失败时打印 requirements-ui.txt 的有效依赖行")
check("真页" in bat or "占位页" in bat, "安装完成提示里如实写明五页完成度（r8.0 起为真页）")

# ================= D. 自检文案 =================
diag_src = read_text("launcher/diagnostics.py")
qt_body = diag_src[diag_src.index("def _qt_environment_report_body("):diag_src.index("def qt_environment_report(")]
check("版本区间" in qt_body, "自检 Qt 段打印「版本区间」一行")
check("在区间内" in qt_body and "偏旧" in qt_body, "自检给出「在区间内 / 偏旧 / 偏新」判定")
check("pyside_support" in diag_src and "pyside_version_support" in diag_src,
      "自检调用 ui_deps.pyside_version_support 做判定，不自己另写一套")
check("建议升级" in qt_body, "偏旧时给出升级命令，而不是只说「可用/不可用」")
check("QT_VIEW_STATUS_LINE" in diag_src and ("真页" in diag_src or "占位页" in diag_src),
      "自检末尾统一补「界面完成度」说明（r8.0 起写明五页都是真页）")
check("return body.rstrip()" in diag_src,
      "完成度说明由对外入口 qt_environment_report() 统一追加，所有分支都覆盖")

app_src = read_text("launcher/ui_qt/app.py")
check("PySide6==6.8.1" not in app_src, "缺依赖提示不再写死 6.8.1")
check("PYSIDE_PINNED_VERSION" in app_src or ("PYSIDE_MIN_VERSION" in app_src
                                             and "PYSIDE_MAX_EXCLUSIVE" in app_src),
      "缺依赖提示引用 ui_deps 的同一份版本常量（钉死版本优先）")
check("ui_deps.installed_pyside_version()" in app_src, "启动日志里的版本号也走 ui_deps")
check("ui_deps" in diag_src and "_pyside_meta" in diag_src, "自检元数据仍由 _pyside_meta 采集")

# 全仓不再有「直接读 PySide6.__version__」的代码路径（6.12 会 AttributeError）
import ast  # noqa: E402

bad = []
for base, _dirs, files in os.walk(os.path.join(ROOT, "launcher")):
    if "__pycache__" in base:
        continue
    for name in files:
        if not name.endswith(".py"):
            continue
        path = os.path.join(base, name)
        text = io.open(path, encoding="utf-8", errors="ignore").read()
        try:
            tree_ = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree_):
            # 只抓 PySide6.__version__（属性直读，6.12 上会 AttributeError）；
            # getattr(PySide6, "__version__", "") 这种带默认值的形式是安全的，允许。
            if (isinstance(node, ast.Attribute) and node.attr == "__version__"
                    and isinstance(node.value, ast.Name) and node.value.id == "PySide6"):
                bad.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}")
check(not bad, f"launcher/ 下没有直接读 PySide6.__version__ 的代码（命中：{bad}）")

# ================= E. 真机（条件性） =================
if ui_deps.pyside_available():
    import PySide6  # noqa: F401
    from PySide6 import QtCore

    real = ui_deps.installed_pyside_version()
    check(bool(real), f"真实环境取到 PySide6 版本：{real}")
    check(ui_deps.pyside_version_support(real) == "ok",
          f"真实安装版本 {real} 落在支持区间 {ui_deps.PYSIDE_MIN_VERSION}–{ui_deps.PYSIDE_MAX_EXCLUSIVE}")
    check(bool(QtCore.qVersion()), f"QtCore.qVersion() 可读：{QtCore.qVersion()}")
    check(not hasattr(PySide6, "__version__") or isinstance(getattr(PySide6, "__version__", ""), str),
          "无论 __version__ 在不在都不影响取值（不依赖它）")
else:
    print("SKIP - 本环境未安装 PySide6，真机断言跳过（安装脚本与自检逻辑已覆盖）")

# ================= F. 回归：--check 仍能跑完 =================
env = dict(os.environ)
env["QT_QPA_PLATFORM"] = "offscreen"
env["PYTHONIOENCODING"] = "utf-8"
try:
    proc = subprocess.run([sys.executable, "main.py", "--check"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=180)
    out = (proc.stdout or "") + (proc.stderr or "")
    check("【UI19 Qt 环境】" in out, "main.py --check 仍输出【UI19 Qt 环境】段")
    check("界面完成度" in out, "自检输出里带「界面完成度」结论")
    check(proc.returncode == 0, f"自检退出码 = {proc.returncode}（期望 0）")
    if ui_deps.pyside_available():
        check(re.search(r"PySide6：\d+\.\d+", out) is not None,
              "自检输出里 PySide6 一栏显示真实版本号（不是 unknown）")
except Exception as exc:  # noqa: BLE001
    check(False, f"main.py --check 跑不起来：{type(exc).__name__}: {exc}")

print(f"\nUI19.42 r7.9.1 Qt 依赖热修测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
