"""r8.0 版本下载页自测（Qt / offscreen）。

跑法（工作树根目录下）：

    QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 python3 tests/test_ui21_d_versions_qt.py

覆盖契约第 7 节与本模块验收口径：
1. 造 30 条假版本数据 ``set_versions(...)`` 后表行数正确、分组计数正确；
2. 折叠某组后行数减少、展开后恢复，且 ``findChildren(QWidget)`` 数量不变（不重建控件）；
3. 滚动 20 次：``model.rowCount()`` 不变、``services.icon_stats()["decodes"]`` 不增加、
   ``CoalescedTableView.scroll_stats["commits"]`` 增长；
4. ``on_install_progress(50, 100, "下载库文件")`` 后进度条 value=50、阶段文本更新；
5. 页面无任务时进度区显示「暂无安装任务」；``refresh()`` 不重建控件。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import services, version_icons  # noqa: E402
from launcher.ui_qt.workers import TaskRunner  # noqa: E402
from launcher.ui_qt.versions_page import LoaderPickerDialog, VersionsPage  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, message: str) -> None:
    results.append((bool(ok), message))
    print(("PASS - " if ok else "FAIL - ") + message)


app = QApplication.instance() or QApplication([])


def make_page() -> VersionsPage:
    cfg = cfg_mod.load_config("/nonexistent-ui21-d-versions.json")
    return VersionsPage(cfg, TaskRunner())


def fake_versions() -> list[dict]:
    versions: list[dict] = []
    for i in range(12):
        versions.append({"id": f"rel-{i}", "type": "release", "releaseTime": "2026-01-01 00:00"})
    for i in range(8):
        versions.append({"id": f"snap-{i}", "type": "snapshot", "releaseTime": "2026-02-01 00:00"})
    for i in range(6):
        versions.append({"id": f"old-{i}", "type": "old_beta", "releaseTime": "2010-01-01 00:00"})
    for i in range(4):
        versions.append({"id": "15w14a", "type": "snapshot", "releaseTime": "2015-04-01 00:00"})
    return versions


# ---------------- 1. 实例化 + 30 条数据：行数 / 计数 ----------------
page = make_page()
page.show()
app.processEvents()

check(page.table is not None and page.model is not None, "版本表与模型存在")
check(isinstance(page.model, __import__("launcher.ui_qt.scroll", fromlist=["VersionTableModel"]).VersionTableModel),
      "模型仍是 scroll.VersionTableModel 子类（兼容既有 isinstance 断言）")

versions = fake_versions()
check(len(versions) == 30, f"假数据共 30 条（实际 {len(versions)}）")
page.set_versions(versions)
app.processEvents()

check(page.model.rowCount() == 12, f"默认正式版分组表行数 = 12（实际 {page.model.rowCount()}）")
expected_counts = {"release": 12, "snapshot": 8, "old": 6, "april_fools": 4}
check(page._counts == expected_counts, f"分组计数正确：{page._counts}")

# 分组标题保留计数文案
release_item = page.group_items["release"]
check("正式版（12）" in release_item.text(), f"正式版标题保留计数：{release_item.text()}")
snap_item = page.group_items["snapshot"]
check("预览版（8）" in snap_item.text(), f"预览版标题保留计数：{snap_item.text()}")

# ---------------- 2. 折叠 / 展开：行数变化，控件数不变 ----------------
widget_count_before = len(page.findChildren(QWidget))
page._on_group_changed(1)  # 切到预览版
app.processEvents()
check(page.model.rowCount() == 8, f"切到预览版后表行数 = 8（实际 {page.model.rowCount()}）")

page._toggle_group("snapshot")
app.processEvents()
check(page.model.rowCount() == 0, "折叠预览版后该组不显示行（行数 = 0）")
check("▸" in snap_item.text(), f"折叠标题用收起标记：{snap_item.text()}")

page._toggle_group("snapshot")
app.processEvents()
check(page.model.rowCount() == 8, "展开预览版后行数恢复 = 8")
check("▾" in snap_item.text(), f"展开标题用展开标记：{snap_item.text()}")

check(len(page.findChildren(QWidget)) == widget_count_before,
      f"折叠/展开不重建控件（{widget_count_before} → {len(page.findChildren(QWidget))}）")

# 折叠非当前分组：当前表行数不受影响
page._toggle_group("release")
app.processEvents()
check(page.model.rowCount() == 8, "折叠其它分组不影响当前表行数")
page._toggle_group("release")
app.processEvents()

# ---------------- 3. 类型图标列：前置一列，素材来自官方贴图/占位 ----------------
check(page.model.columnCount() == 5, f"表格五列（图标/版本/类型/时间/操作）：{page.model.columnCount()}")
idx = page.model.index(0, 0)
decoration = page.model.data(idx, Qt.DecorationRole)
check(decoration is not None and not decoration.isNull(), "首行图标列有非空 pixmap")
tip = page.model.data(idx, Qt.ToolTipRole)
check(bool(tip), f"图标 tooltip 有来源说明：{tip}")

# 取不到素材的分组 → 灰阶方块占位 + 「图标未缓存」
other_pm, other_tip = version_icons.version_icon_pixmap("other", 18, "")
check(not other_pm.isNull() and other_tip == "图标未缓存",
      f"无素材分组画灰阶占位并标注：{other_tip}")
check(version_icons.icon_cache_stats()["pixmaps"] >= 1, "图标走常驻内存缓存")

# ---------------- 4. 滚动 20 次：行数不变、解码不增加、提交计数增长 ----------------
many = [{"id": f"rel-{i}", "type": "release", "releaseTime": "2026-01-01 00:00"} for i in range(40)]
page.set_versions(many)
page._on_group_changed(0)  # 切回正式版，表格带 40 行再测滚动
app.processEvents()
check(page.model.rowCount() == 40, f"滚动前正式版表行数 = 40（实际 {page.model.rowCount()}）")
row_count_before = page.model.rowCount()
services.reset_icon_stats()
decodes_before = services.icon_stats()["decodes"]
commits_before = page.table.scroll_stats["commits"]

for _ in range(20):
    event = QWheelEvent(
        QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, -120),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
    )
    QApplication.sendEvent(page.table.viewport(), event)
QTest.qWait(80)
app.processEvents()

check(page.model.rowCount() == row_count_before,
      f"滚动后模型行数不变（{row_count_before} → {page.model.rowCount()}）")
check(services.icon_stats()["decodes"] == decodes_before,
      f"滚动期间不重新解码图标（decodes {decodes_before} → {services.icon_stats()['decodes']}）")
check(page.table.scroll_stats["commits"] > commits_before,
      f"滚动提交计数增长（{commits_before} → {page.table.scroll_stats['commits']}）")

# ---------------- 5. 安装进度区：开始 / 进度 / 完成 ----------------
check(page.progress_version.text() == "暂无安装任务", "无任务时进度区显示「暂无安装任务」")

page.on_install_started("rel-3", "fabric")
app.processEvents()
check(page.progress_version.text() == "rel-3", "开始安装后显示版本名")
check(page.cancel_btn.isEnabled(), "安装中取消按钮可用")

page.on_install_progress(50, 100, "下载库文件")
app.processEvents()
check(page.progress_bar.value() == 50, f"进度条 value = 50（实际 {page.progress_bar.value()}）")
check(page.progress_bar.maximum() == 100, f"进度条上限 = 100（实际 {page.progress_bar.maximum()}）")
check(page.progress_text.text() == "下载库文件", f"阶段文本更新：{page.progress_text.text()}")

page.on_install_finished("rel-3", True, "安装完成")
app.processEvents()
check(page.progress_text.text() == "安装完成", "完成后阶段文本为安装完成")
check(not page.cancel_btn.isEnabled(), "完成后取消按钮禁用")

# 失败分支：message 如实展示
page.on_install_started("rel-7", "")
page.on_install_finished("rel-7", False, "下载超时：网络不可达")
check("下载超时" in page.progress_text.text(), f"失败原因如实展示：{page.progress_text.text()}")

# 收起/展开进度区不重建控件
widget_count_progress = len(page.findChildren(QWidget))
page.collapse_btn.click()
check(not page.progress_body.isVisible(), "点收起后进度主体隐藏")
page.collapse_btn.click()
check(page.progress_body.isVisible(), "再点展开后进度主体恢复")
check(len(page.findChildren(QWidget)) == widget_count_progress, "收起/展开不新增控件")

# ---------------- 6. 加载器弹窗保持五选项 ----------------
dialog = LoaderPickerDialog("")
check(len(dialog.icon_keys) == 5, f"加载器弹窗 5 个选项（实际 {len(dialog.icon_keys)}）")
check(len(set(dialog.icon_keys)) == 5, "五项图标 key 互不相同")

# ---------------- 7. refresh() 只刷数据，不重建控件 ----------------
widget_count_refresh = len(page.findChildren(QWidget))
page.refresh()
app.processEvents()
check(len(page.findChildren(QWidget)) == widget_count_refresh, "refresh() 不新增/重建控件")

# ---------------- 汇总 ----------------
failed = [message for ok, message in results if not ok]
print()
if failed:
    print(f"FAILED {len(failed)} 项：")
    for item in failed:
        print("  -", item)
    print(f"PASS={len(results) - len(failed)} FAIL={len(failed)}")
    sys.exit(1)
print(f"PASS={len(results)} FAIL=0")
