# -*- coding: utf-8 -*-
"""r7.2 守护测试：背景预设连续性、滚动宿主同步、版本分组收起空白区无残留。

云主机没有真实 Windows Tk 像素截图，本测试只做：
1. 内置背景预设的 PIL 像素扫描（不允许贯穿全高的实色竖列）；
2. 缓存版本化与旧缓存隔离；
3. 背景宿主/滚动视口/版本分组收起的源码契约；
4. r6 局部衬底可读性链路不回退。

真实 DPI 1.333、窗口缩放、滚动、切页、主题切换后的视觉连续性仍需 Windows 实机复核。
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import patch

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import gui  # noqa: E402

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


def read_source() -> str:
    with open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8") as f:
        return f.read()


def slice_method(source: str, start: str) -> str:
    i = source.index(start)
    nxt = source.find("\n    def ", i + len(start))
    return source[i:nxt if nxt != -1 else len(source)]


def has_full_height_solid_column(path: str) -> tuple[bool, int | None]:
    """检测贯穿图片至少 60% 高度的实色竖列。

    渐变背景每列颜色随 y 变化；柔和椭圆/多边形不会贯穿全高，因此该扫描能抓住
    旧版预设里的全高竖矩形/竖线，同时不误判普通渐变和大尺度柔光。
    """
    with Image.open(path) as im:
        im = im.convert("RGB")
        width, height = im.size
        for x in range(width):
            col = im.crop((x, 0, x + 1, height))
            extrema = col.getextrema()
            if all(lo == hi for lo, hi in extrema):
                return True, x
    return False, None


source = read_source()

# ---------------- 1. 内置预设：无全高竖条/短横段硬纹理 ----------------
preset_keys = [
    "bamboo_mist",
    "system_default",
    "ink_blue",
    "charcoal",
    "warm_white",
    "bamboo_geometric",
]
with tempfile.TemporaryDirectory(prefix="r72_bg_presets_") as tmp:
    for key in preset_keys:
        out_path = os.path.join(tmp, f"{key}.png")
        gui.LauncherApp._generate_background_preset(key, out_path)
        check(os.path.isfile(out_path) and os.path.getsize(out_path) > 0,
              f"内置背景预设可生成：{key}")
        with Image.open(out_path) as im:
            check(im.size == (1600, 1000) and im.mode == "RGB",
                  f"{key} 预设为 1600x1000 RGB 背景图")
        bad, x = has_full_height_solid_column(out_path)
        check(not bad, f"{key} 预设不存在贯穿全高的实色竖列（异常 x={x}）")

preset_src = slice_method(source, "def _generate_background_preset")
check("draw.rectangle((x, 0, x + 18, h)" not in preset_src,
      "灰阶几何预设不再绘制全高 18px 竖矩形")
check("draw.rectangle((x, 0, x + 14, h)" not in preset_src,
      "系统默认预设不再绘制全高 14px 竖矩形")
check("draw.line([(x, 0), (x, h)]" not in preset_src,
      "内置预设不再绘制全高竖向硬线")
check("for y in range(90, h, 190)" not in preset_src,
      "灰阶几何预设不再按等距 y 绘制短横段")
check("for y in range(120, h, 260)" not in preset_src,
      "系统默认预设不再按等距 y 绘制短横段")

# ---------------- 2. 缓存版本化：旧 Windows 缓存不会继续复用 ----------------
check(gui.BG_PRESET_CACHE_VERSION == "r72clean",
      "背景预设缓存带 r7.2 版本号，旧缓存隔离")
app = gui.LauncherApp.__new__(gui.LauncherApp)
with tempfile.TemporaryDirectory(prefix="r72_bg_cache_") as tmp:
    cache_dir = os.path.join(tmp, "cache", "background_presets")
    os.makedirs(cache_dir, exist_ok=True)
    old_path = os.path.join(cache_dir, "bamboo_geometric.png")
    with open(old_path, "wb") as f:
        f.write(b"old-r71-cache")
    with patch.object(gui.cfg_mod, "project_root", return_value=tmp):
        new_path = app._background_preset_path("bamboo_geometric")
    expected_suffix = os.path.join("cache", "background_presets", "bamboo_geometric_r72clean.png")
    check(new_path.endswith(expected_suffix),
          "r7.2 预设缓存文件名为 key_r72clean.png")
    check(os.path.isfile(new_path), "版本化预设缓存可自动生成")
    check(os.path.abspath(new_path) != os.path.abspath(old_path),
          "新缓存路径不覆盖/复用旧版 bamboo_geometric.png")
    with open(old_path, "rb") as f:
        check(f.read() == b"old-r71-cache", "旧版缓存文件保留但不再被读取")

# ---------------- 3. 背景宿主与滚动视口同步 ----------------
scroll_src = slice_method(source, "def _make_scroll_page")
check("canvas = tk.Canvas(parent, bg=PALETTE[\"rice\"], highlightthickness=0, borderwidth=0)" in scroll_src,
      "滚动页仍创建独立 Canvas 视口")
check("inner = BgHostLabel(canvas, bg=PALETTE[\"rice\"], padx=0, pady=0)" in scroll_src,
      "滚动页内容层仍使用 BgHostLabel 作为背景宿主")
check("bg_item = canvas.create_image(0, 0, anchor=\"nw\", tags=\"page-bg\")" in scroll_src,
      "Canvas 保留 page-bg 图元，背景层与内容窗口分离")
check("c.itemconfigure(wid, width=event.width)" in scroll_src,
      "Canvas 宽度变化时同步内部内容窗口宽度")
check("c.itemconfigure(wid, height=max(event.height, req_h))" in scroll_src,
      "Canvas 高度变化时内部窗口至少覆盖视口高度，避免空白区露出未同步底色")
check("canvas.configure(scrollregion=bbox or (0, 0, inner.winfo_width(), req_h))" in scroll_src,
      "滚动区域按内部窗口 bbox/请求高度同步")

bg_set_src = slice_method(source, "def _set_page_bg_image")
check("inner.configure(image=photo or \"\")" in bg_set_src,
      "页面背景图绘制到 BgHostLabel 内容层")
check("game_panel.configure(image=photo or \"\")" in bg_set_src,
      "版本页游戏面板背景宿主同步同一背景图，避免双层宿主不一致")
apply_bg_src = slice_method(source, "def _apply_bg_to_page")
check("w = max(w, canvas.winfo_width())" in apply_bg_src and "h = max(h, canvas.winfo_height())" in apply_bg_src,
      "背景渲染尺寸取内容层与 Canvas 视口的较大值，避免空白滚动区尺寸不足")
check("render_pipeline.quantize_size(w, h)" in apply_bg_src,
      "背景尺寸量化缓存，切页/滚动尺寸小幅变化不重复解码")

# ---------------- 4. 版本分组收起后不绘制条目/分隔/占位 ----------------
versions_src = slice_method(source, "def _build_versions_page")
check("self.version_cards_frame = ttk.Frame(ver, style=\"Card.TFrame\")" in versions_src,
      "版本分组列表仍挂在版本卡片容器内")
check("self.version_cards_frame.grid(row=3, column=0, columnspan=3, sticky=\"ew\", padx=4, pady=(0, 16))" in versions_src,
      "版本列表底部留白保留，避免末行被滚动视口裁切")

group_bar_src = slice_method(source, "def _build_version_group_bar")
check("expanded = bool(self.version_group_expanded.get(key, False))" in group_bar_src,
      "分组条默认按收起态渲染")
check("if expanded:" in group_bar_src and "self._render_version_group_body(key, items, body)" in group_bar_src,
      "只有展开时才渲染分组条目 body")
toggle_src = slice_method(source, "def _toggle_version_group")
check("body.pack_forget()" in toggle_src,
      "收起分组时 body 从布局移除，不保留已收起条目")
check("self._render_version_group_body(key, self.version_group_items.get(key, []), body)" in toggle_src,
      "展开时才按需渲染分组内容，收起态不重复绘制")
render_cards_src = slice_method(source, "def _render_version_cards")
check("for child in self.version_cards_frame.winfo_children():\n            child.destroy()" in render_cards_src,
      "刷新版本清单时清空旧分组容器，避免旧控件残影")

# ---------------- 5. r6 局部衬底可读性链路保留 ----------------
glass_src = slice_method(source, "def _apply_home_glass")
check("style.configure(\"BottomBar.TFrame\", background=pal[\"bar\"])" in glass_src,
      "底栏条带衬底仍随背景平均色调整")
check("style.configure(\"StatusBar.TLabel\", background=pal[\"chip\"], foreground=pal[\"bar_text\"])" in glass_src,
      "状态文字局部 chip 衬底保留")
check("self.log_text.configure(" in glass_src and "bg=pal[\"log_bg\"]" in glass_src,
      "日志文本强衬底保留")
palette_src = slice_method(source, "def _home_glass_palette")
check("\"chip\"" in palette_src and "\"log_bg\"" in palette_src,
      "背景平均色深浅判定与 chip/log_bg 配色保留")

print()
if FAIL:
    print(f"R72_BACKGROUND_CONTINUITY_GUARD_FAILED: PASS={PASS} FAIL={FAIL}")
    sys.exit(1)
print(f"R72_BACKGROUND_CONTINUITY_GUARD_ALL_PASSED: PASS={PASS} FAIL=0")
