# -*- coding: utf-8 -*-
"""UI19.17 r5 守护测试：账户卡去实例名/头像三态 + 官方钻石镐 + 启动卡脚注防裁切
+ 选中计数文案 + 背景图与卡片底色联动 + 背景回调 NameError 修复。

云主机无显示器，真实 Tk 窗口会 xcb abort（环境问题），因此本文件以：
1) 纯逻辑/资源检查（ui_text、default_skin、branding、PIL、build_zip）；
2) 源码切片 / AST 静态断言（账户卡头部、头像、脚注、底栏、背景链路、P0 残留）；
3) 不创建 Tk 根窗口的未绑定方法 / 假 self 回调演练（验证背景清除回调不抛 NameError）；
为主，不伪造 Windows 截图。

跑法：``QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_17_r5_account_pickaxe_bg_layout.py``
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import sys
import tempfile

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
from launcher import branding, ui_text  # noqa: E402
import launcher.gui as gui_mod  # noqa: E402

# ============ 1. 账户卡信息行：账户类型 + UUID，绝不出现实例名/default ============
info = gui_mod.LauncherApp._home_account_info_line  # 未绑定方法；body 不依赖 self

check(info(None, "offline", False, "", "") == "尚未创建账户",
      "离线无账户：信息行显示“尚未创建账户”")
check(info(None, "external", False, "", "") == "尚未登录外置账户",
      "外置无账户：信息行显示“尚未登录外置账户”")
check(info(None, "microsoft", False, "", "") == "尚未登录微软账户",
      "微软无账户：信息行显示“尚未登录微软账户”")

off_no_uuid = info(None, "offline", True, "修竹泽", "")
check(off_no_uuid == "离线账户 · UUID：未生成", f"离线已账户无 UUID 占位：{off_no_uuid}")
off_uuid = info(None, "offline", True, "修竹泽", "134e9fdf-9765-463f-9762-96ca9ed0716d")
check(off_uuid.startswith("离线账户 · UUID 134e9fdf"), f"离线信息行含 UUID 短码：{off_uuid}")
check("实例" not in off_uuid and "default" not in off_uuid.lower(),
      "离线信息行不含“实例/default”")
ext_uuid = info(None, "external", True, "GroveBamboo", "134e9fdf-9765-463f-9762-96ca9ed0716d")
check(ext_uuid == "外置登录 · LittleSkin · UUID 134e9fdf", f"外置信息行：{ext_uuid}")
ms_uuid = info(None, "microsoft", True, "MSUser", "134e9fdf-9765-463f-9762-96ca9ed0716d")
check(ms_uuid == "微软正版账户 · UUID 134e9fdf", f"微软信息行：{ms_uuid}")

# 身份判定：删除离线账户后残留 auth.offline_username 不得被当作已登录身份
identity = gui_mod.LauncherApp._home_identity
check(identity(None, {"mode": "offline", "name": "修竹泽", "uuid": "u"}, "offline", {})[0] is True,
      "离线 accounts 中存在 mode=offline+name 即身份成立")
check(identity(None, {}, "offline", {"offline_username": "残留", "offline_uuid": "z"}) == (False, "", ""),
      "删除账户后仅 auth.offline_username 残留不构成身份（首页回到空白态）")
check(identity(None, {}, "external", {"external": {"username": "x"}})[0] is False,
      "外置无 access_token 不算已登录")
check(identity(None, {"uuid": "u"}, "microsoft",
               {"microsoft": {"access_token": "t", "username": "ms"}})[0] is True,
      "微软有 token+用户名即身份成立")

# UUID 短码 / 统一选择计数纯函数
check(ui_text.short_uuid("134e9fdf-9765-463f-9762-96ca9ed0716d") == "134e9fdf", "short_uuid 去连字符取前 8 位")
check(ui_text.short_uuid("") == "", "short_uuid 空值返回空串")
check(ui_text.selection_count_text(1) == "已选 1 项", "选择计数文案 1 项")
check(ui_text.selection_count_text(3) == "已选 3 项", "选择计数文案 3 项")
check(ui_text.selection_count_text(None) == "已选 0 项", "选择计数容错 None -> 0")
check(ui_text.selection_count_text("2") == "已选 2 项", "选择计数容错字符串数字")

# ============ 2. 账户卡头部源码：去实例名/品牌兜底，保留角色名变量与原字号 ============
home_src = slice_method(gui, "def _build_home_page")
head_start = home_src.index("# ---- 账户卡 ----")
head_end = home_src.index("# 三种登录方式按钮")
head_src = home_src[head_start:head_end]
check("ui_text.hero_sub" not in head_src and "ui_text.CN_SIGN" not in head_src,
      "账户卡头部不再调用旧 hero_sub/CN_SIGN（实例副行与“青瑶”副标）")
# 只检查代码字符串字面量；说明性注释里出现“实例名/默认实例”字样不算违规
bad_inst_literals = re.findall(r'["\'][^"\'\n]*实例[^"\'\n]*["\']', head_src)
check(not bad_inst_literals, f"账户卡头部代码字符串不含实例文案（实际：{bad_inst_literals}）")
check("home_hero_name_var" in head_src and 'style="HomeBrand.TLabel"' in head_src,
      "账户卡主标题仍绑定 home_hero_name_var 且沿用 HomeBrand.TLabel（字号不放大）")
hero_label_line = [ln for ln in head_src.splitlines() if "home_hero_name_var" in ln and "Label" in ln]
check(bool(hero_label_line) and "font=" not in hero_label_line[0],
      "账户卡角色名标签未内联放大字号")
check("home_hero_sub_var" in head_src and "home_hero_meta_var" in head_src,
      "角色名下方两行分别为账户信息行与皮肤状态行")

upd_src = slice_method(gui, "def _update_home_accounts")
check("self._home_identity(acc, mode, auth)" in upd_src, "账户刷新以 _home_identity 判定真实身份")
check("home_hero_name_var.set(card_name)" in upd_src and "ACCT_EMPTY_OFFLINE" in upd_src,
      "有角色名显示角色名，无账户显示模式占位（不回退 Qingyao）")
check("or ui_text.BRAND" not in upd_src, "账户标题不再用品牌名 Qingyao 兜底")
check("hero_inst_var" not in upd_src and "status_instance" not in upd_src,
      "账户卡刷新不触碰启动状态卡的“当前实例”变量（实例展示仅保留在状态卡）")

# 启动状态卡仍保留实例信息（用户只要求账户卡去实例名，不删启动逻辑）
top_src = slice_method(gui, "def _update_top_status")
check("get_active_instance" in top_src and "hero_inst_var.set" in top_src,
      "启动状态卡“当前实例”仍由 get_active_instance 填充（保留启动实例展示与配置）")

# ============ 3. 头像三态：无账户空白 / 已账户无皮肤 Steve-Alex / 有皮肤 / 失败回退 ============
avatar_src = slice_method(gui, "def _refresh_home_avatar")
check("if not identity:" in avatar_src and "self._draw_avatar_empty()" in avatar_src,
      "无身份（未注册/未登录）走固定空白头像，不加载 Steve/Alex")
check("skin_url" in avatar_src and
      ("official_skins.pick_default_skin" in avatar_src or
       "avatar_policy.decide" in avatar_src),
      "有 skin_url 走皮肤；无皮肤按名字稳定分配 Steve/Alex")
empty_src = slice_method(gui, "def _draw_avatar_empty")
check("pick_default_skin" not in empty_src and "official_skins" not in empty_src
      and "steve_head" not in empty_src,
      "空白占位不引用 Steve/Alex/品牌脸资源")
ph_src = slice_method(gui, "def _draw_avatar_placeholder")
check("if not str(name or \"\").strip():" in ph_src and "self._draw_avatar_empty()" in ph_src,
      "占位绘制遇空名直接转空白，不分配 Steve/Alex")
async_src = slice_method(gui, "def _load_avatar_async")
check("_avatar_current_identity" in async_src and "_draw_avatar_empty" in async_src,
      "皮肤加载失败时：已账户回退 Steve/Alex，无账户仍空白")
check("_draw_avatar_photo" in async_src and "_set_home_hero_meta_skin_loaded" in async_src,
      "皮肤加载成功绘制皮肤并标记“皮肤已加载”")

# ============ 4. 下载中心官方钻石镐：资源存在/可打开/来源留痕/多尺寸/加载优先级 ============
pick = branding.pickaxe_path()
check(os.path.isfile(pick) and os.path.getsize(pick) > 0, "活动镐子 pickaxe.png 存在且非空")
from PIL import Image  # noqa: E402

with Image.open(pick) as im:
    check(im.size == (64, 64) and im.mode == "RGBA" and im.getbbox() is not None,
          "pickaxe.png 为 64x64 RGBA 且有非透明像素")
for sz in (16, 20, 22, 24, 32, 48, 64):
    sp = branding.pickaxe_size_path(sz)
    check(bool(sp) and os.path.isfile(sp), f"官方镐子 {sz}px 尺寸变体存在")
    if sp:
        with Image.open(sp) as im:
            check(im.size == (sz, sz) and im.mode == "RGBA" and im.getbbox() is not None,
                  f"pickaxe_{sz}.png 为 {sz}x{sz} RGBA 且有内容")

official = os.path.join(branding.logo_dir(), "official", "diamond_pickaxe_16.png")
check(os.path.isfile(official), "官方源图 assets/logo/official/diamond_pickaxe_16.png 已内置")
if os.path.isfile(official):
    with Image.open(official) as im:
        check(im.size == (16, 16) and im.mode in ("RGBA", "P"),
              f"官方源图为原始 16x16（jar 原生模式 {im.mode}，未改尺寸/未重绘）")
    sha = hashlib.sha256(open(official, "rb").read()).hexdigest()
    check(sha == "dfec8e1467b335133521a42c8fde0f124ba7b5c45c0a84fba789736df4f92325",
          "官方源图 SHA-256 与来源记录一致")

src_json = os.path.join(branding.logo_dir(), "official", "sources.json")
src_md = os.path.join(branding.logo_dir(), "official", "PICKAXE_SOURCE.md")
check(os.path.isfile(src_json) and os.path.isfile(src_md), "官方素材来源记录 sources.json / PICKAXE_SOURCE.md 存在")
if os.path.isfile(src_json):
    meta = json.loads(open(src_json, encoding="utf-8").read())
    check(meta.get("source_kind") == "mojang_official_client_jar", "来源类型标注为 Mojang 官方客户端 jar")
    check("Mojang" in str(meta.get("license_owner", "")) and "Microsoft" in str(meta.get("license_owner", "")),
          "许可归属标注 Mojang Studios / Microsoft")
    check(str(meta.get("client_jar_url", "")).startswith("https://piston-data.mojang.com/"),
          "client.jar 来源 URL 为 Mojang 官方域名")
    check(meta.get("jar_entry_path", "").endswith("textures/item/diamond_pickaxe.png"),
          "jar 内条目路径为 diamond_pickaxe.png")
    check(meta.get("extracted_source_sha256") == hashlib.sha256(open(official, "rb").read()).hexdigest()
          if os.path.isfile(official) else False, "sources.json 记录的源图 SHA-256 与文件一致")
    for arc in meta.get("activity_files", []):
        check(os.path.isfile(os.path.join(ROOT, arc)), f"来源清单活动文件存在：{arc}")
if os.path.isfile(src_md):
    md = open(src_md, encoding="utf-8").read()
    check("diamond_pickaxe.png" in md and "Mojang" in md and "Microsoft" in md,
          "来源说明含素材名、Mojang/Microsoft 版权与获取方式")

pick_src = slice_method(gui, "def _pickaxe_photo")
check("pickaxe_size_path" in pick_src and "pickaxe_path()" in pick_src,
      "_pickaxe_photo 优先按尺寸取官方多尺寸 PNG，再回退 pickaxe.png")
check("_draw_pickaxe_photo" in pick_src, "资源缺失时保留程序化兜底（非官方，仅降级）")
entry_src = slice_method(gui, "def _update_download_entry")
check("_pickaxe_photo(22)" in entry_src and 'compound="left"' in entry_src,
      "下载中心入口仍使用镐子图标且左图右文垂直排列")

import tools.build_zip as build_zip  # noqa: E402

arcnames = [arc for _abs, arc in build_zip.collect(ROOT)]
for arc in ("assets/logo/pickaxe.png", "assets/logo/pickaxe_22.png",
            "assets/logo/official/diamond_pickaxe_16.png", "assets/logo/official/sources.json",
            "assets/logo/official/PICKAXE_SOURCE.md"):
    check(any(a.endswith(arc) for a in arcnames), f"build_zip.collect 包含 {arc}")

# ============ 5. 启动卡脚注：换行/tooltip/明确占位，不硬裁切 ============
check("wraplength" in home_src and "_fit_foot_wrap" in home_src,
      "启动卡脚注支持 wraplength 自适应换行（长加载器名不硬裁切）")
check("_attach_tooltip(self.home_foot_label" in home_src, "脚注挂完整值 tooltip")
check("home_foot_label" in home_src and "justify=\"left\"" in home_src, "脚注左对齐且绑定完整文本变量")
loader_label = gui_mod.LauncherApp._loader_foot_label
check(loader_label(None, "") == ui_text.FOOT_LOADER_EMPTY, "未选择加载器显示明确占位“加载器：未选择”")
check("原版" in loader_label(None, "vanilla"), "vanilla 加载器显示原版")
check("Fabric" in loader_label(None, "fabric"), "fabric 加载器显示 Fabric 标签")
foot_src = slice_method(gui, "def _home_foot_text")
check("_loader_foot_label" in foot_src and "FOOT_VERSION_EMPTY" in foot_src,
      "脚注组装复用加载器占位与版本空态，异常回退不留下半截“加载器”")

# ============ 6. 底栏选择计数/状态条：padding/锚定/tooltip，避免只剩数字 ============
bar_src = slice_method(gui, "def _build_bottombar")
check("self.status_label = ttk.Label" in bar_src and "padx=(10, 8)" in bar_src,
      "全局状态 Label 有左右 padding 与展开锚定，不贴边被裁切")
check("_attach_tooltip(self.status_label" in bar_src, "状态文本挂 tooltip 可看完整内容")
check(hasattr(ui_text, "selection_count_text"), "统一选择计数纯函数 selection_count_text 已提供（供列表/状态栏复用）")

# ============ 7. 背景联动：卡片 tint 挂载 + 颜色计算 + 清除回调无 NameError ============
bg_all_src = slice_method(gui, "def _apply_background_all")
check("self._apply_card_tint()" in bg_all_src, "应用背景后联动刷新卡片底色")
theme_src = slice_method(gui, "def _apply_theme")
check("self._apply_card_tint()" in theme_src, "切换主题后也刷新卡片 tint，避免底色不一致")
check("CardBox.TFrame" in gui_mod.LauncherApp.CARD_TINT_STYLES
      and "CardMuted.TLabel" in gui_mod.LauncherApp.CARD_TINT_STYLES,
      "tint 覆盖卡片容器与卡片文字样式")

tint_color = gui_mod.LauncherApp._bg_card_tint_color
with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
    tmp_path = tmp.name
try:
    Image.new("RGB", (4, 4), (200, 30, 30)).save(tmp_path)
    hex_color = tint_color(None, tmp_path)
    check(isinstance(hex_color, str) and hex_color.startswith("#") and len(hex_color) == 7
          and hex_color.upper() != "#FFFFFF", f"背景平均色混合出浅色 tint：{hex_color}")
    check(tint_color(None, os.path.join(ROOT, "__not_exist_bg__.png")) == "#EEF2F6",
          "背景图不可读时回退固定浅灰蓝，不抛异常")
finally:
    try:
        os.remove(tmp_path)
    except OSError:
        pass


class _DummyVar:
    def __init__(self) -> None:
        self.v = ""

    def set(self, x) -> None:
        self.v = str(x)

    def get(self) -> str:
        return self.v


class _DummyBgApp:
    def __init__(self) -> None:
        self.cfg = {"ui": {"background_image": "C:/tmp/x.png", "background_preset": "custom"}}
        self.bg_path_var = _DummyVar()
        self.bg_preset_var = _DummyVar()
        self.bg_status_var = _DummyVar()
        self.applied = 0
        self.logs = []
        # 复用真实静态方法（仅做 key→label 映射，不依赖 self 状态）
        self._bg_preset_label = gui_mod.LauncherApp._bg_preset_label

    def _apply_background_all(self) -> None:
        self.applied += 1

    def _log(self, msg: str) -> None:
        self.logs.append(str(msg))


dummy = _DummyBgApp()
orig_save = gui_mod.cfg_mod.save_config
gui_mod.cfg_mod.save_config = lambda *_a, **_k: None
try:
    # 演练“清除背景”回调：旧实现若引用未定义 work 会在此抛 NameError
    gui_mod.LauncherApp.on_clear_background(dummy)
    check(dummy.cfg["ui"]["background_image"] == "" and dummy.cfg["ui"]["background_preset"] == "none",
          "清除背景回调把配置置空并写回 none")
    check(dummy.applied == 1 and dummy.bg_status_var.get().startswith("已清除自定义图片"),
          "清除背景后调用背景/卡片刷新并更新状态文案（无 NameError）")
finally:
    gui_mod.cfg_mod.save_config = orig_save

# P0：_prefetch_download_entry_icon 内不得再出现未定义的 work/done 名字（AST 忽略注释）
tree = ast.parse(gui)
p0_ok = False
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_prefetch_download_entry_icon":
        names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        p0_ok = "work" not in names and "done" not in names
check(p0_ok, "下载图标预取方法 AST 中无未定义 work/done（P0 NameError 已移除）")

# ============ 8. r4 关键回归不回退（轻量静态） ============
check("def _goto_online_page" in gui and "prev_btn" in home_src or "prev_btn" in gui,
      "r4 在线分页框架仍在")
check("def _on_mousewheel" in gui and "return \"break\"" in gui, "r4 滚轮防重复刷新/冒泡隔离仍在")
check("logo_head3d.ico" in gui or "logo_ico_path" in gui, "r4 标题栏 Logo 仍在")
check("def _build_bottombar" in gui and "DOCK_BUTTON" in ui_text.__dict__, "r4 下载中心导航入口与文案仍在")

print(f"\n==== UI19.17 r5 账户卡/官方镐子/脚注/计数/背景联动守护：PASS={PASS} FAIL={FAIL} ====")
sys.exit(1 if FAIL else 0)
