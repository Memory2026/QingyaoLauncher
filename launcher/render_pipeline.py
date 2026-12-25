"""最小渲染管线：脏标记 → 帧调度合并 → 分层重绘 + 图片引用缓存。

为什么需要它（UI18.1.2 渲染器审计结论）：
1. 旧实现没有脏标记，也没有统一帧调度：重绘散落在 ``_show_page``、``_force_page_redraw``、
   ``after(45/60/120/140)``、``<Map>``/``<Visibility>``/``<Configure>``、滚动回调等十余处，
   既重复画同一帧（卡顿），也可能整帧漏画（要鼠标碰一下才出现）。
2. ``update_idletasks()`` 只跑空闲任务，不处理 ``<Expose>`` 等绘制事件，页面 ``tkraise()`` 后
   系统把重绘排进队列，等下一次鼠标输入才处理——这就是“鼠标碰一下才刷新”的直接原因。
3. Tk 没有 GPU 合成，能做的优化只有：分层（背景/内容/浮层分开）、显隐代替重建、
   同一帧内多次请求合并、图片 PhotoImage 常驻复用。

本模块只用标准库，不依赖 Tk，可无显示测试。界面侧注入 ``renderer``（按区域重绘）与
``schedule``（通常是 ``root.after``）。
"""
from __future__ import annotations

import time
from typing import Any, Callable, Iterable

# 三个渲染层：背景只在尺寸/背景参数变化时重绘，内容承载卡片与状态，浮层是抽屉/弹窗/提示。
REGION_BACKGROUND = "background"
REGION_CONTENT = "content"
REGION_OVERLAY = "overlay"
REGIONS: tuple[str, ...] = (REGION_BACKGROUND, REGION_CONTENT, REGION_OVERLAY)

DEFAULT_COALESCE_MS = 120
# 同一帧内因脏标记再次置脏时，最多允许追加的连续渲染遍数，防止死循环。
MAX_CONSECUTIVE_PASSES = 3


def quantize_size(width: int, height: int, step: int = 64) -> tuple[int, int]:
    """把背景层尺寸量化到 step 桶：切页前后差几个像素时不重新解码/缩放背景图。"""
    step = max(1, int(step))

    def _q(value: int) -> int:
        return max(step, (max(1, int(value)) + step - 1) // step * step)

    return _q(width), _q(height)


def normalize_mode(mode: str | None) -> str:
    """把设置页的渲染模式归一；未知值回退标准模式。"""
    key = str(mode or "").strip().lower()
    return key if key in ("standard", "compatibility", "performance", "light_list") else "standard"


MODE_BEHAVIOR: dict[str, dict[str, Any]] = {
    # 标准：分层 + 增量重绘，背景层只在背景/尺寸变化时画。
    "standard": {"layered": True, "full_redraw_on_switch": False, "draw_background": True,
                 "coalesce_ms": DEFAULT_COALESCE_MS},
    # 兼容/强制刷新：切页后额外整屏重绘一次，绕过部分 Tk 增量失效问题（代价更高）。
    "compatibility": {"layered": True, "full_redraw_on_switch": True, "draw_background": True,
                      "coalesce_ms": 90},
    # 性能/低配：不画背景层、不做整屏重绘，减少图片解码与动效。
    "performance": {"layered": True, "full_redraw_on_switch": False, "draw_background": False,
                    "coalesce_ms": 160},
    # 轻量列表：保留背景以外的一切，但合并窗口更长，减少连续帧。
    "light_list": {"layered": True, "full_redraw_on_switch": False, "draw_background": True,
                   "coalesce_ms": 200},
}


def mode_behavior(mode: str | None) -> dict[str, Any]:
    return MODE_BEHAVIOR[normalize_mode(mode)]


class RenderPipeline:
    """脏标记 + 帧调度器。

    - ``mark_dirty(region, reason)``：只登记，不直接画；同一区域在合并窗口内重复登记会合并。
    - ``schedule`` 回调触发后 ``render()`` 才真正调用 ``renderer(regions)``。
    - ``flush()`` 用于切页首帧：立即渲染一次，保证“切页不空白”。
    - ``pause()/resume()`` 用于滚动、缩放等连续操作期间暂缓非必要重绘。
    """

    def __init__(
        self,
        mode: str = "standard",
        renderer: Callable[[set[str], dict[str, Any]], None] | None = None,
        schedule: Callable[[int, Callable[[], None]], Any] | None = None,
        clock: Callable[[], float] = time.perf_counter,
        coalesce_ms: int | None = None,
    ) -> None:
        self.mode = normalize_mode(mode)
        self.renderer = renderer
        self.schedule = schedule
        self.clock = clock
        self.coalesce_ms = int(coalesce_ms if coalesce_ms is not None else mode_behavior(self.mode)["coalesce_ms"])

        self._dirty: dict[str, set[str]] = {}
        self._reasons: dict[str, set[str]] = {}
        self._timer_pending = False
        self._rendering = False
        self._pause_depth = 0

        self.frames = 0
        self.requests = 0
        self.coalesced = 0
        self.paused_skipped = 0
        self.recursion_guards = 0
        self.last_frame_ms = 0.0
        self.last_regions: tuple[str, ...] = ()
        self.last_reason = ""
        self.last_render_mode = self.mode

    # ---------------- 标记 ----------------
    def mark_dirty(self, region: str = REGION_CONTENT, reason: str = "", delay_ms: int | None = None) -> None:
        region = region if region in REGIONS else REGION_CONTENT
        self.requests += 1
        if region in self._dirty:
            self.coalesced += 1
        self._dirty.setdefault(region, set()).add(reason or "unspecified")
        self._reasons.setdefault(region, set()).add(reason or "unspecified")
        if self._rendering:
            # 渲染过程中被置脏：交给当前这一帧之后的下一帧，不在此处递归。
            return
        self._ensure_scheduled(delay_ms)

    def mark_all(self, reason: str = "", delay_ms: int | None = None) -> None:
        for region in REGIONS:
            self.mark_dirty(region, reason, delay_ms)
        # mark_all 内部会累加 3 次请求，统计上按一次逻辑请求计。
        self.requests -= 2

    def _ensure_scheduled(self, delay_ms: int | None = None) -> None:
        if self.schedule is None or self._timer_pending:
            return
        self._timer_pending = True
        delay = max(0, int(delay_ms if delay_ms is not None else self.coalesce_ms))
        try:
            self.schedule(delay, self._on_timer)
        except Exception:  # noqa: BLE001 - 调度器不可用时退化为手动 flush
            self._timer_pending = False

    def _on_timer(self) -> None:
        self._timer_pending = False
        if self._pause_depth > 0:
            # 滚动/缩放期间不画，保留脏标记等 resume 后统一画一帧。
            self.paused_skipped += 1
            return
        if not self._dirty:
            return
        self.render()

    # ---------------- 暂停 / 恢复 ----------------
    def pause(self) -> None:
        self._pause_depth += 1

    def resume(self, render_if_dirty: bool = True) -> None:
        if self._pause_depth > 0:
            self._pause_depth -= 1
        if self._pause_depth == 0 and render_if_dirty and self._dirty:
            self._ensure_scheduled(0)

    @property
    def paused(self) -> bool:
        return self._pause_depth > 0

    # ---------------- 渲染 ----------------
    def _resolve_regions(self) -> set[str]:
        behavior = mode_behavior(self.mode)
        regions = set(self._dirty)
        if not behavior["draw_background"]:
            regions.discard(REGION_BACKGROUND)
        if behavior["full_redraw_on_switch"]:
            regions.add(REGION_CONTENT)
        return regions

    def render(self, reason: str = "") -> dict[str, Any] | None:
        """立即渲染所有脏区域（受模式策略约束）；无脏区域返回 None。"""
        if self._rendering:
            self.recursion_guards += 1
            return None
        regions = self._resolve_regions()
        if not regions:
            self._dirty.clear()
            self._reasons.clear()
            return None
        reasons = {region: sorted(self._reasons.get(region, set())) for region in regions}
        self._dirty.clear()
        self._reasons.clear()

        started = self.clock()
        self._rendering = True
        passes = 0
        try:
            while True:
                passes += 1
                if self.renderer is not None:
                    self.renderer(set(regions), {
                        "mode": self.mode,
                        "reason": reason or self.last_reason or "frame",
                        "reasons": reasons,
                        "full_redraw": bool(mode_behavior(self.mode)["full_redraw_on_switch"]),
                        "pass": passes,
                    })
                if not self._dirty or passes >= MAX_CONSECUTIVE_PASSES:
                    break
                # 渲染期间又被置脏（例如状态变化）：同一帧内再画一遍，但有遍数上限。
                regions = self._resolve_regions()
                self._dirty.clear()
                self._reasons.clear()
        finally:
            self._rendering = False

        self.frames += 1
        self.last_frame_ms = round((self.clock() - started) * 1000.0, 2)
        self.last_regions = tuple(sorted(regions))
        self.last_reason = reason or "frame"
        self.last_render_mode = self.mode
        return {
            "frames": self.frames,
            "regions": self.last_regions,
            "ms": self.last_frame_ms,
            "passes": passes,
            "mode": self.mode,
        }

    def flush(self, region: str | None = None, reason: str = "flush") -> bool:
        """同步渲染一次（切页首帧用），保证切页后立即有内容。"""
        if region is None:
            self.mark_all(reason)
        else:
            self.mark_dirty(region, reason)
        self._timer_pending = False
        result = self.render(reason=reason)
        return result is not None

    # ---------------- 状态 ----------------
    def set_mode(self, mode: str) -> None:
        self.mode = normalize_mode(mode)
        self.coalesce_ms = int(mode_behavior(self.mode)["coalesce_ms"])

    def dirty_regions(self) -> tuple[str, ...]:
        return tuple(sorted(self._dirty))

    def stats(self) -> dict[str, Any]:
        behavior = mode_behavior(self.mode)
        return {
            "mode": self.mode,
            "layered": behavior["layered"],
            "full_redraw_on_switch": behavior["full_redraw_on_switch"],
            "draw_background": behavior["draw_background"],
            "coalesce_ms": self.coalesce_ms,
            "scheduler": self.schedule is not None,
            "frames": self.frames,
            "requests": self.requests,
            "coalesced": self.coalesced,
            "paused_skipped": self.paused_skipped,
            "recursion_guards": self.recursion_guards,
            "last_frame_ms": self.last_frame_ms,
            "last_regions": list(self.last_regions),
            "last_reason": self.last_reason,
            "dirty": list(self.dirty_regions()),
        }

    def summary_text(self) -> str:
        stats = self.stats()
        return (
            f"渲染管线：模式 {stats['mode']}；帧调度{'已启用' if stats['scheduler'] else '未启用'}；"
            f"合并窗口 {stats['coalesce_ms']}ms；帧 {stats['frames']} 次 / 请求 {stats['requests']} 次"
            f"（合并 {stats['coalesced']} 次）；上帧 {stats['last_frame_ms']}ms"
            f"（{'+'.join(stats['last_regions']) or '无'}）"
        )


class ImageRefCache:
    """PhotoImage 常驻引用：同一 key + 尺寸只创建一次，命中不重复解码、不重复建图。

    Tk 的常见坑：``ImageTk.PhotoImage`` 只被局部变量引用时会被 GC，表现为
    “图先消失、鼠标一动又出现”。这里统一持有强引用。
    """

    def __init__(self, max_items: int = 256) -> None:
        self.max_items = max(8, int(max_items))
        self._items: dict[Any, Any] = {}
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key: Any) -> Any | None:
        if key in self._items:
            self.hits += 1
            return self._items[key]
        self.misses += 1
        return None

    def put(self, key: Any, photo: Any) -> Any:
        if photo is None:
            return None
        if key not in self._items and len(self._items) >= self.max_items:
            oldest = next(iter(self._items))
            self._items.pop(oldest, None)
            self.evictions += 1
        self._items[key] = photo
        return photo

    def get_or_create(self, key: Any, factory: Callable[[], Any]) -> Any:
        """命中直接返回；未命中调用工厂，成功（非 None）才写入缓存。"""
        cached = self.get(key)
        if cached is not None:
            return cached
        photo = factory()
        if photo is not None:
            self.put(key, photo)
        return photo

    def __len__(self) -> int:
        return len(self._items)

    def stats(self) -> dict[str, int]:
        return {"items": len(self._items), "hits": self.hits, "misses": self.misses,
                "evictions": self.evictions}

    def summary_text(self) -> str:
        stats = self.stats()
        return (f"图片引用缓存：{stats['items']} 项；命中 {stats['hits']} / 未命中 {stats['misses']}"
                f"；淘汰 {stats['evictions']}")


class LayerBuffer:
    """单帧分层缓冲（双缓冲在 Tk 上的可行形态）。

    Tk 无法把控件树整体栅格化，所以“离屏渲染整页再一次性贴图”只能落在自绘的栅格层
    （背景图、卡片底图、图标 Canvas）。控件层改用“一帧内只提交一次”的批处理：
    同一帧的所有层变更先按 background → content → overlay 顺序入队，``commit()`` 时
    一次性执行，避免逐控件刷新造成的闪烁与半更新。

    统计字段用于日志：``batches``（提交帧数）、``items``（累计入队项）、``last_batch_ms``。
    """

    ORDER = (REGION_BACKGROUND, REGION_CONTENT, REGION_OVERLAY)

    def __init__(self) -> None:
        self._queue: dict[str, list[Callable[[], None]]] = {region: [] for region in self.ORDER}
        self.batches = 0
        self.items = 0
        self.errors = 0
        self.last_batch_ms = 0.0
        self.last_layers: tuple[str, ...] = ()

    def queue(self, region: str, action: Callable[[], None]) -> None:
        region = region if region in self._queue else REGION_CONTENT
        self._queue[region].append(action)
        self.items += 1

    def pending(self) -> int:
        return sum(len(items) for items in self._queue.values())

    def commit(self, clock: Callable[[], float] = time.perf_counter) -> tuple[str, ...]:
        """按层顺序一次性执行并清空队列（同层内保持入队顺序）。"""
        started = clock()
        done: list[str] = []
        for region in self.ORDER:
            actions = self._queue[region]
            if not actions:
                continue
            self._queue[region] = []
            for action in actions:
                try:
                    action()
                except Exception:  # noqa: BLE001 - 单层失败不阻断其它层
                    self.errors += 1
            done.append(region)
        if done:
            self.batches += 1
            self.last_batch_ms = round((clock() - started) * 1000.0, 2)
            self.last_layers = tuple(done)
        return tuple(done)

    def stats(self) -> dict[str, Any]:
        return {"batches": self.batches, "items": self.items, "errors": self.errors,
                "last_batch_ms": self.last_batch_ms, "last_layers": list(self.last_layers),
                "pending": self.pending()}


class PageBackBuffer:
    """背景层离屏缓冲：每页保留最近一次已贴的 PhotoImage 与缓存键。

    尺寸/参数未变时直接复用（命中），不再重新解码或压缩大图；这就是成熟启动器
    “背景只画一次、切页不重绘背景”的等价做法。
    """

    def __init__(self) -> None:
        self._buffers: dict[str, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0

    def current_key(self, page: str):
        return self._buffers.get(page, {}).get("key")

    def hit(self, page: str, key: Any) -> bool:
        return bool(self._buffers.get(page, {}).get("key") == key)

    def store(self, page: str, key: Any, photo: Any, item_id: Any = None) -> None:
        self._buffers[page] = {"key": key, "photo": photo, "item": item_id}

    def get(self, page: str):
        return self._buffers.get(page)

    def drop(self, page: str) -> None:
        self._buffers.pop(page, None)

    def stats(self) -> dict[str, int]:
        return {"pages": len(self._buffers), "hits": self.hits, "misses": self.misses}
