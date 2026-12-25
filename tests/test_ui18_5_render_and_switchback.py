"""UI18.1.2：渲染管线（脏标记/合并帧/分层/图片缓存）+ 切走切回一致性 的无头测试。

不创建真实 Tk 窗口（云端 Xvfb + Tk 8.6 会 XCB abort），用 MagicMock 记录调用。
"""
import os
import sys
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import gui  # noqa: E402
from launcher import render_pipeline as rp  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


# ---------------- 1. 帧调度：多次 mark_dirty 合并成一帧 ----------------
scheduled = []
rendered = []


def make_pipeline(mode="standard"):
    p = rp.RenderPipeline(mode=mode, renderer=lambda regions, meta: rendered.append((sorted(regions), meta)),
                          schedule=lambda delay, cb: scheduled.append((delay, cb)))
    return p


rendered.clear()
scheduled.clear()
pipe = make_pipeline()
for _ in range(5):
    pipe.mark_dirty("content", "log")
check(len(scheduled) == 1, "同帧内 5 次 mark_dirty 只排一次定时器")
check(pipe.coalesced == 4, f"合并计数正确（coalesced={pipe.coalesced}）")
delay, callback = scheduled.pop()
check(delay == pipe.coalesce_ms, f"合并窗口等于模式配置（{delay}ms）")
callback()
check(len(rendered) == 1, "定时器触发后只真正渲染一帧")
check(pipe.frames == 1, "帧计数 +1")

# 无脏标记时定时器不产生空帧
pipe._on_timer()
check(len(rendered) == 1, "无脏标记时定时器不渲染空帧")

# ---------------- 2. flush：切页首帧立即渲染 ----------------
rendered.clear()
scheduled.clear()
pipe = make_pipeline()
ok = pipe.flush("content", reason="page_switch")
check(ok is True and len(rendered) == 1, "flush 立即渲染一帧（切页首帧不空白）")
check(rendered[0][0] == ["content"], "flush 只渲染指定层（切页不重绘背景）")
check(rendered[0][1]["reason"] == "page_switch", "帧元数据带切页原因，便于日志")

# ---------------- 3. 模式策略 ----------------
standard = rp.RenderPipeline(mode="standard", schedule=lambda d, cb: None)
standard.mark_dirty("background", "x")
check("background" in standard._resolve_regions(), "标准模式会画背景层")
perf = rp.RenderPipeline(mode="performance", schedule=lambda d, cb: None)
perf.mark_dirty("background", "x")
check("background" not in perf._resolve_regions(), "低配模式跳过背景层（减少解码）")
compat = rp.RenderPipeline(mode="compatibility", schedule=lambda d, cb: None)
compat.mark_dirty("overlay", "x")
regions = compat._resolve_regions()
check("content" in regions and "overlay" in regions, "兼容模式在切页时补一次整屏内容重绘")
check(rp.mode_behavior("compatibility")["full_redraw_on_switch"] is True, "兼容模式标记为整屏重绘")
check(rp.mode_behavior("performance")["coalesce_ms"] > rp.mode_behavior("standard")["coalesce_ms"],
      "低配模式合并窗口更长，减少帧数")
light = rp.RenderPipeline(mode="light_list", schedule=lambda d, cb: None)
check(light.coalesce_ms == 200, "轻量列表模式合并窗口 200ms")

# ---------------- 4. 暂停 / 恢复 ----------------
scheduled.clear()
pipe = make_pipeline()
pipe.pause()
pipe.mark_dirty("content", "scroll")
delay, cb = scheduled.pop()
cb()
check(pipe.frames == 0 and pipe.paused_skipped == 1, "滚动/缩放暂停期间不渲染，只记跳过次数")
check(pipe.dirty_regions() == ("content",), "暂停期间脏标记保留")
resume_scheduled = []
pipe.schedule = lambda d, cb2: resume_scheduled.append((d, cb2))
pipe.resume()
check(len(resume_scheduled) == 1 and resume_scheduled[0][0] == 0, "恢复后立刻排一帧补齐")

# ---------------- 5. 递归保护 ----------------
deep = []


def renderer_marks_dirty(regions, meta):
    deep.append(meta["pass"])
    if len(deep) < 10:
        # 渲染过程中再次置脏：应追加有限遍数，不能死循环
        pipe_ref.mark_dirty("content", "during_render")


pipe_ref = rp.RenderPipeline(mode="standard", renderer=renderer_marks_dirty, schedule=lambda d, cb: None)
pipe_ref.mark_dirty("content", "start")
pipe_ref.flush("content")
check(len(deep) <= rp.MAX_CONSECUTIVE_PASSES, f"渲染中再置脏最多追加到 {rp.MAX_CONSECUTIVE_PASSES} 遍（实际 {len(deep)}）")
check(pipe_ref.frames == 1, "追加遍数仍算同一帧，不重复计帧")

# ---------------- 6. 分层缓冲一次性提交 ----------------
order = []
buffer = rp.LayerBuffer()
buffer.queue("overlay", lambda: order.append("overlay"))
buffer.queue("content", lambda: order.append("content"))
buffer.queue("background", lambda: order.append("background"))
buffer.commit()
check(order == ["background", "content", "overlay"], f"提交顺序固定 背景→内容→浮层（{order}）")
check(buffer.batches == 1 and buffer.stats()["pending"] == 0, "一帧只提交一次并清空队列")

bad = rp.LayerBuffer()


def boom():
    raise RuntimeError("layer fail")


bad.queue("content", boom)
bad.queue("content", lambda: order.append("after_error"))
bad.commit()
check("after_error" in order, "单层异常不阻断其它层")


# ---------------- 7. 背景离屏缓冲 ----------------
back = rp.PageBackBuffer()
check(not back.hit("home", ("k",)), "未贴过时背景缓冲未命中")
back.store("home", ("k",), object(), item_id=1)
check(back.hit("home", ("k",)), "同尺寸同参数命中背景缓冲（切页不重绘背景）")
check(not back.hit("home", ("k2",)), "尺寸/参数变化时不命中")

# ---------------- 8. 尺寸量化 ----------------
check(rp.quantize_size(1180, 720) == (1216, 768), "1180x720 量化到 64 桶（1216x768）")
check(rp.quantize_size(1181, 723) == rp.quantize_size(1180, 720), "差几个像素仍落同一桶，不重缩放背景")
check(rp.quantize_size(1, 1) == (64, 64), "极小尺寸也至少一桶，避免 0 尺寸")

# ---------------- 9. 图片引用缓存 ----------------
calls = []


def factory():
    calls.append(1)
    return object()


cache = rp.ImageRefCache()
first = cache.get_or_create(("loader", "fabric", 48), factory)
second = cache.get_or_create(("loader", "fabric", 48), factory)
check(first is second and len(calls) == 1, "同 key 同尺寸只创建一次 PhotoImage")
check(cache.hits == 1 and cache.misses == 1, f"命中/未命中计数正确 {cache.stats()}")
none_cache = rp.ImageRefCache()
none_cache.get_or_create(("x",), lambda: None)
check(len(none_cache) == 0, "工厂返回 None 不写入缓存（下次仍会重试）")

# ---------------- 10. GUI 侧接线（mock app） ----------------
def make_app(pages=("home", "versions", "resources", "accounts", "personalize", "settings",
                   "instances", "mods")):
    app = gui.LauncherApp.__new__(gui.LauncherApp)
    app.root = MagicMock()
    app.render_mode = "standard"
    app._perf_mode = False
    app.current_page = "home"
    app.pages = {key: MagicMock() for key in pages}
    app.page_canvases = {key: MagicMock() for key in pages}
    app.page_inners = {key: MagicMock() for key in pages}
    app.page_window_ids = {key: 1 for key in pages}
    app.page_rails = {key: None for key in pages}
    app.nav_buttons = {key: MagicMock() for key, _t in gui.NAV_ITEMS}
    app.diag = MagicMock()
    app.render_stats = {"mode": "standard", "page_switches": 0, "last_page": "",
                        "last_switch_ms": 0.0, "last_widget_count": 0,
                        "last_version_rows": 0, "last_list_items": 0,
                        "last_repaint_pumped": False}
    app.image_refs = rp.ImageRefCache()
    app.layer_buffer = rp.LayerBuffer()
    app.back_buffer = rp.PageBackBuffer()
    app.render_pipeline = rp.RenderPipeline(mode="standard", renderer=lambda r, m: None,
                                            schedule=lambda d, cb: None)
    app._count_widgets = lambda page: 7
    app._update_render_stats_label = MagicMock()
    app._hide_download_panel_if_visible = MagicMock()
    app._sync_scroll_page_height = MagicMock()
    app._redraw_page_now = MagicMock()
    app._schedule_bg_apply = MagicMock()
    app._pump_page_repaint = MagicMock(return_value=True)
    app._refresh_home_page = MagicMock()
    app._render_version_cards = MagicMock()
    app._maybe_check_mod_updates_on_page = MagicMock()
    app.version_all_versions = []
    return app


app = make_app()
app._show_page("home")
check(app.render_pipeline.frames >= 1, "切页通过渲染管线产生至少一帧")
check(app.image_refs is not None and app.back_buffer is not None, "GUI 持有图片缓存与背景缓冲")

# 内容层刷新先于主动绘制（首帧就是新内容）
events = []
app = make_app()
app._refresh_home_page = lambda light=False: events.append(("refresh", light))
app._pump_page_repaint = lambda key, reason="": (events.append(("pump", reason)), True)[1]
app.render_pipeline = rp.RenderPipeline(mode="standard",
                                        renderer=lambda regions, meta: app._render_regions(regions, meta),
                                        schedule=lambda d, cb: None)
app._show_page("home")
check(events and events[0][0] == "refresh", "首次进入首页先刷新内容")
check(any(kind == "pump" for kind, *_rest in events), "刷新后立即主动绘制")

# ---------------- 11. 切回一致性 ----------------
app = make_app()
for key in ("home", "versions"):
    app._show_page(key)
home_id = id(app.pages["home"])
widget_counts = []
for _ in range(10):
    app._show_page("home")
    app._show_page("versions")
    app._show_page("home")
    widget_counts.append(app._count_widgets(app.pages["home"]))
check(id(app.pages["home"]) == home_id, "10 轮切走切回后首页仍是同一对象（未重建）")
check(len(set(widget_counts)) == 1, f"10 轮切走切回控件数不变（{set(widget_counts)}）")
check("home" in app._page_shown_once, "记录已显示页面，切回走轻量刷新")

# 切回首页走 light=True，不会清空账户表单
app = make_app()
app._show_page("home")
app._show_page("versions")
app._show_page("home")
light_flags = [call.kwargs.get("light") for call in app._refresh_home_page.call_args_list]
check(light_flags and light_flags[-1] is True, f"切回首页使用轻量刷新（light={light_flags}）")

# 滚动位置恢复
app = make_app()
app.page_canvases["home"].yview.return_value = (0.42, 1.0)
app._remember_page_scroll("home")
check(app._page_scroll_state.get("home") == 0.42, "离开页面时记录滚动位置")
app._restore_page_scroll("home")
check(app.page_canvases["home"].yview_moveto.called, "切回时恢复滚动位置")

# 一致性日志字段
app = make_app()
app._show_page("versions")
app._show_page("home")
app._show_page("versions")
kinds = [call.args[1] if len(call.args) > 1 else "" for call in app.diag.write.call_args_list]
check("切页一致性" in kinds, "切回时写「切页一致性」日志")
consistency = [call.kwargs for call in app.diag.write.call_args_list if len(call.args) > 1 and call.args[1] == "切页一致性"]
check(consistency and "same_page_object" in consistency[0], "一致性日志包含 same_page_object")
check(consistency and consistency[0].get("diffs") == "无差异", "一致时差异字段为「无差异」")

# ---------------- 12. 静态检查：不再有 Motion 驱动整屏重绘 ----------------
gui_path = os.path.join(ROOT, "launcher", "gui.py")
source = open(gui_path, "r", encoding="utf-8").read()
check('bind("<Motion>"' not in source, "无 <Motion> 绑定（鼠标移动不承担整屏重绘）")
check("def _mark_render(" in source and "def _render_regions(" in source, "GUI 内建脏标记与分层渲染入口")
check("render_pipeline.LayerBuffer()" in source and "render_pipeline.PageBackBuffer()" in source,
      "GUI 使用分层缓冲与背景离屏缓冲")
check("def _log_page_consistency(" in source, "GUI 提供切页一致性日志钩子")
check("self._page_shown_once" in source, "GUI 区分首次进入与切回")
check("light=shown_before" in source, "切回页面走轻量刷新")
mousewheel = source[source.index("def _on_mousewheel("):source.index("def _show_page(")]
# r6 最终口径：滚轮/滚动条只滚动已加载内容，不标脏、不泵帧、不触发网络/分页/刷新。
check("_mark_render(" not in mousewheel, "r6 滚轮不再登记渲染脏标记（避免后端刷渲染帧日志）")
check("_pump_page_repaint" not in mousewheel and "_render_regions" not in mousewheel,
      "r6 滚轮不触发切页绘制泵或渲染区域")
check("_load_online_resources" not in mousewheel and "_goto_online_page" not in mousewheel,
      "r6 滚轮不触发在线加载/分页")
check("_redraw_page_now" not in mousewheel, "r6 滚轮路径不直接整页重绘")

# 诊断：--check 报告渲染管线与 Qt 环境
diag_source = open(os.path.join(ROOT, "launcher", "diagnostics.py"), "r", encoding="utf-8").read()
check("帧调度：已启用" in diag_source, "--check 报告「渲染管线是否启用帧调度」")
check("Motion 驱动的全量重绘：否" in diag_source, "--check 报告「是否有 Motion 驱动的全量重绘」")
check("def qt_environment_report(" in diag_source, "--check 含 Qt 环境段")

print()
if FAILURES:
    print(f"UI18.1.2 渲染管线/切回一致性测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_2_RENDER_PIPELINE_AND_SWITCHBACK_ALL_PASSED")
