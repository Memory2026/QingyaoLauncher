# -*- coding: utf-8 -*-
"""r7.3 守护测试：自定义彩色背景下的首页卡片衬底、对比度与背景链路。

云主机没有真实 Windows Tk 像素渲染，本文件用临时 PNG、纯函数配色、
MagicMock 样式调用和源码契约验证颜色混合/可读性；最终观感仍需 Windows 实机验收。
Tk 控件不支持逐控件真 alpha，本测试只验证实色混色模拟，不声称透明控件。
"""
from __future__ import annotations

import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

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


def hex_rgb(value: str) -> tuple[int, int, int]:
    text = str(value).strip().lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def linear_channel(c: int) -> float:
    v = c / 255.0
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def relative_luminance(value: str) -> float:
    r, g, b = hex_rgb(value)
    return 0.2126 * linear_channel(r) + 0.7152 * linear_channel(g) + 0.0722 * linear_channel(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


source = read_source()
app = gui.LauncherApp.__new__(gui.LauncherApp)

# ---------------- 1. 模拟蓝白/深蓝/中蓝自定义背景的配色与对比 ----------------
with tempfile.TemporaryDirectory() as tmp:
    cases = [
        ("dark_blue", (24, 58, 112), True),
        ("mid_blue", (118, 166, 226), False),
        ("light_blue_white", (214, 228, 246), False),
    ]
    palettes = {}
    for name, rgb, expect_dark in cases:
        path = os.path.join(tmp, f"{name}.png")
        Image.new("RGB", (8, 8), rgb).save(path)
        pal = app._home_glass_palette(path)
        palettes[name] = pal
        check(pal is not None and pal["dark"] is expect_dark, f"{name} 背景平均色深浅判定正确")
        check(pal is not None and pal["panel"] != pal["chip"], f"{name} 主卡片与日志/状态 chip 分级配色")
        if pal is not None:
            panel_rgb = hex_rgb(pal["panel"])
            check(panel_rgb[2] - panel_rgb[0] >= 10,
                  f"{name} 面板保留蓝调，不再是中性灰实色：{pal['panel']}")
            check(contrast_ratio(pal["panel"], pal["text"]) >= 4.5,
                  f"{name} 主卡片文字对比度 >=4.5：{contrast_ratio(pal['panel'], pal['text']):.2f}")
            check(contrast_ratio(pal["chip"], pal["log_fg"]) >= 4.5,
                  f"{name} 日志/chip 文字对比度 >=4.5：{contrast_ratio(pal['chip'], pal['log_fg']):.2f}")

    dark_pal = palettes["dark_blue"]
    light_pal = palettes["light_blue_white"]
    check(dark_pal["log_bg"] != dark_pal["panel"], "深色背景日志区使用独立更强衬底")
    check(relative_luminance(dark_pal["chip"]) < relative_luminance(dark_pal["panel"]),
          "深色背景 chip 比主面板更深，形成层级")
    check(light_pal["text"] == "#1B1B1B" and light_pal["log_fg"] == "#1B1B1B",
          "浅色背景保留 r6 深色文字契约")
    check(light_pal["border"] != "#D4D9DF", "浅色背景描边随蓝调面板联动，不再固定灰边")

    missing = app._home_glass_palette(os.path.join(tmp, "missing.png"))
    check(missing is None, "背景图不可读时配色函数安全返回 None")

# ---------------- 2. 样式应用链路：卡片/描边/日志/底栏 ----------------
with tempfile.TemporaryDirectory() as tmp:
    bg_path = os.path.join(tmp, "custom_blue.png")
    Image.new("RGB", (16, 16), (31, 74, 138)).save(bg_path)
    style_mock = MagicMock()
    app._resolve_background_path = lambda: bg_path
    app.CARD_TINT_STYLES = gui.LauncherApp.CARD_TINT_STYLES
    app.log_text = MagicMock()
    app.home_left_frame = MagicMock()
    app.home_avatar_canvas = MagicMock()
    with patch.object(gui.ttk, "Style", return_value=style_mock):
        app._apply_home_glass()

    configured = {call.args[0]: call.kwargs for call in style_mock.configure.call_args_list if call.args}
    check("CardBox.TFrame" in configured and "bordercolor" in configured["CardBox.TFrame"],
          "卡片外框同步配置同色系 bordercolor")
    check("BottomBar.TFrame" in configured and configured["BottomBar.TFrame"].get("background"),
          "底栏条带继续使用自适应面板色")
    check("StatusBar.TLabel" in configured and configured["StatusBar.TLabel"].get("background"),
          "状态文字 chip 衬底继续配置")
    check(app.log_text.configure.called, "日志文本仍获得独立衬底配置")
    log_kwargs = app.log_text.configure.call_args.kwargs
    check(log_kwargs.get("bg") and log_kwargs.get("fg") and log_kwargs.get("insertbackground"),
          "日志区背景、前景和光标色同时配置")
    check(app.home_left_frame.configure.called and app.home_avatar_canvas.configure.called,
          "首页左列容器和头像画布同步面板底色")

    app._resolve_background_path = lambda: ""
    with patch.object(gui.ttk, "Style", return_value=style_mock):
        app._apply_home_glass()
    reset_calls = [c for c in app.log_text.configure.call_args_list if c.kwargs.get("bg") == gui.PALETTE["pale"]]
    check(bool(reset_calls), "无自定义背景时日志区恢复主题浅色底，不残留自定义色")

# ---------------- 3. 卡片 tint 入口优先复用新面板色 ----------------
with tempfile.TemporaryDirectory() as tmp:
    bg_path = os.path.join(tmp, "custom_blue.png")
    Image.new("RGB", (16, 16), (31, 74, 138)).save(bg_path)
    tint_style = MagicMock()
    tint_app = gui.LauncherApp.__new__(gui.LauncherApp)
    tint_app.cfg = {"ui": {"background_image": bg_path}}
    tint_app.CARD_TINT_STYLES = gui.LauncherApp.CARD_TINT_STYLES
    tint_app.home_left_frame = MagicMock()
    tint_app.home_avatar_canvas = MagicMock()
    with patch.object(gui.ttk, "Style", return_value=tint_style):
        tint_app._apply_card_tint()
    card_calls = [c for c in tint_style.configure.call_args_list if c.args and c.args[0] == "Card.TFrame"]
    check(bool(card_calls) and card_calls[0].kwargs.get("background", "").startswith("#"),
          "自定义背景下卡片 tint 入口使用自适应实色，而非固定纯白/灰底")

# ---------------- 4. 源码契约：不灰化背景、不改路径/缩放、保留 r7.2 缓存 ----------------
palette_src = slice_method(source, "def _home_glass_palette")
glass_src = slice_method(source, "def _apply_home_glass")
render_src = slice_method(source, "def _render_bg_photo")
apply_bg_src = slice_method(source, "def _apply_bg_to_page")
resolve_src = slice_method(source, "def _resolve_background_path")

check("(12, 25, 44)" in palette_src and "0.42" in palette_src,
      "深色自定义背景使用深蓝灰基色并降低基色占比")
check("(238, 244, 252)" in palette_src and "0.34" in palette_src,
      "浅色自定义背景使用冷白蓝基色并降低白色覆盖比例")
check("(18, 22, 28), 0.58" not in palette_src and "(255, 255, 255), 0.58" not in palette_src,
      "旧的中性深灰/纯白高比例混色已从首页调色板移除")
check('style.configure("CardBox.TFrame", background=pal["panel"], bordercolor=pal["border"])' in glass_src,
      "首页玻璃链路为 CardBox 配置描边")
check("bg=pal[\"log_bg\"]" in glass_src and "fg=pal[\"log_fg\"]" in glass_src,
      "日志区保留独立强衬底与前景色")
check("不做半透明叠加" in render_src and "ImageEnhance.Color" in render_src,
      "背景图渲染不额外叠灰遮罩，饱和度处理仍保留")
check("background_image" in resolve_src and "os.path.isfile(image)" in resolve_src,
      "自定义背景文件路径解析与存在性检查不变")
check("background_scale" in apply_bg_src and "background_blur" in apply_bg_src and "background_saturation" in apply_bg_src,
      "背景缩放、模糊、饱和度参数组装链路不变")
check('opts.get("scale"' in render_src and 'opts.get("blur"' in render_src and 'opts.get("saturation"' in render_src,
      "背景渲染层继续消费缩放、模糊、饱和度参数")
check("r72clean" in source, "r7.2 背景预设缓存版本保持不变")

print()
if FAIL:
    print(f"R73_CUSTOM_BG_VISUAL_GUARD_FAILED: PASS={PASS} FAIL={FAIL}")
    sys.exit(1)
print(f"R73_CUSTOM_BG_VISUAL_GUARD_ALL_PASSED: PASS={PASS} FAIL=0")
