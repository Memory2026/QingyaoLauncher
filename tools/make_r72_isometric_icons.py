# -*- coding: utf-8 -*-
"""r7.2 生成四类版本分组的等距立体方块图标。

边界：
- 不手绘像素材质；所有可见面均来自 Mojang 26.4.1 client.jar 内官方贴图。
- client.jar 没有现成的方块物品栏 PNG，因此这里只做几何等距拼接、面明暗遮罩和缩放。
- 命令方块官方 front/side 贴图是 16x64 动画条，静态图标取第 0 帧 16x16。
- 输出 64/34/58px 方形 RGBA PNG，供现有 Tk Canvas 直接加载；文件名保持 r7.1 映射不变。

用法示例：
    python -m tools.make_r72_isometric_icons \
        --jar /path/to/client-26.4.1.jar \
        --out assets/logo \
        --manifest assets/logo/official_block_sources.json
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import zipfile
from typing import Iterable

from PIL import Image, ImageChops, ImageDraw

CLIENT_JAR_URL = (
    "https://piston-data.mojang.com/v1/objects/"
    "c51ee711a01fe08367403248f57ab6be85b372ac/client.jar"
)
CLIENT_JAR_SHA1 = "c51ee711a01fe08367403248f57ab6be85b372ac"
CLIENT_JAR_SIZE = 42629497

SOURCE_ENTRIES = {
    "grass_top": "assets/minecraft/textures/block/grass_block_top.png",
    "grass_side": "assets/minecraft/textures/block/grass_block_side.png",
    "dirt": "assets/minecraft/textures/block/dirt.png",
    "command_front": "assets/minecraft/textures/block/command_block_front.png",
    "command_side": "assets/minecraft/textures/block/command_block_side.png",
    "command_back": "assets/minecraft/textures/block/command_block_back.png",
    "cobblestone": "assets/minecraft/textures/block/cobblestone.png",
    "gold_block": "assets/minecraft/textures/block/gold_block.png",
    "stone": "assets/minecraft/textures/block/stone.png",
}

# 分组 -> 主图标文件名（与 gui.py GROUP_BLOCK_ICONS 保持一致）。
GROUP_FILES = {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
    "other": "stone_block.png",
}

# 主图标在旧清单中的 primary jar 条目；保留 r7.1 来源字段兼容。
PRIMARY_ENTRY = {
    "grass_block": SOURCE_ENTRIES["grass_side"],
    "command_block": SOURCE_ENTRIES["command_front"],
    "cobblestone": SOURCE_ENTRIES["cobblestone"],
    "gold_block": SOURCE_ENTRIES["gold_block"],
    "stone_block": SOURCE_ENTRIES["stone"],
}

FACE_SHADING = {"top": 1.0, "left": 0.84, "right": 0.68}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def load_jar_entry(zf: zipfile.ZipFile, name: str) -> tuple[bytes, Image.Image]:
    raw = zf.read(name)
    img = Image.open(io.BytesIO(raw))
    img.load()
    return raw, img.convert("RGBA")


def first_frame(img: Image.Image) -> Image.Image:
    """命令方块 front/side/back 为 16x64 动画条；取顶部第一帧。"""
    if img.width == 16 and img.height >= 16:
        return img.crop((0, 0, 16, 16))
    return img


def tint_grass_top(top: Image.Image, side: Image.Image) -> Image.Image:
    """grass_block_top.png 是灰度遮罩；用官方 grass_block_side.png 顶部草皮颜色着色。

    这不是重绘材质：只从官方侧面贴图采样草皮主色，再乘到官方顶面灰度纹理上。
    """
    top_gray = top.convert("L")
    samples: list[tuple[int, int, int]] = []
    for y in range(min(4, side.height)):
        for x in range(side.width):
            r, g, b, a = side.getpixel((x, y))
            if a > 200 and g > r + 8 and g > b + 3 and g > 70:
                samples.append((r, g, b))
    if samples:
        green = tuple(sum(c[i] for c in samples) // len(samples) for i in range(3))
        tint_source = "grass_block_side.png top-row average"
    else:
        # 仅在官方侧面贴图结构异常时使用；正常 26.4.1 jar 不会走到这里。
        green = (106, 170, 64)
        tint_source = "fallback grass green (unexpected official side sample)"
    solid = Image.new("RGBA", top_gray.size, (*green, 255))
    tinted = ImageChops.multiply(solid, top_gray.convert("RGBA"))
    tinted.info["tint_source"] = tint_source
    tinted.info["tint_rgb"] = green
    return tinted


def solve_affine(dst: list[tuple[float, float]], src: list[tuple[float, float]]) -> tuple[float, ...]:
    """求 source = A * dest + b 的 6 个仿射系数。"""
    rows: list[list[float]] = []
    rhs: list[float] = []
    for (x, y), (u, v) in zip(dst, src):
        rows.append([x, y, 1.0, 0.0, 0.0, 0.0])
        rhs.append(u)
        rows.append([0.0, 0.0, 0.0, x, y, 1.0])
        rhs.append(v)
    n = 6
    matrix = [rows[i][:] + [rhs[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(matrix[r][col]))
        if abs(matrix[pivot][col]) < 1e-9:
            raise ValueError("无法求解等距面仿射变换")
        matrix[col], matrix[pivot] = matrix[pivot], matrix[col]
        pivot_value = matrix[col][col]
        matrix[col] = [value / pivot_value for value in matrix[col]]
        for r in range(n):
            if r == col:
                continue
            factor = matrix[r][col]
            if factor:
                matrix[r] = [matrix[r][k] - factor * matrix[col][k] for k in range(n + 1)]
    return tuple(matrix[i][n] for i in range(n))


def shade_face(face: Image.Image, factor: float) -> Image.Image:
    if abs(factor - 1.0) < 1e-6:
        return face
    r, g, b, a = face.split()
    r = r.point(lambda p: min(255, int(p * factor + 0.5)))
    g = g.point(lambda p: min(255, int(p * factor + 0.5)))
    b = b.point(lambda p: min(255, int(p * factor + 0.5)))
    return Image.merge("RGBA", (r, g, b, a))


def paste_face(
    canvas: Image.Image,
    texture: Image.Image,
    dst_quad: list[tuple[float, float]],
    factor: float,
) -> None:
    width, height = canvas.size
    src_quad = [(0.0, 0.0), (float(texture.width), 0.0),
                (float(texture.width), float(texture.height)), (0.0, float(texture.height))]
    coeffs = solve_affine(dst_quad[:3], src_quad[:3])
    transformed = texture.transform((width, height), Image.AFFINE, coeffs, resample=Image.NEAREST)
    transformed = shade_face(transformed, factor)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).polygon(dst_quad, fill=255)
    canvas.paste(transformed, (0, 0), mask)


def make_isometric_cube(
    faces: dict[str, Image.Image],
    master_size: int = 320,
    cube_scale: int = 8,
    padding: int = 32,
) -> Image.Image:
    """用官方三面贴图拼出方形等距立方体；透明背景，不画额外材质。"""
    n = 16
    s = cube_scale
    ox = oy = padding
    top_back = (ox + n * s, oy)
    top_right = (ox + 2 * n * s, oy + n * s / 2)
    top_front = (ox + n * s, oy + n * s)
    top_left = (ox, oy + n * s / 2)
    bottom_front = (ox + n * s, oy + 2 * n * s)
    bottom_right = (ox + 2 * n * s, oy + 3 * n * s / 2)
    bottom_left = (ox, oy + 3 * n * s / 2)

    canvas = Image.new("RGBA", (master_size, master_size), (0, 0, 0, 0))
    # 先贴左右侧面，再贴顶面，保证顶面边缘覆盖在侧面之上。
    paste_face(canvas, faces["left"], [top_left, top_front, bottom_front, bottom_left], FACE_SHADING["left"])
    paste_face(canvas, faces["right"], [top_front, top_right, bottom_right, bottom_front], FACE_SHADING["right"])
    paste_face(canvas, faces["top"], [top_back, top_right, top_front, top_left], FACE_SHADING["top"])
    return canvas


def build_face_set(group: str, textures: dict[str, Image.Image]) -> dict[str, Image.Image]:
    if group == "release":
        top = tint_grass_top(textures["grass_top"], textures["grass_side"])
        side = textures["grass_side"]
        return {"top": top, "left": side, "right": side}
    if group == "snapshot":
        front = first_frame(textures["command_front"])
        side = first_frame(textures["command_side"])
        return {"top": side, "left": side, "right": front}
    if group == "old":
        return {"top": textures["cobblestone"], "left": textures["cobblestone"], "right": textures["cobblestone"]}
    if group == "april_fools":
        return {"top": textures["gold_block"], "left": textures["gold_block"], "right": textures["gold_block"]}
    return {"top": textures["stone"], "left": textures["stone"], "right": textures["stone"]}


# r7.5：36px 用于展开版本条目卡片；保留 1px 对称安全边距，避免底部尖点贴边。
OUTPUT_FIT_PADDING = {64: 3, 34: 1, 36: 1, 58: 2}


def fit_master_to_size(master: Image.Image, size: int, padding: int) -> Image.Image:
    """按非透明主体包围盒居中裁切，再缩放到 size-2*padding 的方形画布。

    r7.4：原 master 直接缩放会保留较大的透明边距；这里只做几何裁切/居中，不重绘材质。
    先把包围盒补成正方形，避免任何非方形异常资源被拉伸。
    """
    bbox = master.getchannel("A").getbbox()
    cropped = master.crop(bbox) if bbox is not None else master
    w, h = cropped.size
    side = max(w, h)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(cropped, ((side - w) // 2, (side - h) // 2), cropped)
    inner = max(1, int(size) - 2 * int(padding))
    resized = square.resize((inner, inner), Image.LANCZOS)
    output = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    output.paste(resized, ((size - inner) // 2, (size - inner) // 2), resized)
    return output


def write_packaged_images(
    master: Image.Image,
    out_dir: str,
    stem: str,
    sizes: Iterable[int],
) -> dict[str, dict[str, object]]:
    packaged: dict[str, dict[str, object]] = {}
    os.makedirs(out_dir, exist_ok=True)
    for size in sizes:
        filename = f"{stem}.png" if size == max(sizes) else f"{stem}_{size}.png"
        # 主图固定 64px；其余精确尺寸按现有加载器命名。
        if size == 64:
            filename = f"{stem}.png"
        path = os.path.join(out_dir, filename)
        padding = OUTPUT_FIT_PADDING.get(int(size), max(1, round(int(size) * 0.05)))
        resized = fit_master_to_size(master, int(size), padding)
        resized.save(path, format="PNG", optimize=True)
        with open(path, "rb") as f:
            data = f.read()
        packaged[filename] = {
            "path": f"assets/logo/{filename}",
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "dimensions": [size, size],
            "mode": resized.mode,
            "fit_padding": padding,
            "subject_size": [size - 2 * padding, size - 2 * padding],
        }
    return packaged


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 r7.2 官方贴图等距立体版本图标")
    parser.add_argument("--jar", required=True, help="Mojang 26.4.1 client.jar 本地路径")
    parser.add_argument("--out", default="assets/logo", help="图标输出目录（相对工程根）")
    parser.add_argument("--manifest", default="assets/logo/official_block_sources.json", help="来源清单输出路径")
    parser.add_argument("--master-size", type=int, default=320)
    parser.add_argument("--cube-scale", type=int, default=8)
    parser.add_argument("--padding", type=int, default=32)
    parser.add_argument("--sizes", type=int, nargs="+", default=[64, 34, 36, 58])
    args = parser.parse_args()

    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = args.out if os.path.isabs(args.out) else os.path.join(project_root, args.out)
    manifest_path = args.manifest if os.path.isabs(args.manifest) else os.path.join(project_root, args.manifest)

    if not os.path.isfile(args.jar):
        raise FileNotFoundError(f"client.jar 不存在：{args.jar}")
    jar_size = os.path.getsize(args.jar)
    with open(args.jar, "rb") as f:
        jar_sha1 = hashlib.sha1(f.read()).hexdigest()
    if jar_size != CLIENT_JAR_SIZE or jar_sha1 != CLIENT_JAR_SHA1:
        raise ValueError(
            f"client.jar 校验失败：size={jar_size} sha1={jar_sha1}；"
            f"期望 size={CLIENT_JAR_SIZE} sha1={CLIENT_JAR_SHA1}"
        )

    source_textures: dict[str, dict[str, object]] = {}
    textures: dict[str, Image.Image] = {}
    with zipfile.ZipFile(args.jar) as zf:
        for key, entry in SOURCE_ENTRIES.items():
            raw, img = load_jar_entry(zf, entry)
            textures[key] = img
            source_textures[key] = {
                "jar_entry": entry,
                "source_url": CLIENT_JAR_URL,
                "source_url_with_entry": f"{CLIENT_JAR_URL}::{entry}",
                "source_bytes": len(raw),
                "source_sha1": sha1_bytes(raw),
                "source_sha256": sha256_bytes(raw),
                "source_dimensions": list(img.size),
                "source_mode": img.mode,
            }

    icons: dict[str, dict[str, object]] = {}
    group_to_stem = {
        "release": "grass_block",
        "snapshot": "command_block",
        "old": "cobblestone",
        "april_fools": "gold_block",
        "other": "stone_block",
    }
    for group, stem in group_to_stem.items():
        faces = build_face_set(group, textures)
        master = make_isometric_cube(
            faces,
            master_size=args.master_size,
            cube_scale=args.cube_scale,
            padding=args.padding,
        )
        packaged = write_packaged_images(master, out_dir, stem, args.sizes)
        primary_entry = PRIMARY_ENTRY[stem]
        # 从已读取的 source_textures 取主条目哈希，避免重复打开 jar。
        primary_key = next(k for k, v in SOURCE_ENTRIES.items() if v == primary_entry)
        primary_meta = source_textures[primary_key]
        composite_faces: dict[str, dict[str, object]] = {}
        for face_name, texture in faces.items():
            if group == "release" and face_name == "top":
                source_key = "grass_top"
            elif group == "release":
                source_key = "grass_side"
            elif group == "snapshot" and face_name == "right":
                source_key = "command_front"
            elif group == "snapshot":
                source_key = "command_side"
            elif group == "old":
                source_key = "cobblestone"
            elif group == "april_fools":
                source_key = "gold_block"
            else:
                source_key = "stone"
            meta = source_textures[source_key]
            face_meta: dict[str, object] = {
                "source_key": source_key,
                "jar_entry": meta["jar_entry"],
                "source_sha256": meta["source_sha256"],
                "source_dimensions": meta["source_dimensions"],
                "shading_factor": FACE_SHADING[face_name],
            }
            if group == "release" and face_name == "top":
                face_meta["tint"] = {
                    "method": "sample_official_grass_side_top_rows_and_multiply_gray_top",
                    "tint_source": faces["top"].info.get("tint_source"),
                    "tint_rgb": list(faces["top"].info.get("tint_rgb", ())),
                    "note": "仅从官方 grass_block_side.png 采样草皮色并乘到官方灰度顶面，不手绘材质。",
                }
            composite_faces[face_name] = face_meta
        icon_meta: dict[str, object] = {
            "group": group,
            "jar_entry": primary_entry,
            "source_url": CLIENT_JAR_URL,
            "source_url_with_entry": f"{CLIENT_JAR_URL}::{primary_entry}",
            "source_bytes": primary_meta["source_bytes"],
            "source_sha1": primary_meta["source_sha1"],
            "source_sha256": primary_meta["source_sha256"],
            "source_dimensions": primary_meta["source_dimensions"],
            "selected_frame": None,
            "composite": {
                "method": "geometric_isometric_face_composite",
                "description": "基于官方顶面/正面/侧面贴图做等距几何拼接与面明暗遮罩；不是 Mojang 现成物品栏图标，也未重绘像素材质。",
                "master_size": args.master_size,
                "cube_source_size": 16,
                "cube_scale": args.cube_scale,
                "padding": args.padding,
                "output_fit_method": "alpha_bbox_crop_center_fit",
                "output_fit_padding": OUTPUT_FIT_PADDING,
                "face_shading": FACE_SHADING,
                "source_faces": composite_faces,
            },
            "packaged_files": packaged,
        }
        if group == "snapshot":
            frame = first_frame(textures["command_front"])
            frame_buf = io.BytesIO()
            frame.save(frame_buf, format="PNG")
            icon_meta["selected_frame"] = {
                "frame_index": 0,
                "frame_box": [0, 0, 16, 16],
                "frame_png_sha256": sha256_bytes(frame_buf.getvalue()),
                "frame_dimensions": list(frame.size),
            }
        icons[stem] = icon_meta

    manifest = {
        "schema": "qingyao-r72-official-isometric-block-icons-v1",
        "version_id": "26.4.1",
        "client_jar_url": CLIENT_JAR_URL,
        "client_jar_sha1": CLIENT_JAR_SHA1,
        "client_jar_sha256": sha256_bytes(open(args.jar, "rb").read()),
        "client_jar_size": CLIENT_JAR_SIZE,
        "rendering": {
            "mode": "isometric_geometric_composite",
            "source_pixel_scale": "NEAREST",
            "master_size": args.master_size,
            "cube_source_size": 16,
            "cube_scale": args.cube_scale,
            "padding": args.padding,
            "sizes": args.sizes,
            "output_fit_method": "alpha_bbox_crop_center_fit",
            "output_fit_padding": OUTPUT_FIT_PADDING,
            "face_shading": FACE_SHADING,
            "square_crop": "命令方块 front/side/back 为 16x64 动画条；静态图标取第 0 帧 16x16。",
            "no_hand_drawn_material": True,
            "official_ready_icon": "client.jar 未提供现成方块物品栏 PNG；使用官方 block 模型对应贴图几何拼接。",
        },
        "source_textures": source_textures,
        "icons": icons,
        "source_note": (
            "官方贴图从 26.4.1 client.jar 提取；client.jar SHA-1 已与版本 JSON 校验一致。"
            "r7.2 在 r7.1 平面官方贴图基础上，仅做等距几何拼接、面明暗遮罩和方形缩放；"
            "输出为基于官方材质的几何合成图，不是 Mojang 现成立体物品图标。"
        ),
    }
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已生成 {len(icons)} 组立体图标到 {out_dir}")
    print(f"已写入来源清单 {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
