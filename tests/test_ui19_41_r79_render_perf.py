# -*- coding: utf-8 -*-
"""UI19.41 r7.9：切页 / 滚轮 / 拖动 的渲染性能四条硬措施 + 计数证据。

用户问题：别的启动器（PCL 等）按键切页、滚轮滑动都顺滑、不卡、不像这边会闪一下白。

根因：PCL 是 WPF 合成渲染，窗口拖动是整块位图搬运，内容不重绘；Tk 没有合成层，
每次移动/切页都要重新申请绘制，再叠上「Tk 默认底（系统灰/白）」，就是闪白 + 空带。

本测试用**假控件 + 假调度器**统计真实调用次数（不创建 Tk 根窗口，云主机 Tk 会 abort）：

A  页面预建 + tkraise：切页 10 次 → 页面构建 0 次、destroy 0 次、grid/grid_remove 各 10 次；
B  底色：全仓 tk.Frame/Canvas/Label/Button/Toplevel 构造都必须显式 bg（输入类控件白名单），
   根窗口与 _theme_toplevel 都设 PALETTE 底色；
C  滚动只改偏移：滚 20 次 → yview_scroll 20 次、页面重建 0、网络 0、背景重绘 0、
   合并后 scrollregion 更新 ≤1 次；滚轮处理函数末尾必须 return "break"；
D  拖动合并：纯移动（宽高不变）10 次 → 重绘 0；改尺寸 5 次 → 合并成 1 帧（RenderPipeline）；
E  背景尺寸缓存：同一尺寸第二次直接命中缓存，不重新解码。
"""
from __future__ import annotations

import ast
import io
import os
import re
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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


GUI = os.path.join(ROOT, "launcher", "gui.py")
source = io.open(GUI, encoding="utf-8").read()
home_src = source[source.index("def _build_home_page("):source.index("def _build_resources_page(", source.index("def _build_home_page("))]


# ============ 假调度器 / 假控件 ============
class FakeScheduler:
    """只登记定时器，不自动执行；由测试决定何时推进（模拟真实 after 的合并行为）。"""

    def __init__(self) -> None:
        self.timers: dict[int, tuple[int, object]] = {}
        self._n = 0
        self.scheduled_delays: list[int] = []

    def after(self, ms, fn=None):
        self._n += 1
        self.timers[self._n] = (int(ms), fn)
        self.scheduled_delays.append(int(ms))
        return self._n

    def after_idle(self, fn=None):
        return self.after(0, fn)

    def after_cancel(self, tid):
        self.timers.pop(tid, None)

    def fire_all(self):
        fired = 0
        while self.timers:
            tid = sorted(self.timers)[0]
            _ms, fn = self.timers.pop(tid)
            if fn is not None:
                fn()
            fired += 1
            if fired > 200:  # 防御死循环
                break
        return fired


class FakeFrame:
    """记录显隐与销毁；winfo_manager 模拟已 grid 的页面。"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.visible = True
        self.destroyed = 0
        self.grid_calls = 0
        self.remove_calls = 0

    def winfo_manager(self):
        return "grid" if self.visible else ""

    def grid_remove(self):
        self.remove_calls += 1
        self.visible = False

    def grid(self, *a, **k):
        self.grid_calls += 1
        self.visible = True
        return self

    def tkraise(self, *a, **k):
        return self

    def destroy(self):
        self.destroyed += 1

    def configure(self, *a, **k):
        return None

    def winfo_children(self):
        return []


class FakeCanvas:
    def __init__(self, name: str) -> None:
        self.name = name
        self.scroll_calls: list[int] = []
        self.scrollregion_updates = 0
        self.bbox_calls = 0

    def yview_scroll(self, n, what):
        self.scroll_calls.append(int(n))

    def yview(self, *a):
        return (0.0, 1.0)

    def bbox(self, _tag):
        self.bbox_calls += 1
        return (0, 0, 100, 1000)

    def configure(self, **kw):
        if "scrollregion" in kw:
            self.scrollregion_updates += 1

    def winfo_width(self):
        return 800

    def winfo_height(self):
        return 600

    def winfo_reqwidth(self):
        return 800


def make_app():
    from launcher import gui as gui_mod

    app = object.__new__(gui_mod.LauncherApp)
    app.root = FakeScheduler()
    app.pages = {k: FakeFrame(k) for k in ("home", "versions", "instances", "resources")}
    app.page_canvases = {k: FakeCanvas(k) for k in app.pages}
    app.current_page = "home"
    app._page_shown_once = {"home"}
    app._page_scroll_state = {}
    app._page_state_last = {}
    app.bg_applied_key = {}
    app._wheel_events = 0
    app._wheel_scrolling = False
    app._deferred_after_move = set()
    app._wheel_settle_after = None
    app._root_geometry = (1200, 800)
    app._window_moving = False
    app._window_move_events = 0
    app._move_settle_after = None
    app._window_resize_events = 0

    app.counters = {"build": 0, "refresh": 0, "bg": 0, "network": 0, "sync_scroll": 0}
    app._refresh_page_content = lambda key, light=False: app.counters.__setitem__(
        "refresh", app.counters["refresh"] + 1)
    app._remember_page_scroll = lambda key: None
    app._page_state_snapshot = lambda key: {}
    app._hide_download_panel_if_visible = lambda: None
    app._sync_scroll_page_height = lambda key, force=False: app.counters.__setitem__(
        "sync_scroll", app.counters["sync_scroll"] + 1)
    app._apply_bg_to_page = lambda key: (app.counters.__setitem__("bg", app.counters["bg"] + 1), True)[1]
    app._schedule_bg_apply = lambda key, immediate=False: None
    app._mark_render = lambda *a, **k: None
    app._force_page_redraw = lambda key: None
    app._redraw_page_now = lambda key: None
    app._pump_page_repaint = lambda key, why: None
    app.diag = SimpleNamespace(write=lambda *a, **k: None)
    # 页面构建函数全部替换成计数器：如果切页偷偷重建页面，计数就会 >0。
    for name in dir(gui_mod.LauncherApp):
        if name.startswith("_build_") and name.endswith("_page"):
            setattr(app, name, lambda *a, **k: app.counters.__setitem__("build", app.counters["build"] + 1))
    import types
    app._show_page = types.MethodType(gui_mod.LauncherApp._show_page, app)
    app._on_mousewheel = types.MethodType(gui_mod.LauncherApp._on_mousewheel, app)
    app._begin_wheel_scroll = types.MethodType(gui_mod.LauncherApp._begin_wheel_scroll, app)
    app._end_wheel_scroll = types.MethodType(gui_mod.LauncherApp._end_wheel_scroll, app)
    app._on_root_configure = types.MethodType(gui_mod.LauncherApp._on_root_configure, app)
    app._begin_window_move = types.MethodType(gui_mod.LauncherApp._begin_window_move, app)
    app._end_window_move = types.MethodType(gui_mod.LauncherApp._end_window_move, app)
    app.nav_bar = object()
    app.nav_canvas = None
    app.nav_buttons = {}
    app.cfg = {}
    return app


# ============ A. 切页 10 次：0 构建、0 销毁 ============
app = make_app()
order = ["versions", "resources", "instances", "home"]
for i in range(10):
    app._show_page(order[i % len(order)])
check(app.counters["build"] == 0, f"切页 10 次页面构建函数调用 = {app.counters['build']}（要求 0）")
total_destroy = sum(f.destroyed for f in app.pages.values())
check(total_destroy == 0, f"切页 10 次页面 frame destroy 次数 = {total_destroy}（要求 0）")
check(sum(f.grid_calls for f in app.pages.values()) == 10,
      f"切页 10 次 grid 显示次数 = {sum(f.grid_calls for f in app.pages.values())}")
total_remove = sum(f.remove_calls for f in app.pages.values())
check(total_remove == 12,
      f"grid_remove 只作用在「当时可见」的旧页上：3 + 9×1 = 12（实际 {total_remove}）")
visible = [k for k, f in app.pages.items() if f.winfo_manager() == "grid"]
check(visible == ["resources"],
      f"任意时刻只有当前页可见（实际可见：{visible}）")

# ============ B. 底色 ============
tree = ast.parse(source)
allowed_missing = {"Entry", "Text", "Listbox", "Spinbox", "Combobox", "Scrollbar", "PhotoImage", "StringVar", "IntVar"}
missing = []
theme_helper_line = None
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_theme_toplevel":
        theme_helper_line = node.lineno
for node in ast.walk(tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        v = node.func.value
        if isinstance(v, ast.Name) and v.id == "tk" and node.func.attr in (
                "Frame", "Canvas", "Label", "Button", "Toplevel", "Checkbutton", "Radiobutton", "Menubutton"):
            kws = {k.arg for k in node.keywords if k.arg}
            if "bg" in kws or "background" in kws:
                continue
            if node.func.attr == "Toplevel" and theme_helper_line and node.lineno >= theme_helper_line:
                continue  # 统一工厂内部构造后立即 configure(bg=...)
            missing.append((node.func.attr, node.lineno))
check(not missing, f"所有 tk 容器控件都显式设底色（缺失：{missing[:6]}）")
check('self.root.configure(bg=PALETTE["pale"])' in source, "主窗口构造时铺主题底色")
check("def _theme_toplevel(self, parent=None) -> tk.Toplevel:" in source
      and 'win.configure(bg=PALETTE["pale"])' in source,
      "弹窗统一走 _theme_toplevel 并设主题底色")
check(source.count("tk.Toplevel(") == 1,
      f"除统一工厂外不再直接 new Toplevel（直接调用 {source.count('tk.Toplevel(')} 处）")
check(source.count("self._theme_toplevel(") >= 10,
      f"弹窗改走统一工厂的调用点 = {source.count('self._theme_toplevel(')}")

# ============ C. 滚动 20 次：只改偏移 ============
app = make_app()
app.current_page = "versions"
app._page_shown_once = {"home", "versions"}
app.pages["home"].grid_calls = 0
app.pages["versions"].grid_calls = 0
build_before = app.counters["build"]
network_before = app.counters["network"]
bg_before = app.counters["bg"]
for _ in range(20):
    app._on_mousewheel(SimpleNamespace(widget=SimpleNamespace(master=None), delta=-120))
canvas = app.page_canvases["versions"]
check(len(canvas.scroll_calls) == 20, f"滚 20 次 yview_scroll 调用 = {len(canvas.scroll_calls)}")
check(app.counters["build"] == build_before, "滚动期间页面重建 0 次")
check(app.counters["network"] == network_before, "滚动期间网络请求 0 次")
check(app.counters["bg"] == bg_before, "滚动期间背景重绘 0 次")
fired = app.root.fire_all()
check(app.counters["sync_scroll"] <= 1,
      f"滚 20 次合并后 scrollregion 同步次数 = {app.counters['sync_scroll']}（要求 ≤1，定时器触发 {fired} 次）")
check(canvas.scrollregion_updates <= 1,
      f"滚 20 次 scrollregion 实际 configure 次数 = {canvas.scrollregion_updates}（要求 ≤1）")
check(len(app.root.timers) == 0, "滚动结束后没有悬挂的重复定时器")
wheel_src = source[source.index("def _on_mousewheel("):source.index("def _begin_wheel_scroll(")]
check('return "break"' in wheel_src, "滚轮处理函数末尾 return \"break\"，不冒泡到其它 Canvas")
wheel_code = "\n".join(line.split("#")[0] for line in wheel_src.splitlines())
check("yview_scroll" in wheel_code and "_build_" not in wheel_code
      and "refresh_" not in wheel_code and "destroy" not in wheel_code,
      "滚轮函数（去注释后）只调 yview_scroll，不掺页面构建/刷新/销毁")

# ============ D. 拖动：纯移动 0 重绘，改尺寸合并成 1 帧 ============
app = make_app()
app._mark_render = lambda *a, **k: app.counters.__setitem__("render", app.counters.get("render", 0) + 1)
app._schedule_bg_apply = lambda key, immediate=False: app.counters.__setitem__(
    "bg", app.counters["bg"] + 1)
for _ in range(10):
    app._on_root_configure(SimpleNamespace(width=1200, height=800))
check(app.counters.get("render", 0) == 0, "纯移动（宽高不变）10 次 → 内容重绘 0 次")
check(app.counters["bg"] == 0, "纯移动 10 次 → 背景重算 0 次")
check(app.root.timers, "纯移动只登记一个 trailing 定时器（拖动停止后补一次）")
app.root.fire_all()
check(app.counters.get("render", 0) == 0, "拖动停止后仍不重绘内容（尺寸没变）")

app = make_app()
app._mark_render = lambda *a, **k: app.counters.__setitem__("dirty", app.counters.get("dirty", 0) + 1)
app._schedule_bg_apply = lambda key, immediate=False: app.counters.__setitem__(
    "bg", app.counters["bg"] + 1)
for i in range(5):
    app._on_root_configure(SimpleNamespace(width=1200 + i + 1, height=800 + i + 1))
check(app.counters.get("dirty", 0) == 5, "改尺寸 5 次 → 只登记脏标记 5 次（不直接画）")

# RenderPipeline 把 5 次脏标记合并成 1 帧
from launcher import render_pipeline as rp  # noqa: E402

frames = {"n": 0}
sched = FakeScheduler()
pipe = rp.RenderPipeline(renderer=lambda regions, meta: frames.__setitem__("n", frames["n"] + 1),
                         schedule=sched.after, coalesce_ms=120)
for i in range(5):
    pipe.mark_dirty(rp.REGION_CONTENT, reason=f"resize:{i}")
check(len(sched.timers) == 1, f"5 次脏标记只排 1 个渲染定时器（实际 {len(sched.timers)}）")
check(sched.scheduled_delays == [120], f"合并窗口 120ms 去抖（实际 {sched.scheduled_delays}）")
sched.fire_all()
check(frames["n"] == 1, f"去抖后只渲染 1 帧（实际 {frames['n']}）")
check(pipe.coalesced >= 4, f"合并计数 coalesced = {pipe.coalesced}（5 请求合成 1 帧）")

# ============ E. 背景尺寸缓存 ============
check("self._bg_photo_cache" in source, "背景 PhotoImage 有按尺寸的字典缓存")
cache_src = source[source.index("def _apply_bg_to_page("):]
check("cached = self._bg_photo_cache.get(cache_key)" in cache_src
      and "self._bg_photo_cache[cache_key] = photo" in cache_src,
      "同尺寸命中缓存直接复用，不重复解码/缩放")
from launcher import render_pipeline as rp2  # noqa: E402
check(rp2.quantize_size(1201, 801) == rp2.quantize_size(1210, 806),
      "背景尺寸量化到 64px 桶：差几个像素不触发重新渲染")

# ============ F. 源码契约：页面在启动时一次性建好 ============
build_ui = source[source.index("def _build_ui("):source.index("def _show_page(")]
check("for key in PAGE_ORDER:" in build_ui
      and 'outer.grid(row=0, column=0, sticky="nsew")' in build_ui
      and "self.pages[key] = outer" in build_ui,
      "所有页面在启动时按 PAGE_ORDER 在同一容器 row=0/column=0 叠放预建")
check(build_ui.count("self._safe_build_page(") >= 7,
      f"启动阶段一次性建好 {build_ui.count('self._safe_build_page(')} 个页面")
check("self.pages[key].tkraise()" in source, "切页对目标页调 tkraise 提升到最上层")
show_src = source[source.index("def _show_page("):source.index("def _remember_page_scroll(")]
check("destroy(" not in show_src, "切页函数里没有任何 destroy 调用")
check("_build_" not in show_src, "切页函数里不调用任何 _build_* 构建函数")
check("other_page.grid_remove()" in show_src and "self.pages[key].grid()" in show_src,
      "切页用 other_page.grid_remove + pages[key].grid 显隐，不重建")

print(f"\nUI19.41 r7.9 渲染性能计数证据测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
