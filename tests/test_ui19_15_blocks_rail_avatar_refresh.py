# -*- coding: utf-8 -*-
"""UI19.15：版本方块图标分类 + 资源页左侧分类保留 + 账户皮肤头像 + 首页刷新去重守护测试。

云主机无显示器，真实 Tk 窗口会 xcb abort；本文件以源码切片静态断言、资源检查与
纯逻辑检查为主，不创建 Tk 根窗口、不伪造截图。

跑法：``QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_15_blocks_rail_avatar_refresh.py``
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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


def read(rel: str) -> str:
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def slice_method(src: str, start: str) -> str:
    i = src.index(start)
    nxt = src.find("\n    def ", i + len(start))
    return src[i:nxt if nxt != -1 else len(src)]


gui = read("launcher/gui.py")
from launcher import branding  # noqa: E402

# ---------- 1. 版本方块图标资源存在且为 64x64 RGBA ----------
from PIL import Image  # noqa: E402

BLOCKS = {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
    "other": "stone_block.png",
}
for group, filename in BLOCKS.items():
    path = branding.block_icon_path(filename)
    check(os.path.isfile(path), f"[{group}] 方块图标资源存在：{filename}")
    if os.path.isfile(path):
        with Image.open(path) as im:
            check(im.size == (64, 64) and im.mode == "RGBA" and im.getbbox() is not None,
                  f"[{group}] {filename} 为 64x64 RGBA 且有非透明内容")

# 运行时精确尺寸变体（版本行 34、最新大卡 58），供 Tk 原生 PNG 直接加载，不硬依赖 Pillow
for group, filename in BLOCKS.items():
    stem = filename[:-4]
    for sz in (34, 58):
        sp = branding.block_icon_path(f"{stem}_{sz}.png")
        check(os.path.isfile(sp), f"[{group}] 预缩放 {sz}px 变体存在：{stem}_{sz}.png")
        if os.path.isfile(sp):
            with Image.open(sp) as im:
                check(im.size == (sz, sz) and im.getbbox() is not None,
                      f"[{group}] {stem}_{sz}.png 为 {sz}x{sz} 且有内容")

face_path = branding.face_placeholder_path()
check(os.path.isfile(face_path), "账户中性脸占位图存在：face_placeholder.png")
if os.path.isfile(face_path):
    with Image.open(face_path) as im:
        check(im.size == (64, 64) and im.getbbox() is not None, "face_placeholder.png 尺寸/内容正常")

# ---------- 2. GUI 图标分发：分组 -> 包内方块，行内按版本分组取图标 ----------
check("GROUP_BLOCK_ICONS" in gui, "gui.py 定义版本分组方块映射 GROUP_BLOCK_ICONS")
for filename in BLOCKS.values():
    check(filename in gui, f"gui.py 引用方块图标 {filename}")
draw_icon_src = slice_method(gui, "def _draw_version_icon")
check("_load_group_block_photo" in draw_icon_src, "版本图标优先走包内分组方块加载器")
check("mc_icons.version_icon_photo" in draw_icon_src, "本机真实贴图作为补充来源保留")
block_load_src = slice_method(gui, "def _load_group_block_photo")
check("_load_png_photo" in block_load_src, "方块图标优先 Tk 原生 PNG 加载（裸 Python 无需 Pillow）")
check("ImageTk" in block_load_src, "Pillow 高质量缩放仅作为可选兜底")
check("f\"{stem}_{size_i}.png\"" in block_load_src or "{stem}_{size_i}.png" in block_load_src,
      "加载器优先查找 <stem>_<size>.png 精确尺寸变体")
row_src = slice_method(gui, "def _build_version_row")
check("self._version_group_key(v)" in row_src and "self._draw_version_icon(icon, 36, group)" in row_src,
      "版本行按 _version_group_key 分组绘制 36px 图标（RC/远古/愚人节不会只看字符串）")
latest_src = slice_method(gui, "def _render_latest_version_card")
check('_draw_version_icon(icon, 58, "release")' in latest_src, "最新正式版大图标使用 release 草方块")

# ---------- 3. 资源页左侧保留顶部「原版游戏/已装版本」，点击回版本页 ----------
res_rail_src = slice_method(gui, "def _build_resources_page")
check("原版游戏" in res_rail_src and "已装版本/崩溃报告" in res_rail_src,
      "资源页左侧保留原版游戏/已装版本顶部条目（点模组后上方分类不消失）")
check("_goto_version_category" in res_rail_src, "资源页顶部条目通过 _goto_version_category 回版本页")
goto_src = slice_method(gui, "def _goto_version_category")
check('self._show_page("versions")' in goto_src and "self._show_version_category(key)" in goto_src,
      "_goto_version_category 先切到版本页再选中分类")
# 顶部导航不应恢复「资源」入口（用户明确：已删资源区不恢复）
nav_src = slice_method(gui, "def _build_navbar")
check('("resources", "资源")' not in nav_src and '"资源"' not in nav_src.split("更多")[0],
      "顶部导航不恢复已删除的资源入口（资源中心仅保留在「更多」菜单/左侧分类）")

# ---------- 4. 账户皮肤头像：缓存、线程安全、失败兜底、只更新头像 ----------
avatar_refresh_src = slice_method(gui, "def _refresh_home_avatar")
check("skin_url" in avatar_refresh_src, "头像按账户 skin_url（外置/微软/active account）取皮肤")
placeholder_src = slice_method(gui, "def _draw_avatar_placeholder")
check("official_skins.pick_default_skin" in placeholder_src and
      "_default_head_photo" in placeholder_src,
      "无皮肤/加载失败按稳定哈希从官方 9 角色取头像（不再用品牌 3D 头像）")
fetch_src = slice_method(gui, "def _fetch_skin_image")
cache_path_src = slice_method(gui, "def _skin_cache_path")
check("skin_cache.face_path" in cache_path_src and
      "branding.project_root()" in cache_path_src,
      "★ 皮肤磁盘缓存按 (账户 uuid, 皮肤哈希, 尺寸, resample, 帽子层) 存到 cache/skins（离线可复用）")
check("ImageTk" not in fetch_src and "Image.open" in fetch_src,
      "皮肤后台线程只下载/裁剪 PIL 图，不直接创建 Tk 图片")
async_src = slice_method(gui, "def _load_avatar_async")
check("ImageTk.PhotoImage" in async_src, "PhotoImage 在主线程 done 回调中创建（Tk 线程安全）")
check("_draw_avatar_photo" in async_src and "_draw_avatar_placeholder" in async_src,
      "皮肤加载完成只更新头像控件")
check("_refresh_home_page" not in async_src and "self._update_home_accounts(" not in async_src,
      "皮肤异步加载完成不触发整页/账户整轮刷新")
check("_avatar_loading_url" in async_src, "同一 URL 加载中去重，避免重复网络请求")
hero_name_src = slice_method(gui, "def _update_home_accounts")
check("home_hero_name_var" in hero_name_src, "账户卡头部大标题绑定角色名变量")

# ---------- 5. 刷新去重：同一事件不重复调用 _update_home_accounts ----------
refresh_home_src = slice_method(gui, "def _refresh_home_page")
check("self._update_home_accounts(" not in refresh_home_src,
      "_refresh_home_page 不再直接重复调用 _update_home_accounts（由 _update_top_status 统一刷新）")
check("self._update_top_status()" in refresh_home_src, "_refresh_home_page 经 _update_top_status 刷新账户/头像")
save_offline_src = slice_method(gui, "def _home_save_offline")
check("self._update_home_accounts(" not in save_offline_src, "保存离线账户后不重复刷新账户")
logout_src = slice_method(gui, "def _logout_auth_mode")
check("self._update_home_accounts(" not in logout_src, "退出登录后不重复刷新账户（由 top_status/面板同步）")

# ---------- 6. 打包入包：新图标随 assets 整树入包 ----------
import tools.build_zip as build_zip  # noqa: E402

arcnames = [arc for _abs, arc in build_zip.collect(ROOT)]
expected_assets = list(BLOCKS.values()) + ["face_placeholder.png", "pickaxe.png"]
for filename in list(BLOCKS.values()):
    stem = filename[:-4]
    expected_assets += [f"{stem}_34.png", f"{stem}_58.png"]
for filename in expected_assets:
    check(any(arc.endswith(os.path.join("assets", "logo", filename)) for arc in arcnames),
          f"build_zip.collect 包含 assets/logo/{filename}")

# 下载中心仍为镐子（不被方块图标替换）
entry_src = slice_method(gui, "def _update_download_entry")
check("_pickaxe_photo(22)" in entry_src, "下载中心入口仍使用镐子图标")

print(f"\n==== UI19.15 方块图标/资源rail/皮肤头像/刷新去重：PASS={PASS} FAIL={FAIL} ====")
sys.exit(1 if FAIL else 0)
