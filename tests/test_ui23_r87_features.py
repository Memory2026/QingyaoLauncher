"""r8.7 新增能力自测：折叠分组 / 账户列表 / Java 推荐 / 崩溃分析 / 更新比对 / 前置解析。

全部离线跑（不联网、不下载），只验逻辑与界面状态：
1. 下载页「原版游戏」默认全收起，四个分组条都在，点开才出行；
2. 首页「已保存的账户（N）」列出全部账户，且每条都有删除/退出按钮；
3. java_install.recommended_major 的版本映射；
4. crash_analysis 能从伪造的崩溃报告里命中已知原因；
5. updater 的版本比较与「未配置更新源」提示；
6. mod_deps.required_from_version 只挑 required。
"""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from launcher import branding, config as cfg_mod, crash_analysis, java_install, mod_deps  # noqa: E402
from launcher import updater  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

PASS = 0
FAIL = 0


def check(condition: bool, message: str) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


def pump(seconds: float = 0.6) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg["auth"]["accounts"] = [
    {"id": "offline-A", "mode": "offline", "name": "XiuZhu", "uuid": "0" * 32},
    {"id": "offline-B", "mode": "offline", "name": "Qingyao2", "uuid": "2" * 32},
    {"id": "ms-1", "mode": "microsoft", "name": "SteveMS", "uuid": "1" * 32, "logged_in": True},
]
cfg["auth"]["active_account_id"] = "offline-A"
cfg["auth"]["offline_username"] = "XiuZhu"
cfg["auth"]["offline_uuid"] = "0" * 32

win = MainWindow(cfg)
win.resize(1320, 860)
win.show()
pump(1.0)

# ---------------- 1. 折叠分组 ----------------
win.show_page("download")
page = win.download_page
versions = page.versions_page
versions.load_versions(force=True)
for _ in range(80):
    pump(0.1)
    if versions.versions:
        break
check(bool(versions.versions), f"版本清单已载入（{len(versions.versions)} 条）")
check(versions._expanded == "", "原版游戏默认全收起（没有展开任何分组）")
check(versions.view_stack.currentWidget() is versions.collapsed_panel,
      "收起态显示「版本列表已收起」占位页，不露半截表格")
labels = [b.text() for b in versions.section_buttons.values()]
check(any("正式版" in t for t in labels) and any("预览版" in t for t in labels)
      and any("远古版" in t for t in labels) and any("愚人节版" in t for t in labels),
      f"四个分组条都在：{labels}")
versions.toggle_group("old")
pump(0.4)
check(versions._expanded == "old" and versions.view_stack.currentWidget() is versions.table,
      "点「远古版」后展开并切到表格")
check(versions.model.rowCount() == versions.group_count("old"),
      f"远古版行数 = 该分组条数（{versions.model.rowCount()}）")
versions.toggle_group("old")
pump(0.3)
check(versions._expanded == "" and versions.view_stack.currentWidget() is versions.collapsed_panel,
      "再点一次收起，回到占位页")

# 左栏分隔：原版游戏与资源分类之间有一条不可选的「社区资源」
items = [page.category_list.item(i) for i in range(page.category_list.count())]
texts = [i.text() for i in items]
# r8.8：分隔文案升级成带横线的分组标题，只要含「社区资源」即算
sep_index = next((i for i, t in enumerate(texts) if "社区资源" in t), -1)
check(sep_index >= 0, f"左栏有「社区资源」分隔：{texts}")
from PySide6.QtCore import Qt as _Qt  # noqa: E402

check(not bool(items[sep_index].flags() & _Qt.ItemIsSelectable)
      and not bool(items[sep_index].flags() & _Qt.ItemIsEnabled),
      f"分隔项不可选、不可点（flags={items[sep_index].flags().value}）")
check(texts[sep_index - 1] == "原版游戏" and texts[sep_index + 1] == "模组",
      "分隔正好在原版游戏与模组之间")

# ---------------- 2. 账户列表 ----------------
home = win.home_page
home.refresh_account_list()
check(home.account_list_title.text() == "已保存的账户（3）",
      f"账户列表显示条数：{home.account_list_title.text()}")
check(home.account_list_layout.count() == 3, "三个账户各占一行")
row_texts = []
for i in range(home.account_list_layout.count()):
    widget = home.account_list_layout.itemAt(i).widget()
    if widget is None:
        continue
    labels_in_row = [c.text() for c in widget.findChildren(type(home.account_list_title))]
    buttons = [c.text() for c in widget.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)]
    row_texts.append((labels_in_row, buttons))
check(all("删除" in btns or "退出登录" in btns for _l, btns in row_texts),
      f"每行都有删除/退出按钮：{[b for _l, b in row_texts]}")
check(any("当前" in labels for labels, _b in row_texts), "当前账户标了「当前」")

# ---------------- 3. Java 推荐 ----------------
pairs = {"1.16.5": 8, "1.20.1": 17, "1.20.6": 21, "1.21.4": 21, "26.4.1": 21}
for version, expected in pairs.items():
    got = java_install.recommended_major(version)
    check(got == expected, f"MC {version} → Java {got}（期望 {expected}）")

# ---------------- 4. 崩溃分析 ----------------
with tempfile.TemporaryDirectory() as tmp:
    crash_dir = os.path.join(tmp, "crash-reports")
    os.makedirs(crash_dir, exist_ok=True)
    report = os.path.join(crash_dir, "crash-2026-12-24_120000-client.txt")
    with open(report, "w", encoding="utf-8") as handle:
        handle.write("---- Minecraft Crash Report ----\n")
        handle.write("java.lang.OutOfMemoryError: Java heap space\n")
        handle.write("Duplicate mods:\n\tfoo-1.0.jar\n\tfoo-1.0 (1).jar\n")
    result = crash_analysis.analyze(tmp)
    titles = [f["title"] for f in result["findings"]]
    check(result["kind"] == "crash", f"优先分析崩溃报告（kind={result['kind']}）")
    check(any("内存" in t for t in titles), f"命中内存不足：{titles}")
    check(any("重复" in t for t in titles), f"命中模组重复：{titles}")
    check(all(f.get("line") for f in result["findings"]), "每条结论都带命中行原文")
    text = crash_analysis.summary_text(result)
    check("建议" in text and "依据" in text, "摘要里有建议与依据")

with tempfile.TemporaryDirectory() as empty:
    result = crash_analysis.analyze(empty)
    check(not result["findings"] and "没找到" in result["message"],
          f"空目录明确说没找到：{result['message']}")

# ---------------- 5. 更新比对 ----------------
check(updater.parse_version("r8.10") > updater.parse_version("r8.7"), "r8.10 > r8.7（按数字比，不按字符串）")
check(updater.is_newer("r8.8", "r8.7"), "r8.8 比 r8.7 新")
check(not updater.is_newer("r8.7", "r8.7"), "同版本不算新")
no_source = updater.check({"update": {"manifest_url": ""}})
check(no_source["ok"] is False and "更新源" in no_source["message"],
      f"没配更新源如实说明：{no_source['message']}")

# ---------------- 6. 前置解析 ----------------
fake_version = {
    "dependencies": [
        {"project_id": "AANobbMI", "dependency_type": "required"},
        {"project_id": "P7dR8mSH", "dependency_type": "optional"},
        {"project_id": "abc", "dependency_type": "incompatible"},
    ]
}
required = mod_deps.required_from_version(fake_version)
check(len(required) == 1 and required[0]["project_id"] == "AANobbMI",
      f"只挑 required（实际 {[r['project_id'] for r in required]}）")

print(f"\nr8.7 新能力自测：PASS={PASS} FAIL={FAIL}（APP_RELEASE={branding.APP_RELEASE}）")
sys.exit(0 if FAIL == 0 else 1)
