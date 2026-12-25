# -*- coding: utf-8 -*-
"""生成 r7.8 头像渲染对比图（给交付说明引用，Windows 实机比对用）。

用法（包根）：``python3 -m tools.make_avatar_preview``
输出目录：``tools/avatar_preview/``

产出：
- ``compare_old_vs_r78.png``：左=旧实现（8px 直接缩放到 74px + 平滑插值，发虚），
  右=r7.8（NEAREST 整数倍 72px，硬边像素块）；
- ``head_steve.png`` / ``head_alex.png``：默认无皮肤头像；
- ``head_skin_64x64.png``：标准皮肤（含帽子层叠加）；
- ``head_skin_64x32_legacy.png``：旧版 64×32 皮肤（无叠加层，不叠错色块）；
- ``head_skin_128x128_hd.png``：高清皮肤（坐标按 2 倍换算）。
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import pixel_avatar as pa  # noqa: E402

OUT_DIR = os.path.join(ROOT, "tools", "avatar_preview")
SCALE = 4          # 输出放大倍数，方便肉眼看像素块
SIZE = pa.HOME_AVATAR_PX


def _bg(size, color=(245, 246, 247, 255)):
    return Image.new("RGBA", (size, size), color)


def read_default(kind):
    path = os.path.join(ROOT, "assets", "logo", f"{kind}_head.png")
    return Image.open(path).convert("RGBA")


def default_head(kind, size=SIZE):
    src = read_default(kind)
    face = src.resize((pa.BASE_FACE_PX, pa.BASE_FACE_PX), Image.NEAREST)
    factor = max(1, size // pa.BASE_FACE_PX)
    return face.resize((pa.BASE_FACE_PX * factor, pa.BASE_FACE_PX * factor), Image.NEAREST)


def demo_skin(w=64, h=64, k=1, legacy=False):
    """构造一张“类史蒂夫”演示皮肤：肤色脸 + 棕色头发帽子层。"""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    skin = (232, 192, 152, 255)
    img.paste(Image.new("RGBA", (8 * k, 8 * k), skin), (8 * k, 8 * k))
    # 眼睛
    for ex in (1, 5):
        img.paste(Image.new("RGBA", (k, k), (60, 40, 40, 255)), ((8 + ex) * k, 12 * k))
    # 嘴
    img.paste(Image.new("RGBA", (2 * k, k), (150, 90, 80, 255)), (11 * k, 14 * k))
    if not legacy:
        # 帽子层：只覆盖头顶两行 + 两侧鬓角（alpha 半透明测试）
        hat = (72, 46, 26, 255)
        img.paste(Image.new("RGBA", (8 * k, 2 * k), hat), (40 * k, 8 * k))
        img.paste(Image.new("RGBA", (k, 4 * k), hat), (40 * k, 10 * k))
        img.paste(Image.new("RGBA", (k, 4 * k), hat), (47 * k, 10 * k))
    return img


def old_blurry(skin_img, size=74):
    """复现旧实现：8px 直接缩放到 74px，用平滑插值（问题图）。"""
    face = skin_img.crop((8, 8, 16, 16)).convert("RGBA")
    hat = skin_img.crop((40, 8, 48, 16)).convert("RGBA")
    merged = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    merged.paste(face, (0, 0), face)
    merged.paste(hat, (0, 0), hat)
    return merged.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    made = []

    # 1) 旧 vs 新对比
    skin = demo_skin()
    left = old_blurry(skin)
    right, meta = pa.compose_head(skin, SIZE, with_meta=True)
    pad = 16
    w = pad * 3 + left.width + right.width
    h = pad * 2 + max(left.height, right.height) + 28
    canvas = _bg(w, (250, 250, 250, 255))
    canvas.paste(left, (pad, 28 + pad))
    canvas.paste(right, (pad * 2 + left.width, 28 + pad))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 10), "OLD: 8px -> 74px LANCZOS (blurry)", fill=(180, 40, 40))
    draw.text((pad * 2 + left.width, 10), "r7.8: 8px -> 72px NEAREST (hard edges)",
              fill=(30, 120, 60))
    path = os.path.join(OUT_DIR, "compare_old_vs_r78.png")
    canvas.resize((canvas.width * SCALE // 2, canvas.height * SCALE // 2),
                  Image.NEAREST).save(path)
    made.append(path)

    # 2) 默认头像
    for kind in ("steve", "alex"):
        img = default_head(kind)
        path = os.path.join(OUT_DIR, f"head_{kind}.png")
        img.resize((img.width * SCALE, img.height * SCALE), Image.NEAREST).save(path)
        made.append(path)

    # 3) 标准 / 旧版 / 高清皮肤
    for label, skin_img, fname in (
        ("64x64 standard + hat", demo_skin(), "head_skin_64x64.png"),
        ("64x32 legacy (no overlay)", demo_skin(64, 32, legacy=True),
         "head_skin_64x32_legacy.png"),
        ("128x128 HD", demo_skin(128, 128, k=2), "head_skin_128x128_hd.png"),
    ):
        head, m = pa.compose_head(skin_img, SIZE, with_meta=True)
        path = os.path.join(OUT_DIR, fname)
        head.resize((head.width * SCALE, head.height * SCALE), Image.NEAREST).save(path)
        made.append(path)
        print(f"{fname}: format={m['format']['label']} coords={m['face_box']} "
              f"hat={m['hat_box']} overlay={m['overlay']} factor={m['factor']}")

    print(f"\n共生成 {len(made)} 张预览图 → {OUT_DIR}")
    for p in made:
        print(" -", os.path.relpath(p, ROOT), os.path.getsize(p), "B")


if __name__ == "__main__":
    main()
