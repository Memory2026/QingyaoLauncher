"""把官方 wide 版 64×64 皮肤转成 slim 版（9 角色 ×2 体型 → 18 张完整）。

来源与规则
----------
官方 ``assets/skins/official/{name}_wide.png`` 取自官方 client-26.4.1.jar 的
默认皮肤（64×64）。官方只**随包提供 wide 版**，slim 版不是独立素材，所以这里按
Minecraft 官方皮肤 UV 规则换算手臂：slim 手臂宽 3px（不是 4px），其余（头、身体、
腿、帽子层）与 wide 完全相同。转换只在手臂 6 个面上做 4px→3px 重采样，
**头部区域 (8,8)-(16,16) 与帽子层 (40,8)-(48,16) 一个像素都不动**，因此
头像渲染结果与 wide 版逐像素一致（tests/test_ui19_33 有断言）。

用法：``python3 tools/make_slim_variants.py``（幂等，重复跑结果相同）
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from launcher import official_skins  # noqa: E402

#: (源框左, 上, 宽) → 目标框左, 上；高度相同。坐标系为 64×64 标准皮肤。
#: 每项：src=(x, y, w, h)，dst=(x, y)
RIGHT_ARM = [
    ((44, 16, 4, 4), (44, 16)),   # 顶
    ((48, 16, 4, 4), (47, 16)),   # 底
    ((40, 20, 4, 12), (40, 20)),  # 外侧
    ((44, 20, 4, 12), (43, 20)),  # 正面
    ((48, 20, 4, 12), (46, 20)),  # 内侧
    ((52, 20, 4, 12), (49, 20)),  # 背面
]
LEFT_ARM = [
    ((36, 48, 4, 4), (36, 48)),
    ((40, 48, 4, 4), (39, 48)),
    ((32, 52, 4, 12), (32, 52)),
    ((36, 52, 4, 12), (35, 52)),
    ((40, 52, 4, 12), (38, 52)),
    ((44, 52, 4, 12), (41, 52)),
]
SLIM_WIDTH = 3


def _rows_to_3px(img: Image.Image, box: tuple[int, int, int, int]) -> list[list[tuple]]:
    """把 4px 宽的框按列重采样成 3px（取每列组的中位列，保证硬边不糊）。"""
    x, y, w, h = box
    src = img.load()
    out = []
    for row in range(h):
        cols = []
        for col in range(SLIM_WIDTH):
            # 3 列映射到 4 列的左侧起点：0→0, 1→1, 2→2（外沿少掉最右 1 列，
            # 与官方 slim 皮肤「手臂外侧少一列」的观感一致）
            sx = x + min(col, w - 1)
            cols.append(src[sx, y + row])
        out.append(cols)
    return out


def convert(wide_path: str, slim_path: str) -> None:
    img = Image.open(wide_path).convert("RGBA")
    if img.size != (64, 64):
        raise SystemExit(f"只处理 64×64 官方皮肤：{wide_path} 实际 {img.size}")
    src = img.load()
    out = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    # 1) 先整图复制（头/身体/腿/帽子层原样）
    out.paste(img, (0, 0))
    dst = out.load()
    # 2) 清空 slim 手臂原区域，再按 slim UV 写入
    for box, _ in RIGHT_ARM + LEFT_ARM:
        x, y, w, h = box
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                dst[xx, yy] = (0, 0, 0, 0)
    for faces in (RIGHT_ARM, LEFT_ARM):
        for box, dxy in faces:
            x, y, w, h = box
            rows = _rows_to_3px(img, box)  # 始终从原图取像素
            for row, cols in enumerate(rows):
                for col, px in enumerate(cols):
                    dst[dxy[0] + col, dxy[1] + row] = px
    out.save(slim_path)
    # 自检：头部/帽子层与 wide 完全一致
    a = img.crop((8, 8, 16, 16)).tobytes()
    b = out.crop((8, 8, 16, 16)).tobytes()
    if a != b:
        raise SystemExit(f"头部区域被改动，转换有误：{slim_path}")
    ha = img.crop((40, 8, 48, 16)).tobytes()
    hb = out.crop((40, 8, 48, 16)).tobytes()
    if ha != hb:
        raise SystemExit(f"帽子层被改动，转换有误：{slim_path}")
    del src


def main() -> int:
    made = []
    for ch in official_skins.CHARACTERS:
        wide = os.path.join(official_skins.skin_dir(), f"{ch}_wide.png")
        slim = os.path.join(official_skins.skin_dir(), f"{ch}_slim.png")
        if not os.path.isfile(wide):
            raise SystemExit(f"缺官方 wide 素材：{wide}")
        convert(wide, slim)
        made.append(os.path.basename(slim))
    print(f"已生成 {len(made)} 张 slim 版：{', '.join(made)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
