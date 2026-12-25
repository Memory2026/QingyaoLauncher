"""r8.0 UI21-C：五个弹窗里的四个 Qt 对话框自测（offscreen 直跑）。

覆盖：
1. 四个对话框在缺字段极端输入（{} / {"id":"x"} / {"game_dir":""} /
   {"path":"/不存在/目录"}）下实例化不抛异常、不出现 KeyError；
2. 版本设置面板：对没有 path 字段的条目设置内存 8192 保存后，
   ``lp.resolve_launch_settings(cfg, item)["xmx"] == "-Xmx8192m"``（-Xmx 真生效证据）；
3. 非法内存（100）保存被拦，cfg 未被写脏；
4. 版本选择：无已装版本时确定按钮 disabled；
5. 自检：构造后只读 QPlainTextEdit 存在（不要求真跑完；跑不动要显示失败原因）。

运行：QT_QPA_PLATFORM=offscreen python3 tests/test_ui21_c_dialogs_qt.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

PASS = 0
FAIL = 0
FAILED: list[str] = []


def check(cond: bool, label: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        FAILED.append(label)
        print(f"FAIL - {label}")


from PySide6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

app = QApplication.instance() or QApplication([])

#: 测试里不落真实配置：记录调用即可，避免污染用户的 config.json
from launcher import config as cfg_mod  # noqa: E402

_saved: list[dict] = []
cfg_mod.save_config = lambda cfg, path=None: _saved.append(cfg)  # type: ignore[assignment]

from launcher import launch_profile as lp  # noqa: E402
from launcher.ui_qt import (  # noqa: E402
    import_dialog,
    selfcheck_dialog,
    version_select_dialog,
    version_settings_dialog,
)

print("== A. 极端输入实例化不抛异常 / 不 KeyError ==")
ITEMS = (
    {},
    {"id": "x"},
    {"game_dir": ""},
    {"path": "/不存在/目录"},
)
for raw in ITEMS:
    try:
        dlg = version_settings_dialog.VersionSettingsDialog({}, dict(raw))
        check(True, f"版本设置对话框实例化成功：{raw}")
        check("path" in dlg.item, f"规范化后条目保证含 path 键：{raw}")
    except Exception as exc:  # noqa: BLE001
        check(False, f"版本设置对话框实例化失败：{raw}（{type(exc).__name__}: {exc}）")

for raw in ({}, {"id": "x"}):
    try:
        version_select_dialog.VersionSelectDialog(dict(raw))
        import_dialog.ImportDialog(dict(raw), None)
        selfcheck_dialog.SelfCheckDialog(dict(raw))
        check(True, f"版本选择 / 导入 / 自检三对话框实例化成功：{raw}")
    except Exception as exc:  # noqa: BLE001
        check(False, f"三对话框实例化失败：{raw}（{type(exc).__name__}: {exc}）")

print()
print("== B. 无 path 条目设置 8192 MB，保存后 -Xmx 真生效 ==")
cfg: dict = {}
dlg = version_settings_dialog.VersionSettingsDialog(cfg, {"id": "demo", "name": "演示版本"})
check("path" in dlg.item and dlg.item["path"] == "", "演示条目本身没有 path，规范化按空路径兜底")
dlg.mem_spin.setValue(8192)
ok = dlg.save_profile()
check(bool(ok) and dlg.saved, "8192 MB 保存成功，saved=True")
check(
    lp.resolve_launch_settings(cfg, dlg.item)["xmx"] == "-Xmx8192m",
    "★ 保存后 resolve_launch_settings()['xmx'] == '-Xmx8192m'",
)

print()
print("== C. 非法内存（100）保存被拦，cfg 不脏 ==")
cfg2: dict = {}
dlg2 = version_settings_dialog.VersionSettingsDialog(cfg2, {"id": "x"})
ok2 = dlg2.save_profile({"memory_mb": 100})
check((not ok2) and (not dlg2.saved), "内存 100MB 被拦截，saved=False")
check(not cfg2.get("version_profiles"), "拦截后 cfg 未写脏（无 version_profiles）")

print()
print("== D. 无已安装版本时，确定按钮禁用 ==")
dlg3 = version_select_dialog.VersionSelectDialog({})
check(not dlg3.ok_button.isEnabled(), "无已安装版本时确定按钮 disabled")

print()
print("== E. 自检对话框只读文本框存在 ==")
dlg4 = selfcheck_dialog.SelfCheckDialog({})
edits = dlg4.findChildren(QPlainTextEdit)
check(bool(edits) and dlg4.report is not None, "自检对话框含只读 QPlainTextEdit")

print()
print("== F. 底色对象名约定 ==")
check(dlg.objectName() == "Page", "版本设置对话框 objectName=Page（主题底色铺满）")

print()
print(f"PASS={PASS} FAIL={FAIL}")
if FAILED:
    print("失败项：" + "；".join(FAILED))
sys.exit(1 if FAIL else 0)
