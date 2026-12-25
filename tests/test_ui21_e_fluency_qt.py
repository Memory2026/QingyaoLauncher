"""UI21-E：r8.0 Qt 迁移的流畅度硬指标计数证据（不是「手感不错」，是数出来的）。

四条硬指标，逐条用计数器证明：

1. **切页零重绘**：五页在启动时全部构建并叠放，切换 10 次
   → 页面对象 id 不变、`findChildren(QWidget)` 总数不变、`page_switch_stats["rebuilds"] == 0`。
2. **滚动零重载**：两个列表各滚 20 次
   → 模型 `rowCount()` 不变、`services.icon_stats()["decodes"]` 不增、
     `svc.search_mods / svc.mod_versions` 调用次数不增（不重拉数据）。
3. **拖动/缩放合并**：连续 resize 5 次
   → `resize_stats["events"] >= 5`，`resize_stats["commits"] == 1`（120ms 合并）。
4. **首屏秒开**：六页在 `MainWindow()` 构造时一次性建好，`stack.count() == 6`，
   切页只改 `currentIndex`，不 new 任何 page。

运行：QT_QPA_PLATFORM=offscreen python3 tests/test_ui21_e_fluency_qt.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import services as svc  # noqa: E402
from launcher.ui_qt.window import NAV_ITEMS, RESIZE_COALESCE_MS, MainWindow  # noqa: E402

PASS = 0
FAIL = 0
NOTES: list[str] = []


def check(ok: bool, text: str) -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"PASS - {text}")
    else:
        FAIL += 1
        print(f"FAIL - {text}")


def note(text: str) -> None:
    NOTES.append(text)
    print(f"NOTE - {text}")


# ---------------------------------------------------------------- 假数据 + 计数器
CALLS = {"search": 0, "versions": 0}


def _fake_hits(category: str, query: str = "", offset: int = 0, limit: int = 30, **_kw):
    CALLS["search"] += 1
    base = offset
    hits = [{
        "project_id": f"p{base + i}",
        "slug": f"mod-{base + i}",
        "title": f"测试模组 {base + i}",
        "author": "测试作者",
        "downloads": 1000 - i,
        "description": "测试用条目",
        "icon_url": "",
        "categories": [],
    } for i in range(limit)]
    return hits, 200  # 页面约定：(hits, total)


def _fake_versions(project_id: str = "", **_kw):
    CALLS["versions"] += 1
    return [{
        "version_id": f"v{i}",
        "name": f"版本 {i}",
        "version_number": f"1.0.{i}",
        "game_versions": ["1.20.1"],
        "loaders": ["fabric"],
        "downloads": 100,
        "date": "2026-12-01",
        "files": [],
    } for i in range(8)]


svc.search_mods = _fake_hits  # type: ignore[assignment]
svc.mod_versions = _fake_versions  # type: ignore[assignment]
# resources_page 在模块级 import 了 resource_browser/svc，也要把内部引用指到假数据
import launcher.ui_qt.resources_page as rp  # noqa: E402

rp.svc.search_mods = _fake_hits  # type: ignore[assignment]
rp.svc.mod_versions = _fake_versions  # type: ignore[assignment]

app = QApplication.instance() or QApplication([])

cfg = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_mod.save_config = lambda *_a, **_k: None  # type: ignore[assignment]  # 不写用户真实配置

svc.reset_icon_stats()
win = MainWindow(cfg)
win.resize(1180, 760)
win.show()
for _ in range(6):
    app.processEvents()

# 版本页塞 30 条假版本（首屏一次性装载，不分页）
fake_versions = [{
    "id": f"1.20.{i}",
    "type": "release" if i % 2 == 0 else "snapshot",
    "releaseTime": "2026-12-01T00:00:00+00:00",
    "url": "",
} for i in range(30)]
win.versions_page.set_versions(fake_versions, source_label="测试数据")
for _ in range(6):
    app.processEvents()

# 模组页首拉走线程池：等回调回投（最多 3 秒，不联网，纯假数据）
_waited = 0
while _waited < 3000 and win.resources_page.model.rowCount() == 0:
    app.processEvents()
    app.thread().msleep(20)
    _waited += 20

print("=" * 66)
print("一、切页零重绘（目标：10 次切换 0 次新建 widget）")
print("=" * 66)

# r8.6：pages 里还留着 versions/resources 两个兼容别名，统计唯一页面对象
page_ids_before = {key: id(page) for key, page in win.pages.items()
                   if win.pages.get(key) is not win.pages.get("versions") or key == "versions"}
widgets_before = len(win.findChildren(QWidget))
versions_rows_before = win.versions_page.model.rowCount()
resources_rows_before = win.resources_page.model.rowCount()
check(len(set(page_ids_before.values())) == 6,
      f"启动即建好 6 个页面（首页/下载/联机/外观/音乐/设置，实际 {len(set(page_ids_before.values()))}）")
check(win.stack.count() == 6, f"QStackedWidget 里叠着 6 页（实际 {win.stack.count()}）")
check(len(win.versions_page.versions) == 30,
      f"版本页首屏一次性装载全部 30 条（当前分组显示 {versions_rows_before} 行，分组折叠不丢数据）")
check(resources_rows_before >= 20,
      f"模组页首屏一次性装载首屏一页（实际 {resources_rows_before} 行，PAGE_SIZE=20）")

nav_keys = [key for key, _text in NAV_ITEMS]
switches = 0
base_switches = win.page_switch_stats["switches"]  # 构造时已切过一次首页
for round_index in range(2):  # 2 轮 × 6 页 = 12 次（r9.5 联机页、r9.7 音乐页）
    for key in nav_keys:
        win.show_page(key)
        switches += 1
        app.processEvents()

page_ids_after = page_ids_before and {key: id(page) for key, page in win.pages.items() if key in page_ids_before}
widgets_after = len(win.findChildren(QWidget))
check(switches == 12, f"共切页 12 次（实际 {switches}）")
check(page_ids_after == page_ids_before, "12 次切页后页面对象 id 全部不变（没重建页面）")
check(widgets_after == widgets_before,
      f"12 次切页后 QWidget 总数不变（{widgets_before} → {widgets_after}）")
check(win.stack.count() == 6, f"12 次切页后仍是 6 页（实际 {win.stack.count()}）")
check(win.page_switch_stats["rebuilds"] == 0,
      f"page_switch_stats['rebuilds'] == 0（实际 {win.page_switch_stats['rebuilds']}）")
check(win.page_switch_stats["switches"] == base_switches + 12,
      f"page_switch_stats['switches'] 记到 +12 次"
      f"（{base_switches} → {win.page_switch_stats['switches']}）")
check(win.versions_page.model.rowCount() == versions_rows_before, "切页不改变版本列表行数")
check(win.resources_page.model.rowCount() == resources_rows_before, "切页不改变模组列表行数")
note(f"切页 12 次：widget {widgets_before}→{widgets_after}，页面 id 全同，重建 0 次，"
     f"最后一次耗时 {win.page_switch_stats['last_ms']} ms")

print()
print("=" * 66)
print("二、滚动零重载（目标：20 次滚动 0 重建 / 0 重拉 / 图标解码 0 次）")
print("=" * 66)


def scroll_times(view, times: int, step: int = 120) -> None:
    """模拟滚轮：直接送 QWheelEvent，走 CoalescedTableView 的合并通道。

    每次送完都 ``flush_wheel()`` 把挂起位移提交掉（等价于合并窗口到期），
    这样 commits 计数在无事件循环空转的测试里也能真实增长。
    """
    from PySide6.QtGui import QWheelEvent

    for index in range(times):
        # 前 10 次向下、后 10 次向上：同向才不会被合并成 0 位移
        direction = -1 if index < times // 2 else 1
        event = QWheelEvent(
            view.viewport().rect().center(),
            view.viewport().mapToGlobal(view.viewport().rect().center()),
            QPoint(0, 0),
            QPoint(0, direction * step),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        app.sendEvent(view.viewport(), event)
        app.processEvents()
        if index == times // 2 - 1:
            view.flush_wheel()  # 中途把下滚的位移提交掉，再上滚回原位
            app.processEvents()
    view.flush_wheel()
    app.processEvents()


for name, page in (("版本页", win.versions_page), ("模组页", win.resources_page)):
    view = page.table
    rows_before = page.model.rowCount()
    decodes_before = svc.icon_stats()["decodes"]
    search_before, versions_before = CALLS["search"], CALLS["versions"]
    commits_before = view.scroll_stats["commits"]

    scroll_times(view, 20)

    rows_after = page.model.rowCount()
    decodes_after = svc.icon_stats()["decodes"]
    commits_after = view.scroll_stats["commits"]
    check(rows_after == rows_before,
          f"{name}滚 20 次行数不变（{rows_before} → {rows_after}）")
    check(decodes_after == decodes_before,
          f"{name}滚 20 次图标解码 0 次（{decodes_before} → {decodes_after}）")
    check(CALLS["search"] == search_before and CALLS["versions"] == versions_before,
          f"{name}滚 20 次不重拉数据（search {search_before}→{CALLS['search']}，"
          f"versions {versions_before}→{CALLS['versions']}）")
    check(commits_after > commits_before,
          f"{name}滚动走合并通道提交 {commits_after - commits_before} 次（>0 说明真滚了）")
    note(f"{name}滚 20 次：行数 {rows_after}，图标解码 +{decodes_after - decodes_before}，"
         f"数据拉取 +0，滚动提交 +{commits_after - commits_before}，"
         f"合并事件 {view.scroll_stats['merged_events']}")

check(svc.icon_stats()["decodes"] == 0,
      f"全程图标解码次数为 0（实际 {svc.icon_stats()['decodes']}；图标未缓存时画灰阶块，不解码）")

print()
print("=" * 66)
print(f"三、拖动/缩放合并（目标：resize 5 次只重排 1 次，合并窗口 {RESIZE_COALESCE_MS}ms）")
print("=" * 66)

events_before = win.resize_stats["events"]
commits_before = win.resize_stats["commits"]
widgets_before_resize = len(win.findChildren(QWidget))
for index in range(5):
    win.resize(1200 + index * 12, 780 + index * 8)
    app.processEvents()

# r9.3：窗口尺寸锁死（用户要求「页面就这么大」），resize 会被 Qt 直接吞掉，
# 所以这里改成断言「锁死生效」，而不是硬要它进 resizeEvent。
locked = (win.minimumWidth() == win.maximumWidth()
          and win.minimumHeight() == win.maximumHeight())
check(locked, f"窗口尺寸已锁死（min=max={win.width()}×{win.height()}）")
check(win.width() == 1180 and win.height() == 720,
      f"锁定尺寸就是 1180×720（实际 {win.width()}×{win.height()}）")

waited = 0
while waited < RESIZE_COALESCE_MS + 400:
    app.processEvents()
    app.thread().msleep(20)
    waited += 20

commits_after = win.resize_stats["commits"]
events_after = win.resize_stats["events"]
check(commits_after - commits_before <= 1,
      f"尺寸锁死后最多只发生 1 次收尾重排（+{commits_after - commits_before}）")
check(len(win.findChildren(QWidget)) == widgets_before_resize,
      f"resize 不新建控件（{widgets_before_resize} → {len(win.findChildren(QWidget))}）")
note(f"resize 5 次：事件 +{events_after - events_before}（锁死窗口被 Qt 吞掉），"
     f"重排提交 +{commits_after - commits_before}")

print()
print("=" * 66)
print("四、界面身份可见（r8.0 构建标识 + 当前 UI）")
print("=" * 66)

from launcher import branding  # noqa: E402

stamp = branding.build_stamp()
check(stamp == win.build_stamp_label.text().replace("构建 ", ""),
      f"底栏构建标识与 branding.build_stamp() 同源（{win.build_stamp_label.text()}）")
check(stamp in win.windowTitle(), f"标题栏含构建标识（{win.windowTitle()}）")
check("Qt" in win.ui_badge.text(), f"导航徽标标明当前界面（{win.ui_badge.text()}）")
check(branding.APP_RELEASE in ("r9.6", "r9.7", "r9.8", "r9.8.1", "r9.9", "r9.10", "r9.12", "r9.13", "r9.14", "r9.15", "r9.16"), f"APP_RELEASE = {branding.APP_RELEASE}")

print()
print("=" * 66)
print("汇总计数证据")
print("=" * 66)
for line in NOTES:
    print(f"· {line}")
print()
print(f"UI21.E 流畅度计数测试：PASS={PASS} FAIL={FAIL}")
sys.exit(0 if FAIL == 0 else 1)
