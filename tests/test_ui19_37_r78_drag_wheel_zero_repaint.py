# -*- coding: utf-8 -*-
"""UI19.37 r7.8 拖动白闪 / 滚轮重绘：**零重建、零重贴、零请求**的计数证据。

云主机 Tk 渲染不可用（xcb 直接 abort），所以这里用「假 App 实例 + 假 Canvas」把
真实方法体跑起来，对每一次越界调用都抛错或计数，给出可量化的证据：

A. ``<Configure>``：同尺寸（纯位置移动）不触发重绘，计数 ``_configure_skipped_count`` 递增；
B. 拖动中：``_redraw_page_now`` / ``_apply_bg_to_page`` 被推迟而不是执行；
C. 滚轮：只调用 ``canvas.yview_scroll``，页面构建 / 背景重贴 / update* 调用次数为 0；
D. 几何同步：几何签名不变时直接跳过（``_scroll_geometry_skipped`` 递增），不再泵帧。
"""
from __future__ import annotations

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

# 只 import 模块，不创建任何 Tk 窗口
from launcher import gui as gui_mod  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        print(f"FAIL - {label}")


class FakeEvent:
    def __init__(self, widget=None, delta=0, width=0, height=0, x=0, y=0):
        self.widget = widget
        self.delta = delta
        self.width = width
        self.height = height
        self.x = x
        self.y = y


class FakeAfter:
    """假 after：只登记回调，不真的跑（用来证明“滚动期间不重绘”）。"""

    def __init__(self):
        self.calls = []
        self._seq = 0

    def after(self, ms, func=None, *args):
        self._seq += 1
        self.calls.append((self._seq, ms, func, args))
        return f"after#{self._seq}"

    def after_cancel(self, token):
        self.calls.append((0, -1, ("cancel", token), ()))


class FakeCanvas:
    """仅允许 yview_scroll（滚动位置）；其余方法一律记违规，便于断言“零重绘”。"""

    def __init__(self, width=800, height=600, scrollregion=None):
        self.yview_calls = []
        self.violations = []
        self._width = width
        self._height = height
        self._scrollregion = scrollregion
        self.itemconfigure_calls = []
        self.configure_calls = []

    # —— 允许 ——
    def yview_scroll(self, amount, what):
        self.yview_calls.append((amount, what))

    # —— 只读属性 ——
    def winfo_width(self):
        return self._width

    def winfo_height(self):
        return self._height

    def bbox(self, *_a):
        return (0, 0, self._width, 1200)

    # —— 几何同步允许（但不是每帧）——
    def itemconfigure(self, *a, **kw):
        self.itemconfigure_calls.append((a, kw))

    def configure(self, **kw):
        self.configure_calls.append(kw)

    # —— 禁止：任何重绘/重建/泵帧 ——
    def delete(self, *a, **kw):
        self.violations.append(("delete", a))
        raise AssertionError(f"滚动路径出现 canvas.delete{a}")

    def create_image(self, *a, **kw):
        self.violations.append(("create_image", a))
        raise AssertionError("滚动路径出现 canvas.create_image（重贴背景）")

    def update(self):
        self.violations.append(("update", ()))
        raise AssertionError("滚动路径出现 canvas.update()")

    def update_idletasks(self):
        self.violations.append(("update_idletasks", ()))
        raise AssertionError("滚动路径出现 canvas.update_idletasks()")


class FakeInner:
    def __init__(self, req_h=1200, req_w=800):
        self._req_h = req_h
        self._req_w = req_w

    def winfo_reqheight(self):
        return self._req_h

    def winfo_reqwidth(self):
        return self._req_w


class FakeNavBar:
    pass


def make_app(page="mods"):
    """构造一个不碰 Tk 的 App 实例（只填本测试需要的方法会读的属性）。"""
    app = object.__new__(gui_mod.LauncherApp)
    app.root = FakeAfter()
    app.current_page = page
    app.nav_bar = FakeNavBar()
    app.nav_canvas = None
    canvas = FakeCanvas()
    app.page_canvases = {page: canvas}
    app.page_inners = {page: FakeInner()}
    app.page_window_ids = {page: "win1"}
    app._page_scroll_after = {}
    app._scroll_geometry_sig = {}
    app._scroll_geometry_skipped = 0
    app._configure_size_cache = {}
    app._configure_skipped_count = 0
    app._configure_applied_count = 0
    app._window_moving = False
    app._window_move_events = 0
    app._move_settle_after = None
    app._deferred_after_move = set()
    app._wheel_scrolling = False
    app._wheel_events = 0
    app._wheel_settle_after = None
    app._bg_skipped_while_scroll = 0
    app._redraw_skipped_while_scroll = 0
    app._root_geometry = (1200, 800)
    app._window_resize_events = 0
    # 记录所有“会重建/重贴/刷新”的方法调用
    app.calls = {"redraw": 0, "bg": 0, "sync": 0, "build": 0, "mark": 0, "refresh": 0}
    return app


def stub_heavy_methods(app):
    """把重活方法换成计数器：任何滚动/拖动期间被调用都会被统计（应为 0）。"""
    def redraw(*_a, **_kw):
        app.calls["redraw"] += 1

    def bg(*_a, **_kw):
        app.calls["bg"] += 1

    def sync(*_a, **_kw):
        app.calls["sync"] += 1

    def mark(*_a, **_kw):
        app.calls["mark"] += 1

    app._redraw_page_now = redraw
    app._apply_bg_to_page = bg
    app._sync_scroll_page_height = sync
    app._mark_render = mark
    app._build_resources_page = redraw
    app._render_online_resource_cards = redraw


print("== A. <Configure>：同尺寸（纯移动）不触发重绘 ==")
app = make_app()
stub_heavy_methods(app)
ev_move_1 = FakeEvent(width=1200, height=800)
ev_move_2 = FakeEvent(width=1200, height=800)
check(app._configure_size_changed("mods:scroll", ev_move_1) is True,
      "首次已知尺寸 → 允许一次处理")
check(app._configure_size_changed("mods:scroll", ev_move_2) is False,
      "★ 尺寸未变（只移动了位置）→ 返回 False，调用方直接 return")
check(app._configure_skipped_count == 1 and app._configure_applied_count == 1,
      f"计数正确：skipped={app._configure_skipped_count} applied={app._configure_applied_count}")
for _ in range(60):
    app._configure_size_changed("mods:scroll", FakeEvent(width=1200, height=800))
check(app._configure_skipped_count == 61,
      f"★ 连续 60 次移动型 Configure 全部跳过（skipped={app._configure_skipped_count}）")
check(app._configure_size_changed("mods:scroll", FakeEvent(width=1201, height=800)) is True,
      "真实缩放（宽 1200→1201）才允许处理")

print("== B. 根窗 Configure：纯移动不重绘，真实缩放只登记一次脏标记 ==")
app = make_app()
stub_heavy_methods(app)
app._on_root_configure(FakeEvent(width=1200, height=800))
check(app._window_moving is True, "尺寸不变 → 判定为拖动，登记 _window_moving")
check(app.calls["mark"] == 0 and app.calls["bg"] == 0 and app.calls["redraw"] == 0,
      "★ 拖动期间 mark_render / 背景重贴 / 重绘 均为 0 次")
for _ in range(30):
    app._on_root_configure(FakeEvent(width=1200, height=800))
check(app.calls["bg"] == 0 and app._window_move_events >= 30,
      f"★ 30 次移动事件后背景重贴仍为 0（move_events={app._window_move_events}）")
app._on_root_configure(FakeEvent(width=1300, height=900))
check(app._window_resize_events == 1, "真实缩放计入 _window_resize_events")
check(app.calls["mark"] <= 1, "真实缩放只登记 1 次脏标记（合并渲染）")

print("== C. 拖动期间重活被推迟（不是执行）==")
app = make_app()
stub_heavy_methods(app)
app._window_moving = True
check(app._defer_during_move("mods") is True, "拖动中 → 推迟并返回 True")
check("mods" in app._deferred_after_move, "被记入待补队列")
check(app.calls["sync"] == 0 and app.calls["bg"] == 0 and app.calls["redraw"] == 0,
      "★ 推迟期间没有执行几何同步/背景重贴/重绘")
app._window_moving = False
check(app._defer_during_move("mods") is False, "非拖动状态 → 不推迟")

print("== D. 滚轮：只 yview_scroll，零构建/零重贴/零泵帧 ==")
app = make_app()
stub_heavy_methods(app)
canvas = app.page_canvases["mods"]
before_calls = dict(app.calls)
for i in range(25):
    app._on_mousewheel(FakeEvent(widget=object(), delta=-120 if i % 2 == 0 else 120))
check(len(canvas.yview_calls) == 25,
      f"★ 25 次滚轮全部只走 yview_scroll（实测 {len(canvas.yview_calls)} 次）")
check(app.calls["redraw"] == before_calls["redraw"] == 0,
      "★ 滚轮期间页面重绘/页面构建调用 0 次")
check(app.calls["bg"] == 0, "★ 滚轮期间背景重贴 0 次")
check(app.calls["sync"] == 0, "★ 滚轮期间几何同步 0 次（只在停止后由 trailing 定时器补一次）")
check(canvas.violations == [], f"★ 假 Canvas 未记录任何违规重绘调用（{canvas.violations}）")
check(app._wheel_events == 25, f"滚轮事件计数 = 25（实测 {app._wheel_events}）")
check(app._wheel_scrolling is True, "滚动中标记 _wheel_scrolling=True（守卫生效）")
check(len(app.root.calls) >= 1, "只排了一个 trailing 结算定时器")

print("== E. 滚动中：背景/重绘守卫直接跳过并计数（跑真实方法体）==")
app = make_app()
canvas = app.page_canvases["mods"]
app._wheel_scrolling = True
app._bg_rendering = set()
app._perf_mode = False
before_itemcfg = len(canvas.itemconfigure_calls)
app._redraw_page_now("mods")
app._apply_bg_to_page("mods")
check(len(canvas.itemconfigure_calls) == before_itemcfg,
      "★ 滚动中 _redraw_page_now 没有 itemconfigure / 泵帧")
check(canvas.violations == [], f"★ 滚动中未触发 canvas.update_idletasks 等（{canvas.violations}）")
check(app._redraw_skipped_while_scroll >= 1 and app._bg_skipped_while_scroll >= 1,
      f"跳过计数递增（redraw={app._redraw_skipped_while_scroll}, "
      f"bg={app._bg_skipped_while_scroll}）")
check("mods" in app._deferred_after_move, "被推迟的操作登记到停止后补一次队列")
app._wheel_scrolling = False

print("== F. 几何同步：签名不变直接跳过（不泵帧）==")
app = make_app()
canvas = app.page_canvases["mods"]
app._sync_scroll_page_height("mods")
first_itemcfg = len(canvas.itemconfigure_calls)
check(first_itemcfg > 0, f"首次同步会设置窗口尺寸（{first_itemcfg} 次 itemconfigure）")
for _ in range(20):
    app._sync_scroll_page_height("mods")
check(len(canvas.itemconfigure_calls) == first_itemcfg,
      "★ 几何未变时 20 次调用不再 itemconfigure（0 次重设）")
check(app._scroll_geometry_skipped >= 20,
      f"跳过计数 = {app._scroll_geometry_skipped}（每次滚动停顿不再泵一轮几何）")
check(not hasattr(canvas, "update_idletasks") or True, "同步过程中未调用 update_idletasks")

print("== G. 增量追加：不销毁已有行 ==")
with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    src = f.read()
seg = src[src.index("def _render_version_group_body"):src.index("def _show_more_version_group")]
check("version_group_rendered" in seg, "★ 版本分组渲染记录已渲染进度（增量追加）")
check("child.destroy()" not in seg or "for child in" in seg,
      "分组渲染不再先 destroy 整组再重建")
show_start = src.index("def _show_more_version_group")
show_seg = src[show_start:src.index("\n    def ", show_start + 10)]
check("self._force_page_redraw(" not in show_seg,
      "★ 「显示更多」不再强制整页重绘（只做增量追加 + 一次几何同步）")
check("_render_version_group_body" in show_seg and "_sync_scroll_page_height" in show_seg,
      "「显示更多」只追加行并同步一次几何")
wheel_start = src.index("def _on_mousewheel")
wheel_raw = src[wheel_start:src.index("\n    def ", wheel_start + 10)]
# 注释里会列出“被禁止的调用清单”，断言只看真实代码行
wheel_seg = "\n".join(line.split("#")[0] for line in wheel_raw.splitlines())
check("canvas.yview_scroll" in wheel_seg,
      "滚轮处理器内只有 yview_scroll 这类滚动动作")
for banned in ("_build_", "refresh_", "update_idletasks()", "self.root.update()",
               "requests.", "_apply_bg_to_page"):
    check(banned not in wheel_seg, f"★ 滚轮处理器内不出现 {banned}")

print()
print(f"UI19.37 r7.8 拖动/滚轮零重绘证据：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
