# -*- coding: utf-8 -*-
"""UI19.14：首页按图1重排 + 品牌 3D 头像 + 下载中心镐子图标 + 外观四方案守护测试。

云主机无显示器，真实 Tk 窗口会 xcb abort（环境问题），因此本文件以
源码切片静态断言 + 纯逻辑/资源检查为主，不创建 Tk 根窗口、不伪造截图。

跑法：``QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_14_home_layout_brand_pickaxe.py``
"""
from __future__ import annotations

import importlib.util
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


def slice_between(src: str, start: str, end: str) -> str:
    i = src.index(start)
    j = src.index(end, i)
    return src[i:j]


def slice_method(src: str, start: str) -> str:
    i = src.index(start)
    nxt = src.find("\n    def ", i + len(start))
    return src[i:nxt if nxt != -1 else len(src)]


gui = read("launcher/gui.py")
home_src = slice_between(gui, "def _build_home_page", "def _draw_grass_icon")
acct_src = slice_method(gui, "def _build_home_account_panels")
nav_src = slice_between(gui, "def _build_navbar", "def _build_body")
entry_src = slice_method(gui, "def _update_download_entry")
icon_helper_src = slice_between(gui, "def _apply_window_icon", "def run_gui")
run_src = gui[gui.index("def run_gui"):]

# ---------- 1. 首页账户卡：图1顺序与文案（r5：头部去实例名、去品牌名兜底） ----------
for token in ("ui_text.MODE_OFFLINE", "ui_text.MODE_MICROSOFT", "ui_text.MODE_EXTERNAL",
              "ui_text.ACCT_EMPTY_OFFLINE", "home_hero_sub_var", "home_hero_meta_var"):
    check(token in home_src, f"账户卡头部/登录按钮使用 r5 文案/变量：{token}")
# r5：Tk 账户卡头部不再使用旧“实例 默认实例（default）”副行、“青瑶”品牌副标，也不用 BRAND 兜底
check("ui_text.hero_sub" not in home_src and "ui_text.CN_SIGN" not in home_src,
      "Tk 账户卡头部移除旧 hero_sub/CN_SIGN（实例名与品牌副标）")
check("默认实例" not in home_src, "首页构建源码不出现账户卡实例文案“默认实例”（状态卡实例走独立变量）")
for token in ("ui_text.LABEL_USERNAME", "ui_text.BTN_SAVE_OFFLINE"):
    check(token in acct_src, f"离线账户面板使用图1文案/常量：{token}")
check("ui_text.UUID_EMPTY" in gui, "UUID 空态使用锁定常量 UUID_EMPTY")
check("self._build_home_account_panels(self.home_account_detail)" in home_src,
      "首页账户卡挂载内联账户面板（离线/正版/外置功能保留）")
check(home_src.index("home_avatar_canvas") < home_src.index("MODE_OFFLINE"),
      "账户卡头部顺序：头像在登录按钮之前")
check(acct_src.index("LABEL_USERNAME") < acct_src.index("BTN_SAVE_OFFLINE"),
      "离线面板顺序：用户名输入在保存按钮之前")
check("home_hero_name_var" in home_src, "账户卡头部大标题绑定角色名变量（r5：无账户用模式占位，不回退 Qingyao）")
check("self._draw_home_avatar()" in home_src, "账户卡头像按当前账户皮肤/中性占位绘制")
check("official_skins.pick_default_skin" in gui and "official_skins.texture_path" in gui,
      "无皮肤头像按稳定哈希从官方 9 角色分配（official_skins，r7.8 起不再按名字判性别）")

# ---------- 2. 首页状态卡：单列五行，独立日志卡 ----------
check("ui_text.CARD_STATUS" in home_src and "ui_text.STATUS_ROWS" in home_src,
      "状态卡标题与五行键值来自锁定文案")
check("divmod(" not in home_src, "状态卡不再使用两列网格（单列五行）")
check("ui_text.CARD_LOG" in home_src and "self.log_text" in home_src,
      "最近日志为独立卡片且文本区存在")
check("home_diag_var" in home_src, "调试性状态行（首页就绪/控件数）移到日志卡，不占状态卡")

# ---------- 3. 启动卡：主/次按钮 + 单行脚注；版本按钮保留但低调 ----------
for token in ("ui_text.CARD_LAUNCH", "ui_text.BTN_LAUNCH", "ui_text.BTN_STOP",
              "Launch.TButton", "Stop.TButton", "home_foot_var"):
    check(token in home_src, f"启动卡包含：{token}")
check(home_src.index("self.launch_btn") < home_src.index("self.stop_btn")
      < home_src.index("home_foot_var") < home_src.index("home_version_btn"),
      "启动卡顺序：启动游戏 → 停止 → 脚注 → 版本小按钮")
check("版本选择（已下载）" in home_src and "版本设置" in home_src,
      "版本选择/版本设置按钮文案与“已下载”状态保留")
check('_show_page("instances")' in home_src and "self._open_home_version_settings" in home_src,
      "首页版本选择仍打开版本页；首页版本设置复用当前版本详情处理")
check("FootSmall.TButton" in home_src and "Tile.TButton" not in home_src,
      "版本按钮改为脚注区 FootSmall 低调小按钮，不再是图2的 Tile 大按钮")

# ---------- 4. 导航选中态：白底黑字细边框，不是蓝绿实心块 ----------
check('"TopNavActive.TButton", background=p["card"]' in gui,
      "导航选中态背景为卡片白（图1白底黑字）")
check('bordercolor="#C9CDD1"' in gui, "导航选中态带细边框")
check('"Stop.TButton", background=p["card"]' in gui, "停止按钮为白底灰边描边样式")

# ---------- 5. 品牌图标：窗口标题栏 + 导航左侧 ----------
check("root.iconbitmap" in icon_helper_src and "logo_ico_path" in icon_helper_src,
      "窗口标题栏/任务栏设置 logo_head3d.ico")
check("_apply_window_icon(root)" in run_src, "run_gui 启动时应用窗口图标")
check("_load_brand_logo_photo" not in nav_src and "_brand_logo_photo" not in nav_src,
      "导航栏内不再重复显示模糊品牌小图标（仅保留 Qingyao 文字，标题栏用 ico）")
check("LAUNCHER_NAME" not in nav_src, "导航栏不再重复渲染 Qingyao 品牌文字（原生窗口标题栏 root.title 保留）")
check("logo_head_path" in gui, "品牌头像资源路径 logo_head_path 仍用于窗口标题栏图标")

# ---------- 6. 下载中心草方块 → 镐子 ----------
from launcher import branding  # noqa: E402

check(os.path.isfile(branding.pickaxe_path()), "镐子资源文件存在：assets/logo/pickaxe.png")
check(branding.pickaxe_path().endswith(os.path.join("assets", "logo", "pickaxe.png")),
      "镐子位于 assets/logo/pickaxe.png")
check("pickaxe_path" in gui and "_pickaxe_photo" in gui and "_draw_pickaxe_photo" in gui,
      "gui.py 有镐子加载与纯 Tk 兜底绘制")
check("_pickaxe_photo(22)" in entry_src, "下载中心入口按钮使用镐子图标")
check("mc_icons.icon_photo" not in entry_src, "下载中心入口不再取草方块图标")

# 打包脚本会把 assets 整树入包（含新镐子）；以包方式导入以解析其相对导入
import tools.build_zip as build_zip  # noqa: E402

arcnames = [arc for _abs, arc in build_zip.collect(ROOT)]
check(any(arc.endswith(os.path.join("assets", "logo", "pickaxe.png")) for arc in arcnames),
      "build_zip.collect 包含 pickaxe.png（打包入包）")

# ---------- 7. 外观四方案：1 黑白 + 3 彩色，旧 key 迁移 ----------
from launcher import tk_theme  # noqa: E402

check(len(tk_theme.THEME_ORDER) == 4, "外观页仍为 4 套方案")
check(tk_theme.THEME_ORDER == ("bright", "blue", "green", "violet"),
      "四方案顺序 bright/blue/green/violet")


def rgb(hex_text: str) -> tuple[int, int, int]:
    h = hex_text.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def chroma(hex_text: str) -> int:
    r, g, b = rgb(hex_text)
    return max(r, g, b) - min(r, g, b)


check(chroma(tk_theme.THEMES["bright"]["bamboo"]) <= 26, "bright 强调色为中性近黑（唯一黑白）")
for key in ("blue", "green", "violet"):
    check(chroma(tk_theme.THEMES[key]["bamboo"]) >= 40, f"{key} 强调色为明确彩色（非灰黑）")
    for required in ("rice", "card", "pale", "line", "text", "muted", "bamboo", "bamboo_d", "bamboo_l"):
        check(required in tk_theme.THEMES[key], f"{key} 色板含 {required} 键")
check(tk_theme.normalize("mist") == "bright" and tk_theme.normalize("dark") == "bright",
      "旧 mist/dark 灰底方案归位唯一黑白 bright")
check(tk_theme.normalize("blue") == "blue", "旧 blue 灰蓝升级为新晴空蓝")

from launcher import config as cfg_mod  # noqa: E402

cfg = {"appearance": {"theme": "green", cfg_mod.APPEARANCE_SCHEMA_KEY: cfg_mod.APPEARANCE_SCHEMA}}
cfg_mod.migrate_appearance(cfg, cfg)
check(cfg["appearance"]["theme"] == "green", "schema=2 新彩色方案持久化不被重置")
cfg_bad = {"appearance": {"theme": "nope", cfg_mod.APPEARANCE_SCHEMA_KEY: cfg_mod.APPEARANCE_SCHEMA}}
cfg_mod.migrate_appearance(cfg_bad, cfg_bad)
check(cfg_bad["appearance"]["theme"] == "bright", "未知主题回退 bright 不崩溃")

# ---------- 8. 模块可导入（无显示环境下不创建窗口） ----------
import launcher.gui as gui_mod  # noqa: E402

check(hasattr(gui_mod, "LauncherApp") and hasattr(gui_mod, "run_gui"), "launcher.gui 可导入且入口存在")

print(f"\n==== UI19.14 首页布局/品牌/镐子/主题守护：PASS={PASS} FAIL={FAIL} ====")
sys.exit(1 if FAIL else 0)
