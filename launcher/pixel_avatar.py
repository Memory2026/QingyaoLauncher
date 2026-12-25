# -*- coding: utf-8 -*-
"""r7.8 头像渲染：按 Minecraft 官方皮肤规格取图 + 最近邻整数倍放大 + 分尺寸缓存。

用户反馈（r7.8）：
1. 头像发虚、边缘被插值糊掉，不如 PCL 那种硬边像素方块；
2. 头像“看起来不像史蒂夫/Alex”，怀疑裁剪区域错、帽子层没叠或叠错。

按官方皮肤规格实现（坐标表）：

===========  =========================  ===========================
部位          标准 64×64 / 64×32         高清 HS（w=64k, k≥2）
===========  =========================  ===========================
头部基础正面  x 8..16 , y 8..16          乘 k：x 8k..16k , y 8k..16k
帽子/叠加正面 x 40..48, y 8..16          乘 k：x 40k..48k, y 8k..16k
===========  =========================  ===========================

- 64×32（1.7 及更早的旧版皮肤）没有叠加层，``(40,8)`` 区域是透明未定义区，
  按 alpha 检测：全透明则判定 ``overlay=False``，不会叠出错误色块；
- 高清皮肤先用 ``k = w / 64`` 换算坐标再裁，保证裁到的仍是 8×8 语义像素；
- 裁出的 8×8（高清是 8k×8k，先降采样到 8×8 语义格）头部只允许 ``Image.NEAREST``
  整数倍放大；目标尺寸一律落到 8 的整数倍档位（``snap_size``）；
- 缓存键包含 ``(皮肤文件哈希, 是否高清, 目标尺寸, resample, 是否含帽子层)``，
  避免复用旧包生成的模糊头像或把“无帽子”误当“有帽子”。

本模块不 import Tk，headless 可测。
"""
from __future__ import annotations

import hashlib

#: 唯一的像素放大方式：最近邻（任何平滑插值都会把像素风糊掉）。
AVATAR_RESAMPLE = "NEAREST"

#: Minecraft 皮肤头部正面是 8×8 像素（基础层与叠加层同尺寸）。
BASE_FACE_PX = 8

#: 允许的头像显示尺寸档位：全部是 8 的整数倍，保证整数倍放大、像素块大小一致。
AVATAR_SIZE_STEPS = (32, 40, 48, 56, 64, 72, 80, 88, 96, 112, 128)

#: 首页大头像默认档位（原实现写死 74，改成 72 = 8×9，正好整数倍）。
HOME_AVATAR_PX = 72

#: 账户列表小头像默认档位。
ROW_AVATAR_PX = 32

#: 头部正面基础层坐标（以 64×64 皮肤为基准）。
HEAD_FACE_BOX = (8, 8, 16, 16)
#: 帽子/叠加层正面坐标（以 64×64 皮肤为基准）。
HEAD_HAT_BOX = (40, 8, 48, 16)

#: 支持的标准皮肤边长（k=1 标准、k≥2 高清）。
_SKIN_WIDTHS = (64, 128, 256, 512)


def snap_size(requested, base: int = BASE_FACE_PX) -> int:
    """把请求尺寸落到 ``base``（默认 8）的整数倍档位，向下取整并限幅。"""
    try:
        want = int(requested)
    except (TypeError, ValueError):
        want = HOME_AVATAR_PX
    want = max(base, min(512, want))
    return max(base, (want // base) * base)


def scale_factor(requested, base: int = BASE_FACE_PX) -> int:
    """返回整数放大倍数（8 → 72 就是 9 倍）。"""
    return max(1, snap_size(requested, base) // base)


def avatars_match_size(requested: int) -> bool:
    """请求尺寸是否已经是合法档位（未命中即说明有非整数倍缩放隐患）。"""
    return snap_size(requested) == int(requested)


def skin_format(size) -> dict:
    """判定皮肤贴图格式：``64×64`` / ``64×32``（legacy）/ 高清 ``k×64``。

    返回 ``{"ok", "width", "height", "k", "hd", "legacy", "overlay_possible", "label"}``。
    """
    try:
        w, h = int(size[0]), int(size[1])
    except (TypeError, IndexError, ValueError):
        return {"ok": False, "width": 0, "height": 0, "k": 1, "hd": False,
                "legacy": False, "overlay_possible": False, "label": "未知尺寸"}
    k = w // 64 if w >= 64 else 0
    ok = bool(k) and w == 64 * k and h in (32 * k, 64 * k)
    legacy = bool(ok) and h == 32 * k
    label = ("旧版 64×32 皮肤" if legacy and k == 1 else
             f"高清 {w}×{h} 皮肤" if k >= 2 else f"标准 {w}×{h} 皮肤")
    return {
        "ok": ok,
        "width": w,
        "height": h,
        "k": max(1, k),
        "hd": k >= 2,
        "legacy": legacy,
        # 叠加层只在 64×(64k) 布局里定义；旧版 64×32 没有叠加层。
        "overlay_possible": bool(ok) and not legacy,
        "label": label if ok else f"非标准尺寸 {w}×{h}（按比例强行换算）",
    }


def _scaled_box(box, k: int):
    """把 64×64 基准坐标按倍数 ``k`` 换算成真实像素坐标。"""
    x0, y0, x1, y1 = box
    return (x0 * k, y0 * k, x1 * k, y1 * k)


def skin_pixels(skin_img) -> dict:
    """返回 ``{format, face_box, hat_box, overlay}``（真实像素坐标 + 叠加层是否有效）。"""
    fmt = skin_format(skin_img.size)
    k = fmt["k"]
    face_box = _scaled_box(HEAD_FACE_BOX, k)
    hat_box = _scaled_box(HEAD_HAT_BOX, k)
    overlay = False
    if fmt["ok"] and fmt["overlay_possible"]:
        try:
            alpha = skin_img.crop(hat_box).convert("RGBA").getchannel("A")
            overlay = (alpha.getextrema()[1] or 0) > 0
        except Exception:  # noqa: BLE001
            overlay = False
    return {"format": fmt, "face_box": face_box, "hat_box": hat_box, "overlay": overlay}


def compose_head(skin_img, size: int = HOME_AVATAR_PX, with_meta: bool = False):
    """按官方规格裁头部正面（基础层 + 帽子层 alpha 叠加），NEAREST 整数倍放大。

    返回 ``PIL.Image``（边长 = ``snap_size(size)``）；``with_meta=True`` 时返回
    ``(image, meta)``，meta 含格式判定、真实裁剪坐标、是否叠加帽子层、缩放倍数。
    """
    from PIL import Image

    target = snap_size(size)
    info = skin_pixels(skin_img)
    fmt = info["format"]
    k = fmt["k"]

    def region(box):
        return skin_img.crop(box).convert("RGBA")

    base = region(info["face_box"])
    if k > 1 and base.size != (BASE_FACE_PX, BASE_FACE_PX):
        # 高清皮肤：把 8k×8k 的头部降采样回 8×8 语义格（最近邻取样，保持原色不插值）。
        base = base.resize((BASE_FACE_PX, BASE_FACE_PX), Image.NEAREST)
    face = Image.new("RGBA", (BASE_FACE_PX, BASE_FACE_PX), (0, 0, 0, 0))
    face.paste(base, (0, 0), base)

    overlay_applied = False
    if info["overlay"]:
        hat = region(info["hat_box"])
        if k > 1 and hat.size != (BASE_FACE_PX, BASE_FACE_PX):
            hat = hat.resize((BASE_FACE_PX, BASE_FACE_PX), Image.NEAREST)
        face.paste(hat, (0, 0), hat)     # 透明像素由自身 alpha 作蒙版跳过
        overlay_applied = True

    factor = target // BASE_FACE_PX
    out = face.resize((BASE_FACE_PX * factor, BASE_FACE_PX * factor), Image.NEAREST)
    if out.size != (target, target):
        out = out.resize((target, target), Image.NEAREST)

    if not with_meta:
        return out
    meta = {
        "size": target,
        "factor": factor,
        "resample": AVATAR_RESAMPLE,
        "overlay": overlay_applied,
        "face_box": info["face_box"],
        "hat_box": info["hat_box"],
        "format": fmt,
    }
    return out, meta


def file_digest(path: str) -> str:
    """皮肤文件内容哈希（用于缓存键，比 URL 更可靠：URL 相同内容也可能变）。"""
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()[:24]
    except Exception:  # noqa: BLE001
        return ""


def cache_filename(url: str, size: int, resample: str = AVATAR_RESAMPLE,
                   hd: bool = False, overlay: bool = True, digest: str = "") -> str:
    """磁盘缓存文件名。

    ``<源哈希>_face_<尺寸>_<resample>_<hd|sd>_<hat|nohat>.png``：尺寸、缩放方式、
    高清标记、帽子层标记全部进文件名，旧包（74px / 平滑插值 / 错层）缓存不会被误用。
    """
    src = digest or hashlib.sha1(
        str(url or "").encode("utf-8", "ignore")).hexdigest()[:24]
    return (f"{src}_face_{snap_size(size)}_{str(resample).lower()}_"
            f"{'hd' if hd else 'sd'}_{'hat' if overlay else 'nohat'}.png")


def cache_key(url: str, size: int, resample: str = AVATAR_RESAMPLE,
              hd: bool = False, overlay: bool = True, digest: str = "") -> tuple:
    """内存缓存键：``(源, 尺寸, resample, 高清, 帽子层)``，缺一项就会串图。"""
    src = digest or str(url or "")
    return (src, snap_size(size), str(resample).upper(), bool(hd), bool(overlay))
