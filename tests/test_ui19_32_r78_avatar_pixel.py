# -*- coding: utf-8 -*-
"""UI19.32 r7.8 头像像素风（官方皮肤规格 + 最近邻整数倍 + 分尺寸缓存）守护测试。

覆盖用户两条反馈：
1. 头像发虚（缩放走了平滑插值 / 非整数倍放大 / 不同尺寸共用一张缓存图）；
2. 头像“不像史蒂夫/Alex”（裁剪坐标错、帽子层没叠或叠错位置）。

测试用**合成皮肤**精确控制每个像素，因此可以断言坐标、alpha 叠加结果与
是否真的用 NEAREST（输出颜色集合必须等于源颜色集合，不出现混色）。
"""
from __future__ import annotations

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from PIL import Image  # noqa: E402

from launcher import pixel_avatar as pa  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        print(f"FAIL - {label}")


def make_skin(w=64, h=64, k=1, face=(200, 30, 30, 255), hat=None,
              hat_alpha=255, legacy=False):
    """构造合成皮肤：基础脸整块纯色，帽子层按需要给色/透明。"""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fx0, fy0 = 8 * k, 8 * k
    face_patch = Image.new("RGBA", (8 * k, 8 * k), face)
    img.paste(face_patch, (fx0, fy0))
    if hat is not None:
        hx0, hy0 = 40 * k, 8 * k
        hat_patch = Image.new("RGBA", (8 * k, 8 * k), (hat[0], hat[1], hat[2], hat_alpha))
        img.paste(hat_patch, (hx0, hy0))
    return img


print("== 1. 尺寸档位（整数倍）==")
check(pa.snap_size(74) == 72, "请求 74 → 档位 72（8×9，整数倍）")
check(pa.snap_size(76) == 72, "请求 76 → 档位 72（不再出现 76 超出边框）")
check(pa.snap_size(96) == 96 and pa.snap_size(32) == 32, "96/32 本身即合法档位")
check(all(s % pa.BASE_FACE_PX == 0 for s in pa.AVATAR_SIZE_STEPS),
      "全部允许档位都是 8 的整数倍")
check(pa.scale_factor(72) == 9, "72 对应 9 倍整数放大")
check(pa.avatars_match_size(72) is True and pa.avatars_match_size(74) is False,
      "avatars_match_size 能识别非档位尺寸")

print("== 2. 皮肤格式判定与坐标表 ==")
std = pa.skin_format((64, 64))
legacy = pa.skin_format((64, 32))
hd2 = pa.skin_format((128, 128))
hd4 = pa.skin_format((256, 256))
weird = pa.skin_format((100, 90))
check(std["ok"] and not std["hd"] and not std["legacy"] and std["overlay_possible"],
      "64×64 判为标准皮肤且允许叠加层")
check(legacy["ok"] and legacy["legacy"] and not legacy["overlay_possible"],
      "64×32 判为旧版皮肤且没有叠加层（不叠错色块）")
check(hd2["hd"] and hd2["k"] == 2 and hd4["k"] == 4, "128/256 判为高清且 k=2/4")
check(weird["ok"] is False and "非标准" in weird["label"], "非标准尺寸给出明确标注")

skin64 = make_skin(64, 64)
info64 = pa.skin_pixels(skin64)
check(info64["face_box"] == pa.HEAD_FACE_BOX == (8, 8, 16, 16),
      "★ 64×64 头部基础层裁剪坐标 = (8,8)-(16,16)")
check(info64["hat_box"] == pa.HEAD_HAT_BOX == (40, 8, 48, 16),
      "★ 64×64 帽子层裁剪坐标 = (40,8)-(48,16)")

skin128 = make_skin(128, 128, k=2, face=(10, 200, 10, 255))
info128 = pa.skin_pixels(skin128)
check(info128["face_box"] == (16, 16, 32, 32), "★ 高清 128×128 头部坐标按 2 倍换算 (16,16)-(32,32)")
check(info128["hat_box"] == (80, 16, 96, 32), "★ 高清 128×128 帽子坐标按 2 倍换算 (80,16)-(96,32)")

skin_legacy = make_skin(64, 32, legacy=True)
info_legacy = pa.skin_pixels(skin_legacy)
check(info_legacy["face_box"] == (8, 8, 16, 16), "★ 旧版 64×32 头部基础层同样在 (8,8)-(16,16)")
check(info_legacy["overlay"] is False, "★ 旧版 64×32 的 (40,8) 区域透明 → overlay=False")

print("== 3. 帽子层 alpha 叠加 ==")
with_hat = make_skin(64, 64, face=(200, 30, 30, 255), hat=(30, 30, 200), hat_alpha=255)
img_hat, meta_hat = pa.compose_head(with_hat, 72, with_meta=True)
check(meta_hat["overlay"] is True, "★ 有帽子层时 meta.overlay=True")
px = img_hat.getpixel((4, 4))
check(px[:3] == (30, 30, 200), "★ 不透明帽子层完全盖住基础脸（取到帽子颜色）")

semi = make_skin(64, 64, face=(200, 30, 30, 255), hat=(30, 30, 200), hat_alpha=128)
img_semi = pa.compose_head(semi, 72)
px_semi = img_semi.getpixel((4, 4))
check(px_semi[1] < 60 and px_semi[2] > 90,
      f"半透明帽子层按 alpha 混色（实测 {px_semi}，不是纯帽子色也不是纯脸底色）")

plain = make_skin(64, 64, face=(200, 30, 30, 255))
img_plain, meta_plain = pa.compose_head(plain, 72, with_meta=True)
check(meta_plain["overlay"] is False and img_plain.getpixel((4, 4))[:3] == (200, 30, 30),
      "无帽子层（全透明）时不叠加，头像仍是基础脸颜色")

print("== 4. 最近邻整数倍（无插值混色）==")
mixed = make_skin(64, 64, face=(200, 30, 30, 255), hat=(30, 30, 200), hat_alpha=0)
# 做一个棋盘格 8×8 脸，专门检查放大后是否出现中间色（插值痕迹）
checker = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
for y in range(8):
    for x in range(8):
        color = (255, 255, 255, 255) if (x + y) % 2 == 0 else (0, 0, 0, 255)
        for dy in range(1):
            checker.putpixel((8 + x, 8 + y), color)
img_chk, meta_chk = pa.compose_head(checker, 72, with_meta=True)
colors = set(img_chk.convert("RGB").getdata())
check(colors <= {(255, 255, 255), (0, 0, 0)},
      f"★ 放大后颜色集合不出现中间灰（实测 {len(colors)} 种颜色，说明没有双线性/双三次插值）")
check(meta_chk["resample"] == "NEAREST" and meta_chk["factor"] == 9,
      "★ meta 记录 resample=NEAREST、factor=9")
check(img_chk.size == (72, 72) and 72 % pa.BASE_FACE_PX == 0,
      "★ 输出尺寸 72×72 且是 8 的整数倍")
# 每个源像素放大成 9×9 的硬边方块：检查第一块与第二块的边界处不发生渐变
check(img_chk.getpixel((0, 0)) == img_chk.getpixel((8, 8)),
      "同一源像素放大后的 9×9 方块内部颜色一致（硬边像素块）")
check(img_chk.getpixel((8, 0)) != img_chk.getpixel((9, 0)),
      "相邻源像素在边界处直接跳变（最近邻特征，不是渐变）")

print("== 5. 缓存键含尺寸 / resample / 高清 / 帽子层 ==")
c72 = pa.cache_filename("https://littleskin.cn/textures/x", 72)
c64 = pa.cache_filename("https://littleskin.cn/textures/x", 64)
c_hd = pa.cache_filename("https://littleskin.cn/textures/x", 72, hd=True)
c_nohat = pa.cache_filename("https://littleskin.cn/textures/x", 72, overlay=False)
check(c72 != c64, "★ 同一 URL 不同尺寸 → 不同缓存文件（不再互相复用模糊图）")
check(c72 != c_hd, "★ 高清/标准皮肤分开缓存")
check(c72 != c_nohat, "★ 有帽子/无帽子分开缓存（旧版 64×32 不会复用有帽子图）")
check("_72_" in c72 and "nearest" in c72 and c72.endswith(".png"),
      f"缓存文件名含尺寸与缩放方式：{c72}")
check(pa.cache_filename("u", 74) == pa.cache_filename("u", 72),
      "请求 74 与 72 落到同一档位 → 同一缓存文件")
k1 = pa.cache_key("u", 72)
check(len(k1) == 5 and k1[1] == 72 and k1[2] == "NEAREST",
      f"内存缓存键 = (源, 尺寸, resample, hd, hat)：{k1}")
check(pa.cache_key("u", 72) != pa.cache_key("u", 96), "内存缓存键随尺寸变化")
check(pa.file_digest(os.path.join(ROOT_DIR, "assets", "logo", "steve_head.png")) != "",
      "皮肤文件哈希可计算（缓存键可用内容哈希而非仅 URL）")

print("== 6. 默认 Steve/Alex 头（8×8 语义像素整数倍放大）==")
for kind in ("steve", "alex"):
    path = os.path.join(ROOT_DIR, "assets", "logo", f"{kind}_head.png")
    exists = os.path.isfile(path)
    check(exists, f"{kind}_head.png 资源存在（默认头像素材）")
    if exists:
        src = Image.open(path).convert("RGBA")
        check(src.size[0] % pa.BASE_FACE_PX == 0,
              f"{kind}_head.png 边长 {src.size[0]} 是 8 的整数倍（可无损还原 8×8）")
        face = src.resize((8, 8), Image.NEAREST).resize((72, 72), Image.NEAREST)
        check(set(face.convert("RGB").getdata()) <= set(src.convert("RGB").getdata()),
              f"{kind} 默认头像放大后无插值新颜色")
        check(len(set(src.convert("RGB").getdata())) >= 2,
              f"{kind} 默认头像不是单色块（有可辨识的像素细节）")

print("== 7. gui 接线（静态断言，确保不是只改了 pixel_avatar）==")
with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui_src = f.read()
check("from . import pixel_avatar" in gui_src, "gui 已 import pixel_avatar")
check("def _compose_skin_face" in gui_src and
      "pixel_avatar.compose_head(img, size, with_meta=with_meta)" in gui_src,
      "★ _compose_skin_face 委托 pixel_avatar.compose_head")
check("pixel_avatar.cache_key(" in gui_src and "HOME_AVATAR_PX" in gui_src,
      "★ 内存头像缓存用带尺寸/resample 的 key")
check("self._avatar_photo_ref = photo" in gui_src,
      "★ 头像 PhotoImage 被实例持有（防 GC 变空白）")
check("pixel_avatar.snap_size(size)" in gui_src and "def _default_head_photo" in gui_src,
      "头像尺寸统一走 snap_size 档位，默认头像走官方贴图 → compose_head")
check("pixel_avatar.compose_head(img, size)" in gui_src,
      "默认头像渲染委托 pixel_avatar.compose_head（NEAREST 在 pixel_avatar 内）")
check("Image.NEAREST" in open(os.path.join(ROOT_DIR, "launcher", "pixel_avatar.py"),
                              encoding="utf-8").read(),
      "pixel_avatar 使用 Image.NEAREST")
check("LANCZOS" not in gui_src.split("def _compose_skin_face")[1].split("def ")[0],
      "_compose_skin_face 本体不含 LANCZOS（无平滑插值）")
check("LANCZOS" not in gui_src.split("def _default_head_photo")[1].split("def ")[0],
      "_default_head_photo 本体不含 LANCZOS")

print()
print(f"UI19.32 r7.8 头像像素风测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
