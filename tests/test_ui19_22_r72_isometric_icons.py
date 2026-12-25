# -*- coding: utf-8 -*-
"""r7.2 守护测试：四类版本图标等距立体合成、来源哈希、方形透明与小尺寸可用性。

本测试不依赖云主机上的 client.jar 缓存：包内清单已记录官方 jar 条目、原始贴图
SHA-256、合成方式和输出 PNG SHA-256。真实 Windows 34px 视觉清晰度仍需实机复核。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import gui, mc_icons  # noqa: E402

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


def read_gui() -> str:
    with open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8") as f:
        return f.read()


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


manifest_path = os.path.join(ROOT, "assets", "logo", "official_block_sources.json")
check(os.path.isfile(manifest_path), "r7.2 官方方块来源清单存在")
with open(manifest_path, encoding="utf-8") as f:
    manifest = json.load(f)

check(manifest.get("schema") == "qingyao-r72-official-isometric-block-icons-v1",
      "清单 schema 标记为 r7.2 等距立体图标 v1")
check(manifest.get("version_id") == "26.4.1", "清单对应官方版本 26.4.1")
check(manifest.get("client_jar_url", "").startswith("https://piston-data.mojang.com/v1/objects/"),
      "client.jar 来源为 Mojang 官方 piston-data 域名")
check(len(manifest.get("client_jar_sha1", "")) == 40, "client.jar SHA-1 已记录")
check(len(manifest.get("client_jar_sha256", "")) == 64, "client.jar SHA-256 已记录")
check(manifest.get("client_jar_size") == 42629497, "client.jar 大小与 26.4.1 版本 JSON 一致")

rendering = manifest.get("rendering", {})
check(rendering.get("mode") == "isometric_geometric_composite",
      "渲染模式为官方贴图几何等距合成")
check(rendering.get("no_hand_drawn_material") is True,
      "清单明确未手绘像素材质")
check("未提供现成" in rendering.get("official_ready_icon", ""),
      "清单记录 client.jar 未提供现成方块物品栏图标")
check(rendering.get("sizes") == [64, 34, 36, 58], "输出尺寸固定为 64/34/36/58px")

expected_groups = {
    "grass_block": "release",
    "command_block": "snapshot",
    "cobblestone": "old",
    "gold_block": "april_fools",
    "stone_block": "other",
}
expected_files = {
    "grass_block": {64: "grass_block.png", 34: "grass_block_34.png", 36: "grass_block_36.png", 58: "grass_block_58.png"},
    "command_block": {64: "command_block.png", 34: "command_block_34.png", 36: "command_block_36.png", 58: "command_block_58.png"},
    "cobblestone": {64: "cobblestone.png", 34: "cobblestone_34.png", 36: "cobblestone_36.png", 58: "cobblestone_58.png"},
    "gold_block": {64: "gold_block.png", 34: "gold_block_34.png", 36: "gold_block_36.png", 58: "gold_block_58.png"},
    "stone_block": {64: "stone_block.png", 34: "stone_block_34.png", 36: "stone_block_36.png", 58: "stone_block_58.png"},
}

icons = manifest.get("icons", {})
source_textures = manifest.get("source_textures", {})
check(set(icons) == set(expected_groups), "清单覆盖四类版本图标 + 石头兜底共五组")

for stem, expected_group in expected_groups.items():
    meta = icons.get(stem, {})
    check(meta.get("group") == expected_group, f"{stem} 分组映射正确：{expected_group}")
    check(meta.get("source_url") == manifest.get("client_jar_url"),
          f"{stem} 主来源 URL 指向官方 client.jar")
    check(meta.get("jar_entry", "").startswith("assets/minecraft/textures/block/"),
          f"{stem} 主 jar 条目位于官方 block 贴图目录")
    check(len(meta.get("source_sha256", "")) == 64, f"{stem} 原始主贴图 SHA-256 已记录")
    check(isinstance(meta.get("source_dimensions"), list) and len(meta["source_dimensions"]) == 2,
          f"{stem} 原始主贴图尺寸已记录")

    composite = meta.get("composite", {})
    check(composite.get("method") == "geometric_isometric_face_composite",
          f"{stem} 使用几何等距三面合成，而非手绘材质")
    check(composite.get("master_size") == 320 and composite.get("cube_source_size") == 16,
          f"{stem} 合成主画布与源像素尺寸已记录")
    faces = composite.get("source_faces", {})
    check(set(faces) == {"top", "left", "right"}, f"{stem} 立体图包含顶面/左面/右面三个官方贴图面")
    for face_name in ("top", "left", "right"):
        face = faces.get(face_name, {})
        source_key = face.get("source_key", "")
        src = source_textures.get(source_key, {})
        check(source_key in source_textures, f"{stem}.{face_name} 来源键存在：{source_key}")
        check(face.get("jar_entry") == src.get("jar_entry"),
              f"{stem}.{face_name} jar 条目与 source_textures 一致")
        check(face.get("source_sha256") == src.get("source_sha256"),
              f"{stem}.{face_name} 原始贴图 SHA-256 可追溯")
        check(face.get("source_dimensions") == src.get("source_dimensions"),
              f"{stem}.{face_name} 原始贴图尺寸可追溯")
        check(isinstance(face.get("shading_factor"), (int, float)),
              f"{stem}.{face_name} 面明暗系数已记录")

    if stem == "grass_block":
        top_face = faces.get("top", {})
        tint = top_face.get("tint", {})
        check(tint.get("method") == "sample_official_grass_side_top_rows_and_multiply_gray_top",
              "草方块顶面使用官方侧面草色采样并乘到官方灰度顶面")
        check(len(tint.get("tint_rgb", [])) == 3, "草方块顶面着色 RGB 已记录")
    if stem == "command_block":
        selected = meta.get("selected_frame", {})
        check(selected.get("frame_index") == 0, "命令方块静态图标取动画条第 0 帧")
        check(selected.get("frame_box") == [0, 0, 16, 16], "命令方块首帧裁剪框为 16x16 方形")
        check(meta.get("source_dimensions") == [16, 64], "命令方块原始 front 贴图为 16x64 动画条")

    packaged = meta.get("packaged_files", {})
    for size, filename in expected_files[stem].items():
        rel_path = os.path.join("assets", "logo", filename)
        abs_path = os.path.join(ROOT, rel_path)
        check(os.path.isfile(abs_path), f"包内立体图标存在：{rel_path}")
        if not os.path.isfile(abs_path):
            continue
        with Image.open(abs_path) as im:
            check(im.size == (size, size), f"{filename} 为 {size}x{size} 方形")
            check(im.mode == "RGBA", f"{filename} 为 RGBA 透明背景")
            bbox = im.getbbox()
            check(bbox is not None, f"{filename} 有非透明立方体内容")
            if bbox:
                bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
                check(bw >= int(size * 0.55) and bh >= int(size * 0.55),
                      f"{filename} 立方体主体占比足够（bbox={bw}x{bh}），无过度留白")
                check(bw <= size and bh <= size, f"{filename} 立方体主体未超出画布")
            opaque = sum(1 for px in im.getdata() if px[3] > 200)
            check(opaque > size * size * 0.25, f"{filename} 不透明像素充足（{opaque}），非空白/裁切")
            check(im.getpixel((0, 0))[3] == 0 and im.getpixel((size - 1, size - 1))[3] == 0,
                  f"{filename} 四角透明，适合列表 Canvas 叠加")
        actual_sha = sha256_file(abs_path)
        check(packaged.get(filename, {}).get("sha256") == actual_sha,
              f"{filename} 输出 SHA-256 与清单一致")
        check(packaged.get(filename, {}).get("dimensions") == [size, size],
              f"{filename} 清单记录尺寸正确")

# GUI 映射和加载器保护不回退。
gui_src = read_gui()
for group, filename in {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
    "other": "stone_block.png",
}.items():
    check(f'"{group}": "{filename}"' in gui_src, f"GUI 保留 {group} -> {filename} 映射")
check("width=36, height=36" in gui_src and "_draw_version_icon(icon, 36, group)" in gui_src,
      "版本条目使用 r7.5 的 36x36 安全图标 Canvas")
check("width=58, height=58" in gui_src and '_draw_version_icon(icon, 58, "release")' in gui_src,
      "最新版本 26.4.1 卡片仍使用 58x58 正式版草方块")
loader_src = gui_src[gui_src.index("def _load_group_block_photo"):gui_src.index("def _draw_version_icon")]
check("side = min(w, h)" in loader_src and "img.crop(" in loader_src,
      "包内图标加载器保留非方形居中裁剪保护")
check("Image.LANCZOS" in loader_src, "包内图标加载器保留高质量缩放路径")
mc_src_path = os.path.join(ROOT, "launcher", "mc_icons.py")
with open(mc_src_path, encoding="utf-8") as f:
    mc_src = f.read()
check("def load_photo" in mc_src and "crop(" in mc_src,
      "mc_icons 加载器仍包含方形裁剪/缩放保护")

generator_path = os.path.join(ROOT, "tools", "make_r72_isometric_icons.py")
check(os.path.isfile(generator_path), "r7.2 立体图标生成器随包保留，可复现/审计")
with open(generator_path, encoding="utf-8") as f:
    generator_src = f.read()
check("geometric_isometric_face_composite" in generator_src,
      "生成器标记为几何等距合成")
check("no_hand_drawn_material" in generator_src or "no_hand_drawn_material" in manifest.get("rendering", {}),
      "生成器/清单保留未手绘材质声明")

print()
if FAIL:
    print(f"R72_ISOMETRIC_ICONS_GUARD_FAILED: PASS={PASS} FAIL={FAIL}")
    sys.exit(1)
print(f"R72_ISOMETRIC_ICONS_GUARD_ALL_PASSED: PASS={PASS} FAIL=0")
