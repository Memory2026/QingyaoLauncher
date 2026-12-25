# -*- coding: utf-8 -*-
"""生成账户默认 Steve/Alex 原版风格脸部像素 PNG（原创像素绘制，非 Mojang 贴图）。

输出 ``assets/logo/steve_head.png`` 与 ``alex_head.png``（152x152 RGBA，
8x8 像素网格放大 19 倍，运行时由 Tk 原生 subsample 到 76px，清晰不糊）。

运行：``python3 tools/make_default_skins.py``
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
LOGO_DIR = os.path.join(HERE, "..", "assets", "logo")
CELL = 19
GRID = 8
SIZE = CELL * GRID

STEVE = {
    "skin": (198, 146, 106, 255),        # 原版史蒂夫肤色
    "skin_shade": (170, 120, 84, 255),   # 鼻影
    "hair": (63, 42, 23, 255),           # 深棕头发
    "eye_white": (236, 236, 236, 255),
    "eye": (74, 66, 168, 255),           # 蓝紫虹膜
    "mouth": (124, 76, 56, 255),
}

ALEX = {
    "skin": (214, 164, 122, 255),        # 原版 Alex 肤色更浅
    "skin_shade": (186, 136, 96, 255),
    "hair": (198, 118, 44, 255),         # 橙色头发
    "eye_white": (236, 236, 236, 255),
    "eye": (74, 140, 78, 255),           # 绿虹膜
    "mouth": (140, 92, 70, 255),
}

# 8×8 字符网格（与原版头部正面同版式）：H=头发 S=皮肤 N=鼻影 W=眼白 I=虹膜 M=嘴 D=深色阴影
# r7.8 修正：旧网格把两只眼白+虹膜连成一条横贯整脸的色带（看起来像戴眼罩、完全不像史蒂夫），
# 现在改为「两侧鬓角 + 每只眼 1px 眼白 + 1px 虹膜 + 中间肤色」，与原版布局一致。
STEVE_GRID = [
    "HHHHHHHH",   # 头顶头发
    "HHHHHHHH",
    "HHSSSSHH",   # 发际线（两侧留鬓角）
    "HSSSSSSH",
    "HWISSIWH",   # 眼：眼白在外、虹膜在内，中间 2px 肤色
    "HSSSSSSH",
    "HSSNNSSH",   # 鼻影
    "HSSMMSSH",   # 嘴
]

ALEX_GRID = [
    "HHHHHHHH",
    "HHHHHHHH",
    "HHSSSSHH",
    "HSSSSSSH",
    "HWISSIWH",
    "HSSSSSSH",
    "HSSNNSSH",
    "HSSMMSSH",
]


def render(grid: list[str], pal: dict[str, tuple[int, int, int, int]], path: str) -> None:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            color = {
                "H": pal["hair"],
                "S": pal["skin"],
                "N": pal["skin_shade"],
                "W": pal["eye_white"],
                "E": pal["eye_white"],
                "I": pal["eye"],
                "M": pal["mouth"],
            }.get(ch)
            if color is None:
                continue
            draw.rectangle(
                [x * CELL, y * CELL, (x + 1) * CELL - 1, (y + 1) * CELL - 1],
                fill=color,
            )
    img.save(path)
    print(f"wrote {path} {img.size}")


def main() -> None:
    os.makedirs(LOGO_DIR, exist_ok=True)
    render(STEVE_GRID, STEVE, os.path.join(LOGO_DIR, "steve_head.png"))
    render(ALEX_GRID, ALEX, os.path.join(LOGO_DIR, "alex_head.png"))


if __name__ == "__main__":
    main()
