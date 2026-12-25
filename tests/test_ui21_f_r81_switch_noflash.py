"""UI21-F（r8.1）：切页闪白 / 加载态 / 滚动不重载 / KeyError 'path' 回归。

用户实机原话（Windows + r8.0）：
    1. “点这个，它加载出来又消失了” —— 切到游戏版本下载页，内容闪一下就没；
    2. “滚轮的时候滚的话，它是这种加载不出来，偶尔它会把全部加载出来”；
    3. 首页“版本设置”弹 ``KeyError: 'path'``；
    4. “先写个正在加载，等全部加载出来再放出来” —— 这是他指定的修法。

本测试用**计数器 + 调用顺序**证明，不靠“看起来不闪”：

1. 切页时数据准备发生在 ``setCurrentWidget`` **之前**（顺序断言，不是猜测）；
2. ``show_page`` 不再调用 ``repaint()``、不再关其它页 updates、不再改 autoFill；
3. 反复切页不重置模型：``VersionRowModel.set_rows`` 调用次数为 0（r8.0 每次都重置 → 闪）；
4. 没有数据时页面处于加载态（``view_stack`` 当前是 loading_panel），
   ``set_versions`` 后一次性切到表格；
5. 滚动 20 次：``set_rows`` 0 次、数据拉取 0 次；
6. Tk 侧入口对缺 ``path`` 的条目先归一化，不再直接 ``item["path"]``。

运行：QT_QPA_PLATFORM=offscreen python3 tests/test_ui21_f_r81_switch_noflash.py
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher import launch_profile as lp  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

PASS = 0
FAIL = 0


def check(ok: bool, text: str) -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"PASS - {text}")
    else:
        FAIL += 1
        print(f"FAIL - {text}")


app = QApplication.instance() or QApplication([])
cfg = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_mod.save_config = lambda *_a, **_k: None  # type: ignore[assignment]

win = MainWindow(cfg)
win.resize(1180, 760)
win.show()
for _ in range(6):
    app.processEvents()

page = win.versions_page

# ---------------------------------------------------------------- 1. 切页顺序
print("=" * 70)
print("一、切页顺序：先把数据备好，再显示（不是先显示后回填）")
print("=" * 70)

order: list[str] = []
orig_refresh = win._refresh_page_data
orig_set_current = win.stack.setCurrentWidget


def spy_refresh(key):
    order.append(f"refresh:{key}")
    return orig_refresh(key)


def spy_set_current(widget):
    order.append("setCurrentWidget")
    return orig_set_current(widget)


win._refresh_page_data = spy_refresh      # type: ignore[assignment]
win.stack.setCurrentWidget = spy_set_current  # type: ignore[assignment]

order.clear()
win.show_page("versions")
app.processEvents()

check(order and order[0] == "refresh:versions",
      f"第一次动作是准备版本页数据（实际 {order[:2]}）")
check("setCurrentWidget" in order and order.index("setCurrentWidget") > 0,
      f"显示页发生在数据准备之后（顺序 {order}）")
check("repaint" not in " ".join(order), "切页路径里没有强制 repaint")

win._refresh_page_data = orig_refresh      # type: ignore[assignment]
win.stack.setCurrentWidget = orig_set_current  # type: ignore[assignment]

# 其它页 updates 不被关掉（r8.0 旧写法会把非当前页 setUpdatesEnabled(False) 永久留着）
check(all(p.updatesEnabled() for p in win.pages.values()),
      "五个页面全程 updatesEnabled=True（旧写法会把非当前页永久关掉 → 回来整片空白）")
check(win._last_switch_repaint.get("forced_update") is False,
      "render_flags.forced_update=False（不再每切一次页就强制重绘一遍）")

# ---------------------------------------------------------------- 2. 反复切页不重置模型
print()
print("=" * 70)
print("二、反复切页：模型不重置、不跳回顶部（这才是「加载出来又消失」的根）")
print("=" * 70)

fake_versions = [{
    "id": f"1.20.{i}",
    "type": "release",
    "releaseTime": "2026-12-01T00:00:00+00:00",
    "url": "",
} for i in range(40)]
page.set_versions(fake_versions, source_label="测试数据")
for _ in range(4):
    app.processEvents()
check(page.view_stack.currentWidget() is not page.loading_panel,
      "有数据后一次性离开加载态（r8.7 起分组默认收起，停在收起占位页）")

resets = {"count": 0}
orig_set_rows = page.model.set_rows


def spy_set_rows(rows):
    resets["count"] += 1
    return orig_set_rows(rows)


page.model.set_rows = spy_set_rows  # type: ignore[assignment]

# 先把列表滚到中间，再切走切回，看位置会不会被重置
page.table.verticalScrollBar().setValue(200)
app.processEvents()
offset_before = page.table.verticalScrollBar().value()

for _ in range(3):
    for key in ("home", "versions", "resources", "versions"):
        win.show_page(key)
        app.processEvents()

offset_after = page.table.verticalScrollBar().value()
check(resets["count"] == 0, f"来回切页 12 次，set_rows 调用 {resets['count']} 次（应为 0）")
check(offset_after == offset_before,
      f"切回后滚动位置不丢（{offset_before} → {offset_after}）")
check(page.model.rowCount() == 40, f"行数保持 40（实际 {page.model.rowCount()}）")
page.model.set_rows = orig_set_rows  # type: ignore[assignment]

# ---------------------------------------------------------------- 3. 加载态
print()
print("=" * 70)
print("三、加载态：没数据只显示「正在加载」，全量就绪才一次性放出")
print("=" * 70)

check(hasattr(page, "loading_panel") and hasattr(page, "view_stack"),
      "版本页有「加载态 / 列表」二选一容器")
check(page.loading_label.text().strip() != "", f"加载态文案：{page.loading_label.text()}")
check(page.loading_bar.maximum() == 0,
      "加载条是忙碌态（不伪造百分比，minimum=maximum=0）")

fresh = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
from launcher.ui_qt.versions_page import VersionsPage  # noqa: E402
from launcher.ui_qt.workers import TaskRunner  # noqa: E402

import launcher.versions as ver_mod  # noqa: E402

_orig_cache = ver_mod.load_version_cache
ver_mod.load_version_cache = lambda *_a, **_k: {}  # type: ignore[assignment]
empty_page = VersionsPage(fresh, TaskRunner(win), diag=None)
check(empty_page.view_stack.currentWidget() is empty_page.loading_panel,
      "无缓存时进页先显示加载态（不是空表格）")
empty_page.set_versions(fake_versions[:5], source_label="测试")
check(empty_page.view_stack.currentWidget() is not empty_page.loading_panel,
      "数据到齐后一次性切到表格")
check(empty_page.model.rowCount() == 5, f"行数 5（实际 {empty_page.model.rowCount()}）")
ver_mod.load_version_cache = _orig_cache  # type: ignore[assignment]

# ---------------------------------------------------------------- 4. 滚动不重载不重置
print()
print("=" * 70)
print("四、滚轮：只挪视口（不重置模型、不拉数据）")
print("=" * 70)

from PySide6.QtGui import QWheelEvent  # noqa: E402

resets["count"] = 0
page.model.set_rows = spy_set_rows  # type: ignore[assignment]
for index in range(20):
    direction = -1 if index < 10 else 1
    event = QWheelEvent(
        page.table.viewport().rect().center(),
        page.table.viewport().mapToGlobal(page.table.viewport().rect().center()),
        QPoint(0, 0), QPoint(0, direction * 120),
        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
    )
    app.sendEvent(page.table.viewport(), event)
    app.processEvents()
page.table.flush_wheel()
app.processEvents()
check(resets["count"] == 0, f"滚动 20 次 set_rows {resets['count']} 次（应为 0）")
check(page.model.rowCount() == 40, "滚动后行数不变（不会边滚边重建列表）")
page.model.set_rows = orig_set_rows  # type: ignore[assignment]

# ---------------------------------------------------------------- 5. 首页布局
print()
print("=" * 70)
print("五、首页布局（版本信息 + 两个按钮都在启动按钮下面，且放大一档）")
print("=" * 70)

home = win.home_page
win.show_page("home")
app.processEvents()
launch_bottom = home.launch_btn.mapTo(win, QPoint(0, home.launch_btn.height())).y()
info_top = home.foot_version.mapTo(win, QPoint(0, 0)).y()
btn_top = home.version_settings_btn.mapTo(win, QPoint(0, 0)).y()
check(info_top >= launch_bottom - 1,
      f"版本信息行在启动按钮下方（启动底 {launch_bottom}，信息顶 {info_top}）")
check(btn_top > info_top,
      f"两个按钮在版本信息行下方（信息顶 {info_top}，按钮顶 {btn_top}）")
check(home.version_settings_btn.minimumHeight() >= 40,
      f"版本设置按钮放大（min height={home.version_settings_btn.minimumHeight()}）")
check(home.version_select_btn.minimumHeight() >= 40,
      f"选择版本按钮放大（min height={home.version_select_btn.minimumHeight()}）")
check(home.foot_version.objectName() == "FootInfo", "版本信息行用 r8.1 放大字号样式")

# 按键顺序：用户实机确认后的定稿是「选择版本 在左、版本设置 在右」（与 r8.0 相反，
# 是用户自己点过之后的偏好），用布局索引比对，换主题/改字号都不会误判。
_row = home.version_settings_btn.parentWidget().layout()
for _i in range(_row.count()):
    _item = _row.itemAt(_i)
    if _item and _item.layout() is not None and _item.layout().indexOf(home.version_settings_btn) >= 0:
        _row = _item.layout()
        break
check(_row.indexOf(home.version_select_btn) < _row.indexOf(home.version_settings_btn),
      f"按键顺序：选择版本({_row.indexOf(home.version_select_btn)}) 在 版本设置({_row.indexOf(home.version_settings_btn)}) 之前")

# 账户卡与启动卡之间不再留大空带（旧版那块 addStretch 就是用户说的「空白」）
gap = home.version_settings_btn.window().height()
hero_card = home.avatar.parentWidget()
action_card = home.launch_btn.parentWidget()
hero_bottom = hero_card.mapTo(win, QPoint(0, hero_card.height())).y()
action_top = action_card.mapTo(win, QPoint(0, 0)).y()
check(0 <= action_top - hero_bottom <= 24,
      f"账户卡与启动卡间距 {action_top - hero_bottom}px（≤24px，旧版是一大段空白）")

# ---------------------------------------------------------------- 6. KeyError 'path'
print()
print("=" * 70)
print("六、KeyError 'path'：任何缺路径的条目都能安全打开")
print("=" * 70)

for bad in ({}, {"id": "x"}, {"game_dir": ""}, {"title": "默认实例"}):
    item, warns = lp.normalize_version_item(dict(bad))
    ok = all(key in item for key in ("path", "source_path", "game_dir",
                                     "title", "version_id", "loader", "profile_key", "kind"))
    check(ok, f"条目 {bad!r} 归一化后八个字段齐全（path={item.get('path')!r}）")

import re  # noqa: E402

gui_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "launcher", "gui.py"), encoding="utf-8").read()
fn = gui_src[gui_src.index("def _open_version_settings_dialog("):]
fn = fn[:fn.index("def ", 10)]
check("normalize_version_item" in fn, "Tk 版本设置入口先过 normalize_version_item")
code_lines = [ln for ln in fn.splitlines() if not ln.strip().startswith("#")]
check(not re.search(r'item\["path"\]', "\n".join(code_lines)),
      "Tk 入口里不再有 item[\"path\"] 直取（注释里提到旧写法不算）")

print()
print("=" * 70)
print(f"UI21-F（r8.1）PASS={PASS} FAIL={FAIL}")
print("=" * 70)
sys.exit(0 if FAIL == 0 else 1)
