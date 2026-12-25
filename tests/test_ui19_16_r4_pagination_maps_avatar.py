# -*- coding: utf-8 -*-
"""UI19.16 r4 守护测试：资源区七类分页 + 地图同构列表 + 默认 Steve/Alex 头像
+ 滚轮/按键重复刷新修复 + 导航去重/窗口图标 + 本轮不做地图上传/导入/云端。

云主机无显示器，真实 Tk 窗口会 xcb abort（环境问题），因此本文件以：
1) 纯逻辑/资源检查（default_skin、world_sources、resource_browser 路由）；
2) 源码切片静态断言（GUI 分页条、代次、滚轮隔离、无上传入口）；
为主，不创建 Tk 根窗口、不伪造截图。

跑法：``python3 tests/test_ui19_16_r4_pagination_maps_avatar.py``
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
from launcher import branding, default_skin, resource_browser, world_sources  # noqa: E402

# ============ 1. 无皮肤默认头像：按名字稳定选择 Steve/Alex（纯函数、离线） ============
# r7.8：默认头像改为「稳定哈希 + 官方 9 角色」，不再按名字判性别
from launcher import official_skins  # noqa: E402
check(official_skins.pick_default_skin("")["character"] in official_skins.CHARACTERS,
      "空 seed 也能落到官方 9 角色之一（不崩）")
check(official_skins.pick_default_skin("Steve_xx") == official_skins.pick_default_skin("steve_xx"),
      "seed 大小写归一化（同一账户恒定）")
check(len({official_skins.pick_default_skin(f"s{i}")["character"]
           for i in range(120)}) == 9,
      "不同 seed 覆盖全部 9 个官方角色")
check(official_skins.pick_default_skin("x", "slim")["body"] == "slim" and
      official_skins.pick_default_skin("x", "classic")["body"] == "wide",
      "model 决定体型（slim/wide）")
for kind in ("steve", "alex"):
    p = branding.default_head_path(kind)
    check(p.endswith(os.path.join("assets", "logo", f"{kind}_head.png")),
          f"default_head_path({kind}) -> {kind}_head.png")
    check(os.path.isfile(official_skins.texture_path(kind)),
          f"官方贴图 assets/skins/official/{kind}_wide.png 存在")
placeholder_src = slice_method(gui, "def _draw_avatar_placeholder")
check("official_skins.pick_default_skin" in placeholder_src and
      "_default_head_photo" in placeholder_src,
      "无皮肤/加载失败按稳定哈希从官方 9 角色取头像（不再手绘近似脸）")

# ============ 3. 在线浏览器统一分页框架（模组/整合包/数据包/资源包/光影包/地图共用） ============
browser_src = slice_method(gui, "def _build_online_resource_browser")
for token in ("prev_btn", "next_btn", "page_label", "count_label", "_goto_online_page"):
    check(token in browser_src, f"在线浏览器含统一分页控件/方法：{token}")
for token in ("def _set_online_pager_busy", "def _update_online_pager", "def _goto_online_page"):
    check(token in gui, f"在线分页辅助方法已定义：{token}")
check('text="« 上一页"' in browser_src and 'text="下一页 »"' in browser_src,
      "分页条文案为上一页/下一页（与模组页统一）")
check('state="disabled"' in browser_src, "初始/末页禁用下一页（按钮状态由 _update_online_pager 控制）")

load_src = slice_method(gui, "def _load_online_resources")
check("state.get(\"loading\")" in load_src and "return" in load_src,
      "在线请求加载中防重入：重复搜索/翻页/点击直接忽略")
check("state[\"gen\"]" in load_src and "gen = state[\"gen\"]" in load_src,
      "每次请求递增 generation token")
loaded_src = slice_method(gui, "def _on_online_resources_loaded")
check("gen != int(state.get(\"gen\") or 0)" in loaded_src,
      "旧请求返回时若代次已变化则丢弃，避免旧数据覆盖新列表")
check("total_pages" in loaded_src and "_update_online_pager(key)" in loaded_src,
      "加载完成计算总页数并刷新分页条")
goto_src = slice_method(gui, "def _goto_online_page")
check("target < 1 or target > total_pages" in goto_src, "翻页越界（首/末页）被拦截")

# 筛选变化回到第 1 页：搜索按钮 reset=True；下拉同步也 reset=True
check("_load_online_resources(key, reset=True)" in browser_src, "搜索按钮触发 reset 回第 1 页")
sync_loader_src = slice_method(gui, "def _sync_online_loader_value")
sync_type_src = slice_method(gui, "def _sync_online_type_value")
check("reset=True" in sync_loader_src and "reset=True" in sync_type_src,
      "加载器/类型下拉变化回到第 1 页且只发一次请求（不与按钮 command 叠加）")

# 移除竞争的“加载更多”模型，统一为分页；不允许 append 累加导致跳页
check("more_btn" not in gui, "已移除“加载更多”按钮，统一使用分页条（避免两套翻页模型）")
check("append=True" not in gui, "在线加载不再使用 append 累加模式（页码 offset 由分页计算）")

# ============ 4. 滚轮只滚动、不触发搜索/翻页/重载（模组页 + 地图页） ============
wheel_src = slice_method(gui, "def _on_mousewheel")
for banned in ("_load_online_resources", "search_resources", "_goto_online_page",
               "_render_online_resource_cards", "_ensure_online_resource_browser"):
    check(banned not in wheel_src, f"全局滚轮处理不调用 {banned}（只滚动/合并重绘）")
inner_wheel_ok = "_on_inner_wheel" in browser_src and "return \"break\"" in browser_src
check(inner_wheel_ok, "在线卡片画布自身消费滚轮并 return break，阻止冒泡到外层页面画布")
scroll_hook_src = slice_method(gui, "def _on_page_scrolled")
check("resources" not in scroll_hook_src or "versions" in scroll_hook_src,
      "资源页滚动钩子不触发增量加载（仅版本页近底部加载保留）")

# ============ 5. 七类分类齐全；地图在线化且与模组同构；皮肤走本地分页 ============
check(resource_browser.CATEGORY_ORDER == (
    "mods", "modpacks", "datapacks", "resourcepacks", "shaderpacks", "saves", "skins"),
    "资源区七类顺序固定：模组/整合包/数据包/资源包/光影包/地图/皮肤")
labels = resource_browser.CATEGORY_LABELS
check([labels[k] for k in resource_browser.CATEGORY_ORDER] ==
      ["模组", "整合包", "数据包", "资源包", "光影包", "地图", "皮肤"], "七类中文标签正确")

saves_meta = resource_browser.category_meta("saves")
check(saves_meta.get("online") is True and saves_meta.get("source") == "worlds",
      "地图分类已接入在线浏览器框架（source=worlds）")
check(saves_meta.get("install_kind") == "link" and saves_meta.get("type_label"),
      "地图卡片为链接型（打开详情/来源）并带地图类型下拉标签")
skins_meta = resource_browser.category_meta("skins")
check(skins_meta.get("online") is False, "皮肤暂为本地列表（客户端分页），不伪造在线源")

# 地图类型下拉：生存/解谜/冒险/恐怖/跑酷等
genre_values = [v for _k, v in resource_browser.type_options("saves")]
for label in ("全部类型", "生存", "解谜", "冒险", "恐怖", "跑酷"):
    check(label in genre_values, f"地图类型下拉含：{label}")

# 地图搜索路由到 world_sources（内置精选离线可查，不发起网络请求、不抛错）
hits, total = resource_browser.search_resources("saves", query="", limit=12, offset=0)
check(isinstance(hits, list) and total == len(world_sources.CURATED_WORLDS) and total > 0,
      f"地图搜索路由到内置精选索引，空关键词返回全部 {len(world_sources.CURATED_WORLDS)} 条且不抛错")
check(all(str(h.get("url") or h.get("source_url") or "").startswith("http") for h in hits),
      "精选地图规范化结果均带 http 来源链接")
try:
    resource_browser.search_resources("skins", query="", limit=12, offset=0)
    check(False, "皮肤未接入在线源时应抛出 ValueError（由 GUI 走本地列表）")
except ValueError:
    check(True, "皮肤在线搜索按预期抛出 ValueError（本地分页兜底）")

# 地图精选索引：分页 / 筛选 / 去重 / 字段对齐（用合成数据 monkeypatch，测完还原）
original_curated = list(world_sources.CURATED_WORLDS)
try:
    world_sources.CURATED_WORLDS = [
        {"id": "w1", "title": "测试生存地图", "author": "A", "description": "d1",
         "mc_version": "1.20.1", "genre": "survival", "source": "测试源",
         "source_url": "https://example.com/w1", "url": "https://example.com/w1", "tags": ["生存"]},
        {"id": "w2", "title": "测试恐怖地图", "author": "B", "description": "d2",
         "mc_version": "1.20.2", "genre": "horror", "source": "测试源",
         "source_url": "https://example.com/w2", "url": "https://example.com/w2"},
        {"id": "w3", "title": "测试生存地图二", "author": "C", "description": "d3",
         "mc_version": "1.20.1", "genre": "survival", "source": "测试源",
         "source_url": "https://example.com/w3", "url": "https://example.com/w3"},
        {"id": "w1dup", "title": "重复条目", "author": "A", "genre": "survival",
         "source": "测试源", "source_url": "https://example.com/w1", "url": "https://example.com/w1"},
    ]
    page1, tot1 = world_sources.search_worlds(limit=2, offset=0)
    check(tot1 == 3 and len(page1) == 2, "精选地图分页：limit=2 第 1 页返回 2 条、总数 3（按 url 去重）")
    page2, tot2 = world_sources.search_worlds(limit=2, offset=2)
    check(tot2 == 3 and len(page2) == 1 and page2[0]["title"] == "测试生存地图二",
          "精选地图分页：offset=2 第 2 页返回剩余 1 条")
    horror, htot = world_sources.search_worlds(genre="horror")
    check(htot == 1 and horror[0]["categories"][0] == "horror", "地图类型筛选（恐怖）只返回 1 条")
    ver, vtot = world_sources.search_worlds(game_version="1.20.1")
    check(vtot == 2, "地图 MC 版本筛选（1.20.1）返回 2 条")
    q, qtot = world_sources.search_worlds(query="恐怖")
    check(qtot == 1 and "恐怖" in q[0]["title"], "地图关键词搜索（恐怖）命中")
    norm = page1[0]
    for field in ("title", "author", "description", "url", "source_url", "install_kind", "tags"):
        check(field in norm, f"地图卡片规范化字段含 {field}")
    check(norm["install_kind"] == "link", "地图卡片 install_kind=link（打开来源，不自动安装）")
finally:
    world_sources.CURATED_WORLDS = original_curated

# 若调研已填入真实精选条目，逐条校验 URL/必填字段（空列表时仅提示跳过，不伪造）
if world_sources.CURATED_WORLDS:
    for item in world_sources.CURATED_WORLDS:
        url = str(item.get("url") or item.get("source_url") or "")
        check(url.startswith("http://") or url.startswith("https://"),
              f"精选地图 {item.get('title', '?')} 有可核验 http(s) 来源 URL")
        for field in ("title", "author", "source_url"):
            check(bool(str(item.get(field) or "")), f"精选地图 {item.get('title', '?')} 含 {field}")
else:
    print("INFO - CURATED_WORLDS 为空：动态/精选真实条目待联网调研填入，测试不伪造 URL")

# 地图卡片动作：打开详情/来源（浏览器），不自动下载
world_card_src = slice_method(gui, "def _render_online_resource_cards")
check('text="打开详情 / 来源"' in world_card_src, "地图卡片主按钮为“打开详情 / 来源”")
open_link_src = slice_method(gui, "def _open_world_link")
check("webbrowser.open(url)" in open_link_src, "地图详情通过 webbrowser.open 在浏览器打开")
check("download_url" in open_link_src or "url" in open_link_src, "打开链接优先取卡片 url/source_url")

# 分类切换：地图同时刷新本地列表并确保在线浏览器加载（各只刷一次）
show_src = slice_method(gui, "def _show_resource_category")
check("refresh_resource_category(key)" in show_src and "_ensure_online_resource_browser(key)" in show_src,
      "切到地图分类时刷新本地列表并加载在线浏览器（在线/本地各一次）")

# 本地列表客户端分页（地图/皮肤）
local_render_src = slice_method(gui, "def _render_resource_local_page")
check("_resource_page_size" in local_render_src and "total_pages" in local_render_src,
      "本地列表按页切片渲染并计算总页数")
local_goto_src = slice_method(gui, "def _goto_resource_local_page")
check("page < 1 or page > total_pages" in local_goto_src, "本地分页越界拦截")
check("_resource_pagers" in gui, "本地资源面板持有分页条控件字典")

# ============ 6. 本轮范围收口：不做地图上传/导入/云端，不留占位入口 ============
check("上传地图" not in gui, "GUI 不出现“上传地图”按钮/文案（本轮暂缓）")
check("导入地图" not in gui, "GUI 不出现“导入地图”按钮/文案（本轮暂缓）")
check("云同步" not in gui and "上传到云端" not in gui, "GUI 不出现云端上传/云同步误导入口")
# r3 已有的本地世界 zip 导入是真实可用功能（非占位），保留；本轮不新增任何上传/导入按钮
check("on_import_world_zip" in gui and "导入世界 zip" in gui,
      "保留 r3 已有的本地世界 zip 导入入口（真实功能，非本轮新增上传）")
check("不做云端上传" in gui or "云端上传" in gui, "地图面板说明明确不做云端上传（避免误以为已上云）")

# ============ 7. 来源诚实性：动态源状态可见，不声称全部搬完 ============
sources = world_sources.available_sources()
src_ids = {s["id"]: s for s in sources}
check(src_ids.get("curated", {}).get("enabled") is True, "精选索引源 enabled=True（离线兜底）")
check(src_ids.get("modrinth", {}).get("enabled") is False, "Modrinth 地图源如实标记为未启用（无 world 类型）")
check(src_ids.get("planetminecraft", {}).get("enabled") is False, "Planet Minecraft 如实标记为未接入稳定 API")
check(src_ids.get("curseforge", {}).get("enabled") is False, "CurseForge 如实标记为需 Key/条款")
check("内置" in world_sources.source_summary(), "地图页来源说明标注内置精选索引与受限动态源")

print(f"\n==== UI19.16 r4 分页/地图/头像/刷新修复守护：PASS={PASS} FAIL={FAIL} ====")
sys.exit(1 if FAIL else 0)
