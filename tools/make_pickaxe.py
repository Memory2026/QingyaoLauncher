# -*- coding: utf-8 -*-
"""【r5 已停用为活动图标】生成 r4 时期的自制灰阶镐子 ``assets/logo/pickaxe_selfmade.png``。

r5 起，下载中心入口图标改用 Mojang 官方钻石镐贴图（见
``assets/logo/official/PICKAXE_SOURCE.md``），活动文件为 ``assets/logo/pickaxe.png``
与 ``pickaxe_{size}.png``。本脚本仅保留为历史占位/离线兜底素材生成器，
**不要再输出到 ``pickaxe.png`` 覆盖官方图**；自制图不是官方素材，不得冒充。

运行：``python3 tools/make_pickaxe.py``（需要 Pillow；缺失时打印提示并退出 0）。
Tk 运行时若官方 PNG 缺失，gui.py 会用纯 Tk 像素网格兜底，不影响启动。
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw

SIZE = 64
HEAD = (43, 47, 51, 255)      # #2B2F33 深墨灰：镐头主色
HEAD_HI = (107, 114, 128, 255)  # #6B7280 中灰：镐头高光
HANDLE = (75, 85, 99, 255)     # #4B5563 灰：镐柄
HANDLE_HI = (156, 163, 175, 255)  # #9CA3AF 浅灰：镐柄高光


def draw_pickaxe(size: int = SIZE) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / SIZE

    def xy(x: float, y: float) -> tuple[float, float]:
        return (x * s, y * s)

    def line(p1, p2, fill, width: int) -> None:
        d.line([xy(*p1), xy(*p2)], fill=fill, width=max(1, int(round(width * s))),
               joint="curve")

    # 镐柄：从镐头拱顶下方斜向左下，先画柄，镐头压在上面形成衔接。
    line((32, 14), (16, 53), HANDLE, 8)
    line((30, 15), (15, 51), HANDLE_HI, 2)

    # 镐头：上拱弧线（两端向下外撇），160°→380° 经过正上方。
    box = [10 * s, 6 * s, 54 * s, 40 * s]
    d.arc(box, start=160, end=380, fill=HEAD, width=max(1, int(round(10 * s))))
    # 镐头内侧高光，保持同一支灰阶色相。
    inner = [14 * s, 10 * s, 50 * s, 36 * s]
    d.arc(inner, start=168, end=372, fill=HEAD_HI, width=max(1, int(round(3 * s))))
    # 两端尖点补圆，避免弧线端头生硬。
    for cx, cy in ((11.3, 28.8), (52.7, 28.8)):
        r = 5.2
        d.ellipse([(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s], fill=HEAD)
    return img


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "assets", "logo")
    os.makedirs(out_dir, exist_ok=True)
    # r5：输出到独立文件名，避免覆盖官方钻石镐活动图标 pickaxe.png。
    out_path = os.path.join(out_dir, "pickaxe_selfmade.png")
    img = draw_pickaxe()
    img.save(out_path)
    print(f"已生成历史自制兜底图 {out_path}：{img.size[0]}x{img.size[1]} RGBA（非官方素材）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
