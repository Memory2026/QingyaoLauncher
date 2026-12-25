# -*- coding: utf-8 -*-
"""r7.1 守护测试：首页品牌块上移/同列对齐 + 版本四类官方方块材质。

云主机没有真实 Windows Tk 显示环境，本测试只做源码静态契约、资源哈希、PIL 尺寸和
模块导入检查；不伪造 Windows 像素截图。最终视觉间距、DPI 缩放和末行滚动裁切仍需
Windows 实机确认。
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

from launcher import branding, gui, mc_icons  # noqa: E402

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


def slice_method(source: str, start: str) -> str:
    i = source.index(start)
    nxt = source.find("\n    def ", i + len(start))
    return source[i:nxt if nxt != -1 else len(source)]


source = read_gui()

# ---------------- 1. r7.1 首页品牌块：顶部内容行、同列基准、内部尺寸不变 ----------------
home_start = source.index("def _build_home_page(")
home_end = source.index("def _build_resources_page(", home_start)
home_src = source[home_start:home_end]
# r7.9：首页左列顶部的「小 Logo + Qingyao 名称」品牌条整条删除（用户截图要求）。
check("def _build_home_brand_block(" not in source,
      "首页品牌块构建方法已删除")
check("def _load_brand_logo_photo(" not in source,
      "品牌 Logo 加载辅助方法一并删除，不留死代码")
check("self.home_brand_block" not in home_src,
      "首页左列不再挂 home_brand_block 容器，账户卡上方不留空白行")
check(source.count("text=ui_text.BRAND") == 0,
      "内容区不再渲染 Qingyao 名称文字")
check('acct.grid(row=0, column=0, sticky="ew")' in home_src,
      "账户卡回到左列第 0 行，成为首个可见控件")
check('launch.grid(row=2, column=0, sticky="ew", pady=(14, 0))' in home_src,
      "启动卡上移到第 2 行仍落底")
check('FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")' in source,
      "字体常量 FONT_BOLD 保留（账户卡等处仍在使用）")

# 原生标题栏和系统按钮不改造。
check("root.title(LAUNCHER_NAME)" in source, "Windows 原生标题文字保留")
check("self.root.overrideredirect" not in source and "root.overrideredirect" not in source,
      "主窗口不使用 overrideredirect 隐藏原生标题栏")
check("def _build_window_controls" not in source, "不存在自绘窗口控制按钮容器")
check('self.root.protocol("WM_DELETE_WINDOW", self._on_close)' in source,
      "原生关闭协议仍绑定既有关闭逻辑")

# ---------------- 2. r7.1 版本图标：四类分组官方材质映射 ----------------
expected_group_icons = {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
    "other": "stone_block.png",
}
for group, filename in expected_group_icons.items():
    check(f'"{group}": "{filename}"' in source,
          f"GUI 分组图标映射保留 {group} -> {filename}")

check(mc_icons.VERSION_GROUP_CANDIDATES["release"][0].endswith("grass_block_top.png"),
      "运行时官方候选：正式版首选草方块顶面")
check(mc_icons.VERSION_GROUP_CANDIDATES["snapshot"][0].endswith("command_block_front.png"),
      "运行时官方候选：预览版/RC 首选命令方块正面")
check(mc_icons.VERSION_GROUP_CANDIDATES["old"][0].endswith("cobblestone.png"),
      "运行时官方候选：远古版首选原石")
check(mc_icons.VERSION_GROUP_CANDIDATES["april_fools"][0].endswith("gold_block.png"),
      "运行时官方候选：愚人节版首选黄金块")

row_src = slice_method(source, "def _build_version_row")
check("width=36, height=36" in row_src and "self._draw_version_icon(icon, 36, group)" in row_src,
      "版本条目图标为 r7.5 的 36x36 安全 Canvas，并按分组绘制")
latest_src = slice_method(source, "def _render_latest_version_card")
check("width=58, height=58" in latest_src and '_draw_version_icon(icon, 58, "release")' in latest_src,
      "最新版本 26.4.1 卡片仍为 58x58 正式版草方块")

draw_src = slice_method(source, "def _draw_version_icon")
check("_load_group_block_photo(group, size)" in draw_src,
      "版本图标优先使用包内分组官方材质")
check("mc_icons.version_icon_photo" in draw_src,
      "本机已安装游戏官方贴图作为补充来源保留")
block_loader_src = slice_method(source, "def _load_group_block_photo")
check("side = min(w, h)" in block_loader_src and "img.crop(" in block_loader_src,
      "包内图标加载器对非方形资源先居中裁方，避免拉伸/压扁")
check("Image.LANCZOS" in block_loader_src,
      "可选 Pillow 高质量缩放路径保留")

# 版本分组默认收起、rail 无旧大品牌行、最新卡片保留等 r7 口径不回退。
check("self.version_group_expanded: dict[str, bool] = {}" in source,
      "版本分组初始展开状态为空，默认全部收起")
check("bool(self.version_group_expanded.get(key, False))" in source,
      "分组条按 False 默认收起")
versions_start = source.index("def _build_versions_page(")
versions_end = source.index("def _build_resources_page(", versions_start)
versions_src = source[versions_start:versions_end]
check("_build_rail_brand" not in versions_src and "_build_home_brand_block" not in versions_src,
      "版本页 rail 不恢复旧大品牌行，也不放置首页品牌块")
check("self._render_latest_version_card(latest)" in source,
      "最新版本卡片仍独立渲染")
check("pady=(0, 16)" in versions_src,
      "版本列表底部保留额外留白，降低末行被滚动区底边视觉裁切的风险")

# ---------------- 3. 包内官方资源、尺寸与哈希 ----------------
meta_path = os.path.join(ROOT, "assets", "logo", "official_block_sources.json")
check(os.path.isfile(meta_path), "官方方块来源清单 assets/logo/official_block_sources.json 存在")
if os.path.isfile(meta_path):
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    check(meta.get("version_id") == "26.4.1", "来源清单对应 26.4.1 官方版本")
    client_url = meta.get("client_jar_url", "")
    check(client_url.startswith("https://piston-data.mojang.com/v1/objects/"),
          "client.jar 来源为 Mojang 官方 piston-data 域名")
    check(len(meta.get("client_jar_sha1", "")) == 40, "client.jar SHA-1 已记录")
    check(meta.get("client_jar_size") == 42629497, "client.jar 大小与版本 JSON 记录一致")

    expected_source_sha256 = {
        "grass_block": "76a677640eb91d6a9aed844bc66e329b1894f89e241a0071333b6678c0854580",
        "command_block": "cb1594f5b62e212cea5dc0b703e527343c1a8607e4ada7a277342552c6bed299",
        "cobblestone": "bcda95fdf5afa91747657aa198fc0b69ebf44141de30a718075f74045e9a5def",
        "gold_block": "75d99ac8de448cfbf35a5688b773dac2c517ca696fe87459b63115af3794937b",
        "stone_block": "b5e10adc72442bfb257ce7ba0b9bbe36475a0c8cdfec89b80dc9517203ff3e9f",
    }
    icons = meta.get("icons", {})
    expected_stems = {filename[:-4] for filename in expected_group_icons.values()}
    check(set(icons) == expected_stems, "来源清单覆盖五类包内方块（四类分组 + other 石头兜底）")
    for group, filename in expected_group_icons.items():
        stem = filename[:-4]
        icon_meta = icons.get(stem, {})
        check(icon_meta.get("group") == group, f"来源清单分组映射正确：{stem} -> {group}")
        check(icon_meta.get("source_url") == client_url, f"{stem} 来源 URL 指向官方 client.jar")
        check(icon_meta.get("jar_entry", "").startswith("assets/minecraft/textures/block/"),
              f"{stem} jar 条目位于官方 block 贴图目录")
        check(icon_meta.get("source_sha256") == expected_source_sha256[stem],
              f"{stem} 原始官方贴图 SHA-256 与提取记录一致")
        check(isinstance(icon_meta.get("source_dimensions"), list)
              and len(icon_meta["source_dimensions"]) == 2,
              f"{stem} 原始贴图尺寸已记录")

        for size in (64, 34, 58):
            packaged_filename = f"{stem}.png" if size == 64 else f"{stem}_{size}.png"
            rel_path = os.path.join("assets", "logo", packaged_filename)
            abs_path = os.path.join(ROOT, rel_path)
            check(os.path.isfile(abs_path), f"包内图标存在：{rel_path}")
            if not os.path.isfile(abs_path):
                continue
            with Image.open(abs_path) as im:
                check(im.size == (size, size), f"{packaged_filename} 为 {size}x{size} 方形，无拉伸/压扁")
                check(im.getbbox() is not None, f"{packaged_filename} 有非透明像素内容")
            actual_sha256 = hashlib.sha256(open(abs_path, "rb").read()).hexdigest()
            packaged_meta = icon_meta.get("packaged_files", {}).get(packaged_filename, {})
            check(packaged_meta.get("sha256") == actual_sha256,
                  f"{packaged_filename} 打包文件 SHA-256 与来源清单一致")

    command_meta = icons.get("command_block", {})
    check(command_meta.get("source_dimensions") == [16, 64],
          "命令方块原始官方贴图为 16x64 动画条，已在清单记录")
    frame = command_meta.get("selected_frame") or {}
    check(frame.get("frame_index") == 0 and frame.get("frame_box") == [0, 0, 16, 16],
          "命令方块静态图标取动画条首帧 16x16 方形正面")

# 包内资源可被 branding 路径解析。
for filename in expected_group_icons.values():
    check(os.path.isfile(branding.block_icon_path(filename)), f"branding 可解析 {filename}")

print()
if FAIL:
    print(f"R71_OFFICIAL_ICONS_HOME_BRAND_GUARD_FAILED: PASS={PASS} FAIL={FAIL}")
    sys.exit(1)
print(f"R71_OFFICIAL_ICONS_HOME_BRAND_GUARD_ALL_PASSED: PASS={PASS} FAIL=0")
