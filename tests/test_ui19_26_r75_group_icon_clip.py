# -*- coding: utf-8 -*-
"""r7.5 守护测试：版本页分组条目图标底部完整性与 36px 安全容器。

云主机无法替代 Windows 实机像素验收；本文件用 Pillow 静态几何、源码契约和
MagicMock 绘制坐标验证：
1. 展开“正式版/预览版/远古版/愚人节版”后的条目图标使用 36px 安全 Canvas；
2. 36px PNG 主体居中、四向留白对称、底部尖点不是单像素/极低 alpha；
3. _draw_version_icon 按 Canvas 请求尺寸居中，不把图片画偏或画到容器外；
4. 折叠分组条本身在 r7.1-r7.5 代码中均不绘制图标，避免把“条目图标”误判成条内图标。
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock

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


def make_bare_app() -> gui.LauncherApp:
    app = gui.LauncherApp.__new__(gui.LauncherApp)
    app._version_icon_cache = {}
    return app


class FakePhoto:
    def __init__(self, width: int, height: int):
        self._width = width
        self._height = height

    def width(self) -> int:
        return self._width

    def height(self) -> int:
        return self._height


source = read_source()

# ---------------- 1. 展开条目卡片：36px 安全容器与绘制路径 ----------------
row_src = slice_method(source, "def _build_version_row")
check("width=36, height=36" in row_src, "正式版等展开条目图标 Canvas 为 36x36")
check("_draw_version_icon(icon, 36, group)" in row_src, "展开条目按分组调用 36px 图标绘制")
check("pady=(1, 1)" in row_src, "条目图标网格保留上下 1px 安全间距")

draw_src = slice_method(source, "def _draw_version_icon")
check("canvas.configure(width=size_i, height=size_i, borderwidth=0, highlightthickness=0)" in draw_src,
      "绘制前固定 Canvas 请求尺寸并关闭边框/高亮边")
check("center_x = req_w / 2" in draw_src and "center_y = req_h / 2" in draw_src,
      "图片中心按 Canvas 请求尺寸计算，而不是固定使用 size/2")
check('canvas.create_image(center_x, center_y, image=photo, anchor="center")' in draw_src,
      "图标仍以 anchor=center 绘制，避免底部/侧边超出")
check('cache_key = (group, size_i)' in draw_src, "绘制缓存键包含分组与目标尺寸")

loader_src = slice_method(source, "def _load_group_block_photo")
check('cache_key = ("block", group, size_i)' in loader_src,
      "素材加载缓存键包含分组与目标尺寸，避免不同尺寸复用错误图片")
check('f"{stem}_{size_i}.png"' in loader_src, "优先加载 <stem>_<size>.png 精确尺寸素材")

# ---------------- 2. Mock Tk：36px 图片在 36px Canvas 中居中 ----------------
icon_app = make_bare_app()
icon_app._load_group_block_photo = MagicMock(return_value=FakePhoto(36, 36))
canvas = MagicMock()
canvas.cget.side_effect = lambda key: "36" if key in ("width", "height") else 0
icon_app._draw_version_icon(canvas, 36, "release")
check(icon_app._load_group_block_photo.called, "缓存未命中时加载 36px 分组素材")
check(canvas.create_image.called, "36px 素材成功绘制到 Canvas")
create_kwargs = canvas.create_image.call_args.kwargs
check(create_kwargs.get("anchor") == "center", "36px 图标保持 center anchor")
check(create_kwargs.get("image") is not None, "36px 绘制调用携带 PhotoImage")
create_args = canvas.create_image.call_args.args
check(len(create_args) >= 2 and abs(create_args[0] - 18) < 0.01 and abs(create_args[1] - 18) < 0.01,
      f"36px Canvas 中心坐标为 (18,18)，实际={create_args[:2]}")
configure_kwargs = canvas.configure.call_args.kwargs
check(configure_kwargs.get("width") == 36 and configure_kwargs.get("height") == 36,
      "绘制前将 Canvas 固定为 36x36")
check(configure_kwargs.get("borderwidth") == 0 and configure_kwargs.get("highlightthickness") == 0,
      "Canvas 边框与高亮边关闭，不占用可视区域")

# 缓存命中时不重复加载。
cached_app = make_bare_app()
cached_app._version_icon_cache = {("release", 36): FakePhoto(36, 36)}
cached_app._load_group_block_photo = MagicMock()
cached_canvas = MagicMock()
cached_canvas.cget.side_effect = lambda key: "36" if key in ("width", "height") else 0
cached_app._draw_version_icon(cached_canvas, 36, "release")
check(not cached_app._load_group_block_photo.called, "36px 尺寸匹配缓存直接复用")
check(cached_canvas.create_image.called, "缓存命中仍正常绘制")

# 超大缓存图片必须失效并重新加载，避免被 Canvas 裁切。
oversized_app = make_bare_app()
oversized_app._version_icon_cache = {("release", 36): FakePhoto(64, 64)}
oversized_app._load_group_block_photo = MagicMock(return_value=FakePhoto(36, 36))
oversized_canvas = MagicMock()
oversized_canvas.cget.side_effect = lambda key: "36" if key in ("width", "height") else 0
oversized_app._draw_version_icon(oversized_canvas, 36, "release")
check(oversized_app._load_group_block_photo.called, "64px 缓存图不能直接放入 36px Canvas，必须失效重载")
check(oversized_canvas.create_image.called, "重载后的 36px 图片正常绘制")

# ---------------- 3. Pillow：36px 素材底部与对称留白 ----------------
from PIL import Image  # noqa: E402

icon_stems = {
    "grass_block": "release",
    "command_block": "snapshot",
    "cobblestone": "old",
    "gold_block": "april_fools",
    "stone_block": "other",
}
for stem, group in icon_stems.items():
    filename = f"{stem}_36.png"
    path = os.path.join(ROOT, "assets", "logo", filename)
    check(os.path.isfile(path), f"{group} 36px 条目图标存在：{filename}")
    if not os.path.isfile(path):
        continue
    with Image.open(path) as im:
        im = im.convert("RGBA")
        check(im.size == (36, 36), f"{filename} 画布为 36x36")
        alpha = im.getchannel("A")
        bbox = alpha.getbbox()
        check(bbox is not None, f"{filename} 存在非透明主体")
        if bbox is None:
            continue
        left, top, right, bottom = bbox
        width = right - left
        height = bottom - top
        check(width == height, f"{filename} 主体宽高相等（{width}x{height}），无压扁/单侧裁切")
        check(left >= 1 and top >= 1 and 36 - right >= 1 and 36 - bottom >= 1,
              f"{filename} 四向至少保留 1px 安全留白：bbox={bbox}")
        check(abs((left + right) / 2 - 18) <= 1.0 and abs((top + bottom) / 2 - 18) <= 1.0,
              f"{filename} 主体在 36px 画布中居中")
        fill_ratio = width * height / (36 * 36)
        check(fill_ratio >= 0.70, f"{filename} 主体填充率 {fill_ratio:.3f} 足够饱满，不靠透明边距冒充尺寸")
        bottom_y = bottom - 1
        bottom_alphas = [alpha.getpixel((x, bottom_y)) for x in range(36)]
        nonzero_bottom = [a for a in bottom_alphas if a > 0]
        check(len(nonzero_bottom) >= 2 and max(nonzero_bottom) > 50,
              f"{filename} 最底非空行 y={bottom_y} 不是单像素/极低 alpha 尖点")
        for xy in ((0, 0), (35, 0), (0, 35), (35, 35)):
            check(im.getpixel(xy)[3] == 0, f"{filename} 角落透明，不贴边裁切")

# 旧尺寸素材仍保留，避免 r7.4 已通过的 34/58/64 路径回退。
for stem in icon_stems:
    for size, suffix in ((64, ""), (34, "_34"), (58, "_58")):
        filename = f"{stem}{suffix}.png"
        path = os.path.join(ROOT, "assets", "logo", filename)
        check(os.path.isfile(path), f"旧尺寸素材保留：{filename}")
        if os.path.isfile(path):
            with Image.open(path) as im:
                check(im.size == (size, size), f"{filename} 仍为 {size}x{size}")

# ---------------- 4. 分组折叠条事实保护 ----------------
group_bar_src = slice_method(source, "def _build_version_group_bar")
check("_draw_version_icon" not in group_bar_src,
      "r7.5 代码事实：折叠分组条本身不绘制方块图标；本修复针对展开后的条目卡片")
check("title.pack(side=\"left\")" in group_bar_src and "arrow.pack(side=\"right\")" in group_bar_src,
      "折叠分组条保留标题左对齐、箭头右对齐布局，未误改分组条结构")

print()
print(f"R75_GROUP_ICON_CLIP_GUARD_ALL_PASSED: PASS={PASS} FAIL={FAIL}")
if FAIL:
    sys.exit(1)
