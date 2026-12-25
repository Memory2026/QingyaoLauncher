# -*- coding: utf-8 -*-
"""历史手绘方块生成器（r7.1 起版本条目图标已改用 Mojang 官方材质）。

警告：r7.1+ 不要直接运行本脚本生成版本方块图标，否则会用手绘近似图覆盖
``assets/logo/grass_block.png``、``command_block.png``、``cobblestone.png``、
``gold_block.png``、``stone_block.png`` 及其 34/58px 变体。官方材质来源与哈希见
``assets/logo/official_block_sources.json``。本脚本仅保留用于历史资源追溯；
账户中性脸 ``face_placeholder.png`` 仍可按需生成。

历史产物（64x64 RGBA，透明底）：
- assets/logo/grass_block.png   正式版：绿顶棕侧草方块
- assets/logo/command_block.png 预览/RC/快照：棕灰命令方块（带面板与按钮）
- assets/logo/cobblestone.png  远古 Beta/Alpha：灰色原石
- assets/logo/gold_block.png    愚人节版：亮黄黄金块
- assets/logo/stone_block.png   其他/未知类型兜底：中性石头
- assets/logo/face_placeholder.png 账户卡无皮肤时的中性像素脸（非品牌 3D 头像）

可重复运行：``python3 tools/make_block_icons.py``。
"""
from __future__ import annotations

import os
import random

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "assets", "logo")
SIZE = 64

# 等距立方体几何（与 gui._load_grass_block_photo 的投影一致）
CX = 32.0
TOP_Y = 6.0
RH = 12.0          # 顶面菱形半高
VH = 30.0          # 侧面高度
PAD = 6.0
TOP = [(CX, TOP_Y), (SIZE - PAD, TOP_Y + RH), (CX, TOP_Y + 2 * RH), (PAD, TOP_Y + RH)]
LEFT = [(PAD, TOP_Y + RH), (CX, TOP_Y + 2 * RH), (CX, TOP_Y + 2 * RH + VH), (PAD, TOP_Y + RH + VH)]
RIGHT = [(CX, TOP_Y + 2 * RH), (SIZE - PAD, TOP_Y + RH), (SIZE - PAD, TOP_Y + RH + VH),
         (CX, TOP_Y + 2 * RH + VH)]


def _inset(pts, frac: float):
    """把多边形各点向质心收缩 frac（0~1），用于画内嵌面板。"""
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    return [(mx + (x - mx) * (1 - frac), my + (y - my) * (1 - frac)) for x, y in pts]


def _face_layer(pts, base: tuple[int, int, int, int], draw_fn=None) -> Image.Image:
    """在独立图层上画一个多边形面，再用多边形蒙版裁切纹理。"""
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.polygon(pts, fill=base)
    if draw_fn is not None:
        draw_fn(d, pts)
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    out = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    out.paste(layer, (0, 0), mask)
    return out


def _speckle(d, pts, colors, n: int, seed: int, scale: int = 3):
    rnd = random.Random(seed)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    for _ in range(n):
        x = rnd.uniform(x0 + 2, x1 - 2)
        y = rnd.uniform(y0 + 2, y1 - 2)
        w = rnd.randint(scale, scale + 3)
        h = rnd.randint(scale, scale + 3)
        c = rnd.choice(colors)
        d.rectangle([x, y, x + w, y + h], fill=c)


def _grass_top(d, pts):
    _speckle(d, pts, [(95, 178, 58, 255), (116, 196, 74, 255), (74, 150, 44, 255)], 26, 101, 2)


def _grass_side(d, pts):
    _speckle(d, pts, [(122, 82, 40, 255), (104, 68, 32, 255), (140, 96, 48, 255)], 22, 102, 3)
    # 顶部草皮条（沿上边向下偏移）
    tl, tr = pts[0], pts[1]
    strip = [tl, tr, (tr[0], tr[1] + 7), (tl[0], tl[1] + 7)]
    d.polygon(strip, fill=(96, 176, 58, 255))
    for i in range(6):
        x = tl[0] + (tr[0] - tl[0]) * (i + 0.5) / 6
        y = tl[1] + (tr[1] - tl[1]) * (i + 0.5) / 6
        d.rectangle([x - 1, y + 4, x + 2, y + 9], fill=(74, 150, 44, 255))


def _command_front(d, pts):
    # 内嵌面板
    panel = _inset(pts, 0.22)
    d.polygon(panel, fill=(86, 74, 58, 255))
    inner = _inset(pts, 0.34)
    d.polygon(inner, fill=(122, 106, 82, 255))
    # 中央按钮（小菱形/方块）
    cx = sum(p[0] for p in inner) / len(inner)
    cy = sum(p[1] for p in inner) / len(inner)
    d.rectangle([cx - 4, cy - 4, cx + 4, cy + 4], fill=(214, 196, 150, 255), outline=(70, 60, 46, 255))
    # 面板上下横线（命令方块纹理感）
    for f in (0.30, 0.70):
        a = (inner[0][0] + (inner[1][0] - inner[0][0]) * f, inner[0][1] + (inner[1][1] - inner[0][1]) * f)
        b = (inner[3][0] + (inner[2][0] - inner[3][0]) * f, inner[3][1] + (inner[2][1] - inner[3][1]) * f)
        d.line([a, b], fill=(70, 60, 46, 255), width=1)


def _command_side(d, pts):
    _speckle(d, pts, [(132, 116, 90, 255), (112, 98, 76, 255)], 12, 202, 3)


def _cobble(d, pts):
    _speckle(d, pts, [(128, 128, 128, 255), (104, 104, 104, 255), (150, 150, 150, 255), (90, 90, 90, 255)], 26, 303, 4)
    # 石块缝
    for f in (0.33, 0.66):
        a = (pts[0][0] + (pts[1][0] - pts[0][0]) * f, pts[0][1] + (pts[1][1] - pts[0][1]) * f)
        b = (pts[3][0] + (pts[2][0] - pts[3][0]) * f, pts[3][1] + (pts[2][1] - pts[3][1]) * f)
        d.line([a, b], fill=(70, 70, 70, 255), width=1)


def _gold(d, pts):
    _speckle(d, pts, [(247, 214, 74, 255), (224, 184, 40, 255), (255, 236, 130, 255)], 16, 404, 3)
    # 金属格线
    for f in (0.33, 0.66):
        a = (pts[0][0] + (pts[1][0] - pts[0][0]) * f, pts[0][1] + (pts[1][1] - pts[0][1]) * f)
        b = (pts[3][0] + (pts[2][0] - pts[3][0]) * f, pts[3][1] + (pts[2][1] - pts[3][1]) * f)
        d.line([a, b], fill=(196, 158, 28, 255), width=1)


def _stone(d, pts):
    _speckle(d, pts, [(140, 140, 140, 255), (116, 116, 116, 255), (160, 160, 160, 255)], 18, 505, 3)


def _cube(top_base, left_base, right_base, top_fn, left_fn, right_fn, outline=(38, 26, 17, 255)):
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    img.alpha_composite(_face_layer(TOP, top_base, top_fn))
    img.alpha_composite(_face_layer(LEFT, left_base, left_fn))
    img.alpha_composite(_face_layer(RIGHT, right_base, right_fn))
    d = ImageDraw.Draw(img)
    for pts in (TOP, LEFT, RIGHT):
        d.line(pts + [pts[0]], fill=outline, width=2, joint="curve")
    return img


def _face_placeholder() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 脸底
    d.rounded_rectangle([8, 8, 56, 56], radius=10, fill=(233, 196, 155, 255), outline=(120, 92, 64, 255), width=2)
    # 头发（顶部）
    d.pieslice([8, 6, 56, 40], start=180, end=360, fill=(62, 47, 36, 255))
    d.rectangle([8, 20, 56, 30], fill=(62, 47, 36, 255))
    # 眼睛
    d.rectangle([19, 31, 26, 38], fill=(43, 47, 51, 255))
    d.rectangle([38, 31, 45, 38], fill=(43, 47, 51, 255))
    # 嘴
    d.rectangle([26, 45, 38, 48], fill=(120, 72, 58, 255))
    return img


# 运行时实际使用的图标尺寸（版本行 34、最新正式版大卡 58）；构建期预缩放，
# 让 GUI 用 Tk 原生 PNG 即可精确显示，不要求目标机安装 Pillow。
RUNTIME_SIZES = (34, 58)


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    blocks = {
        "grass_block.png": _cube(
            (104, 184, 62, 255), (128, 86, 42, 255), (104, 70, 34, 255),
            _grass_top, _grass_side, _grass_side),
        "command_block.png": _cube(
            (150, 134, 106, 255), (128, 112, 86, 255), (108, 94, 72, 255),
            _command_side, _command_front, _command_side),
        "cobblestone.png": _cube(
            (138, 138, 138, 255), (120, 120, 120, 255), (100, 100, 100, 255),
            _cobble, _cobble, _cobble, outline=(52, 52, 52, 255)),
        "gold_block.png": _cube(
            (250, 222, 84, 255), (232, 196, 52, 255), (206, 168, 38, 255),
            _gold, _gold, _gold, outline=(150, 118, 20, 255)),
        "stone_block.png": _cube(
            (150, 150, 150, 255), (132, 132, 132, 255), (112, 112, 112, 255),
            _stone, _stone, _stone, outline=(70, 70, 70, 255)),
        "face_placeholder.png": _face_placeholder(),
    }
    for name, img in blocks.items():
        path = os.path.join(OUT_DIR, name)
        img.save(path)
        bbox = img.getbbox()
        print(f"wrote {path} {img.size} bbox={bbox} bytes={os.path.getsize(path)}")
        # 方块图标额外输出运行时精确尺寸（脸占位只在 76px 画布用主图原生 subsample，无需变体）。
        if name != "face_placeholder.png":
            stem = name[:-4]
            for sz in RUNTIME_SIZES:
                sized = img.resize((sz, sz), Image.LANCZOS)
                spath = os.path.join(OUT_DIR, f"{stem}_{sz}.png")
                sized.save(spath)
                print(f"wrote {spath} {sized.size} bytes={os.path.getsize(spath)}")


if __name__ == "__main__":
    main()
