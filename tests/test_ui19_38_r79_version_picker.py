"""UI19.38 r7.9：点模组 → 版本列表 → 下载（PCL 式交互 + 布局空间断言）。

本机 Tk 无法真实起窗（xcb abort），所以这份测试分三层，全部可跑：
  A. 纯逻辑层：``launcher/version_picker.py`` 的行模型 / 单选状态机 / 按钮状态机 / 文本省略；
  B. 布局度量 + 几何断言：一屏可见行数、按钮与列表不交叠、控件不越出父容器；
  C. 源码契约：点条目直接进版本列表、无阻塞确认框、无网络请求、路径只在选中行、
     旧版「横铺路径 / 下拉框选版本」已被删除。

最后附「进程内假 widget 模拟」：用几何矩形模拟列表行、滚动条、下载按钮，跑一遍
选中 → 下载 → 完成的状态迁移，断言按钮矩形始终不与列表矩形重叠且始终在可视区内。
"""
from __future__ import annotations

import os
import re
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from launcher import install_targets, version_picker as vp  # noqa: E402

PASS = 0
FAIL = 0
FAILED: list[str] = []


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        FAILED.append(label)
        print(f"FAIL - {label}")


def read(path: str) -> str:
    with open(os.path.join(ROOT_DIR, path), encoding="utf-8") as f:
        return f.read()


def slice_method(src: str, start: str) -> str:
    i = src.index(start)
    nxt = src.find("\n    def ", i + len(start))
    return src[i:nxt if nxt != -1 else len(src)]


print("== A1. 行模型：版本号 + 加载器 + 已安装状态 ==")
row = vp.PickRow(version_id="26.4.1", title="26.4.1", loader="fabric-loader-0.20.1",
                 installed=False, game_dir=r"D:\Qingyao\instances\26_4_1")
check(row.label == "26.4.1", "行主标题就是版本号")
check("fabric" in row.subtitle and "未安装" in row.subtitle,
      f"副标题含加载器 + 安装状态：{row.subtitle}")
row.installed = True
check("已安装" in row.subtitle, f"装好后副标题变「已安装」：{row.subtitle}")

print()
print("== A2. 单选状态机（鼠标点 / 键盘上下）==")
sel = vp.Selection(6)
check(sel.index == -1 and not sel.has_selection, "初始未选中（-1）")
sel.select(2)
check(sel.index == 2 and sel.is_selected(2) and not sel.is_selected(1),
      "点第 3 行 → 选中且单选（不会同时选中两行）")
sel.move(1)
check(sel.index == 3, "按 ↓ 移到下一行")
sel.move(-2)
check(sel.index == 1, "按 ↑ 回退两行")
sel.move(-99)
check(sel.index == 0, "↑ 到顶不越界")
sel.move(99)
check(sel.index == 5, "↓ 到底不越界")
sel.clear()
check(sel.index == -1, "可以清除选中（下载按钮回到禁用）")
sel.move(1)
check(sel.index == 0, "未选中时按 ↓ 选中第一行")
empty = vp.Selection(0)
empty.move(1)
check(empty.index == -1 and not empty.has_selection, "空列表按方向键不崩、仍为未选中")

print()
print("== A3. 下载按钮状态机（未选禁用 / 选中可用 / 下载中禁用 / 完成）==")
s = vp.Selection(3)
check(vp.can_download(s) is False, "★ 未选版本 → 不可下载")
check(vp.button_text(s) == "下载（先选版本）", f"未选时按钮文案：{vp.button_text(s)}")
s.select(0)
check(vp.can_download(s) is True, "★ 选中版本 → 可下载")
check(vp.button_text(s) == "下载", "选中后按钮就是「下载」")
check(vp.can_download(s, busy=True) is False, "★ 下载中 → 禁用（防重复点击）")
check(vp.button_text(s, busy=True) == "下载中…", "下载中按钮文案：下载中…")
check(vp.can_download(s, done=True) is False and vp.button_text(s, done=True) == "已安装",
      "★ 完成后按钮变「已安装」且不可再点")
check(vp.button_text(s, failed=True) == "重试下载" and vp.can_download(s, busy=False),
      "失败后可以重试")
check(vp.can_download(s, blocked_reason="无存档") is False,
      "有阻塞原因（如数据包没有存档）时也不可点")

print()
print("== B1. 布局空间：一屏必须看到足够多行 ==")
check(vp.MIN_VISIBLE_ROWS == 5, "验收下限：一屏 5 行")
check(vp.visible_rows(vp.DEFAULT_WIN_H) >= vp.MIN_VISIBLE_ROWS,
      f"默认窗口（{vp.DEFAULT_WIN_H}px）可见 {vp.visible_rows(vp.DEFAULT_WIN_H)} 行 ≥ 5")
check(vp.visible_rows(vp.DEFAULT_WIN_H) >= 7,
      f"默认窗口实际能看 {vp.visible_rows(vp.DEFAULT_WIN_H)} 行（目标 5~8 行的舒适区）")
min_h = vp.min_window_height(vp.MIN_VISIBLE_ROWS)
check(vp.visible_rows(min_h) == vp.MIN_VISIBLE_ROWS,
      f"最小窗口高 {min_h}px 时正好完整显示 {vp.visible_rows(min_h)} 行")
check(vp.visible_rows(760) >= 5, f"哪怕是 760px 的老窗口也有 {vp.visible_rows(760)} 行")
check(vp.chrome_height() == vp.HEADER_H + vp.FOOTER_H + vp.PAD,
      "头部 + 底部按钮条 + 内边距是固定占用（不靠挤压列表来放文字）")
check(vp.ROW_H_SELECTED > vp.ROW_H,
      "选中行因为多一行「安装到：…」而更高，布局按最坏情况算可见行数")

print()
print("== B2. 几何：按钮不与列表交叠、控件不越出可视区、滚动条独占留白 ==")
win_w, win_h = vp.DEFAULT_WIN_W, vp.DEFAULT_WIN_H
pad = vp.PAD
header = (0, 0, win_w, vp.HEADER_H)
footer = (0, win_h - vp.FOOTER_H, win_w, vp.FOOTER_H)
list_area = (pad, vp.HEADER_H, win_w - vp.SCROLLBAR_COL_W - pad,
             win_h - vp.HEADER_H - vp.FOOTER_H)
scrollbar = (win_w - vp.SCROLLBAR_COL_W + vp.LIST_RIGHT_GUTTER, vp.HEADER_H,
             vp.SCROLLBAR_W, win_h - vp.HEADER_H - vp.FOOTER_H)
download_btn = (win_w - pad - 132, win_h - 52, 132, 34)
cancel_btn = (win_w - pad - 132 - 92, win_h - 52, 80, 34)

check(vp.rects_overlap(list_area, download_btn) is False,
      "★ 列表区与【下载】按钮不交叠")
check(vp.rects_overlap(list_area, scrollbar) is False,
      f"★ 列表区与滚动条不交叠（滚动条有 {vp.LIST_RIGHT_GUTTER}px 独立留白）")
check(vp.rects_overlap(download_btn, cancel_btn) is False, "【下载】与【取消】不重叠")
check(vp.fits_inside(download_btn, footer), "【下载】按钮完整落在底部按钮条内（常驻可见）")
check(vp.fits_inside(list_area, (0, 0, win_w, win_h)), "列表区完整落在窗口内")
check(vp.fits_inside(scrollbar, (0, 0, win_w, win_h)), "滚动条完整落在窗口内")
problems = vp.layout_problems(
    {"list": list_area, "btn": download_btn, "cancel": cancel_btn,
     "scroll": scrollbar, "footer": footer, "header": header},
    must_not_overlap=[("list", "btn"), ("list", "scroll"), ("btn", "cancel"),
                      ("header", "list"), ("footer", "list")],
    must_inside=[("list", (0, 0, win_w, win_h)), ("btn", "footer"),
                 ("scroll", (0, 0, win_w, win_h))])
check(problems == [], f"★ 布局体检零问题：{problems}")
# 反证：故意重叠必须被检出（证明断言本身有效）
bad = vp.layout_problems({"list": list_area, "btn": (list_area[0], list_area[1], 200, 40)},
                         must_not_overlap=[("list", "btn")])
check(bool(bad), "反证：人为把按钮压进列表 → 体检能报错（说明断言不是空转）")

# 列表高度必须放得下 5 行（这是「列表占主体」的硬指标）
rows_in_list = list_area[3] // vp.ROW_H_SELECTED
check(rows_in_list >= vp.MIN_VISIBLE_ROWS,
      f"列表区高度 {list_area[3]}px ÷ 选中行高 {vp.ROW_H_SELECTED}px = {rows_in_list} 行 ≥ 5")

print()
print("== B3. 路径信息不占列表空间：只有选中行才显示 ==")
r = vp.PickRow(version_id="26.4.1", title="26.4.1", loader="Fabric 0.20.1",
               installed=True, game_dir=r"D:\Qingyao\instances\26_4_1")
text = vp.install_dir_text(r, "mods")
check(text.startswith("安装到：") and text.endswith("mods"),
      f"选中行的小字只说人话：{text}")
check("版本定义根" not in text, "★ 不出现「版本定义根」这种内部术语")
long_path = "D:\\" + "\\".join(["很长的目录名" * 3] * 6) + "\\mods"
elided = vp.elide("安装到：" + long_path, vp.PATH_MAX_CHARS)
check(len(elided) <= vp.PATH_MAX_CHARS and elided.endswith("…"),
      f"超长路径被省略号截断（{len(elided)} 字符），不会把行撑宽被父容器裁掉")
check(vp.elide("短路径", 40) == "短路径", "短路径原样显示（不无脑加省略号）")
# 未选中时列表里没有任何路径文本：状态条用 describe_target_text(None)
check("安装到" not in vp.describe_target_text(None, "mods"),
      "★ 未选中时状态条不含任何「安装到」路径")
check("先选择" in vp.describe_target_text(None, "mods"), "未选中时提示先选目标版本")
check("26.4.1" in vp.describe_target_text(r, "mods"), "选中后状态条显示选中了哪个版本")
drow = vp.PickRow(version_id="26.4.1", game_dir=r"D:\Qingyao\instances\26_4_1")
check("datapacks" in vp.install_dir_text(drow, "datapacks", "我的世界"),
      "数据包落点精确到 saves\\<存档>\\datapacks")

print()
print("== C1. 源码契约：交互链 = 点模组 → 版本列表（无中间确认框、无网络） ==")
gui_src = read("launcher/gui.py")
wizard = slice_method(gui_src, "def _open_install_wizard")
check("vp.pick_rows(" in wizard, "★ 面板用本地版本清单构建列表（pick_rows）")
check("local_versions.scan_sources" in wizard and "local_versions.scan_folder" in wizard,
      "版本来源是本地扫描（点一下就出列表）")
for banned in ("requests.", "urllib", "urlopen", "modrinth.search", "modrinth.list_versions"):
    check(banned not in wizard, f"面板打开过程不发网络请求：{banned} 不在其中")
for banned in ("askyesno", "askokcancel"):
    check(banned not in wizard, f"没有阻塞式确认框：{banned}")
check("self._theme_toplevel()" in wizard or "tk.Toplevel(self.root)" in wizard,
      "是一个独立的选择面板窗口（不是塞在小卡片里；r7.9 起统一走 _theme_toplevel 铺主题底）")
check("resizable(True, True)" in wizard, "面板可缩放/最大化，列表能跟着变高")
check("vp.min_window_height(vp.MIN_VISIBLE_ROWS)" in wizard,
      "最小尺寸按「5 行完整可见」算，不是拍脑袋的固定值")
check("下载（先选版本）" in wizard and 'state="disabled"' in wizard,
      "★ 未选版本时按钮 disabled 且文案写明原因")
check("tk.Canvas(body" in wizard and "ttk.Scrollbar(body" in wizard,
      "列表用自己的 canvas + 滚动条（独立滚动区）")
check("columnconfigure(1, weight=0, minsize=vp.SCROLLBAR_W + vp.LIST_RIGHT_GUTTER)" in wizard,
      "滚动条独占一列留白，不覆盖列表")
check("side=\"bottom\"" in wizard or "side='bottom'" in wizard,
      "底部下载条固定在下方（不随列表滚动跑掉）")
check(vp.install_dir_text.__name__ and "vp.install_dir_text" in wizard,
      "★ 路径只在选中行里用 install_dir_text 生成（按需显示）")
check("vp.describe_target_text" in wizard, "状态条文案由统一函数给出")
check("_picker_state" in wizard, "对外暴露 _picker_state（可被测试/诊断读取）")
check('win.bind("<Down>"' in wizard and 'win.bind("<Up>"' in wizard,
      "键盘 ↑/↓ 也能切换选中行")
check('win.bind("<Return>"' in wizard, "回车可直接下载")
check("_install_online_resource(" in wizard and "on_state=on_state_change" in wizard,
      "下载走既有安装逻辑，并把按钮状态回传")
check("ensure_version_instance(" in wizard,
      "下载前把该版本绑定到独立实例目录（版本隔离）")
check("validate_target(" in wizard and wizard.index("validate_target(") < wizard.index(
    "_install_online_resource("), "校验先于真正下载（不可用的目标不会开始下载）")
check("安装该版本" in wizard, "未安装版本行内直接给【安装该版本】")

print()
print("== C2. 源码回购：旧的「横铺路径 / 下拉选版本」已删除 ==")
online_card = slice_method(gui_src, "def _render_online_resource_cards")
check("选择版本并安装" not in online_card, "卡片按钮不再叫「选择版本并安装」（改「选择版本并下载」）")
check("选择版本并下载" in online_card, "卡片入口文案：选择版本并下载")
check("wraplength=150" not in online_card,
      "★ 不再用 150px 写死折行（旧截图「点击条目 显示落…」被裁的根因）")
check("action.pack(side=\"right\", fill=\"y\"" not in online_card,
      "★ 不再用右侧 side 纵列挤压中间文本（重叠根因）")
check(".grid(row=4, column=0, columnspan=2, sticky=\"we\"" in online_card,
      "按钮单独占卡片最后一行（不与文字互相覆盖）")
check("_sync_card_wrap" in online_card and "wraplength=width" in online_card,
      "正文折行宽度跟随容器实时宽度（窄窗口换行而不是被裁）")

browser_build = slice_method(gui_src, "def _build_online_resource_browser")
check("版本定义根" not in browser_build, "资源页顶部不再出现「版本定义根」")
check("instances" not in browser_build or "\\instances" not in browser_build,
      "资源页顶部不再横铺实例路径")
check("点任意资源条目" in browser_build or "点条目" in browser_build,
      "顶部只留一句「怎么装」的说明")
load_src = slice_method(gui_src, "def _load_online_resources")
check("版本定义根" not in load_src and "运行目录：" not in load_src,
      "刷新列表时也不再拼长路径（r7.8 截图那行的来源已移除）")
check("选目标版本" in load_src, "刷新后仍显示简短操作提示")

print()
print("== C3. 构建标识 ==")
from launcher import gui as gui_mod  # noqa: E402
stamp = gui_mod.build_stamp()
check(re.fullmatch(r"r\d+\.\d+(\.\d+)? · [0-9a-f]{8}", stamp) is not None,
      f"build_stamp() 形如 r7.9(.x) · 8 位短哈希：{stamp}")
check(gui_mod.APP_RELEASE.startswith(("r7.9", "r8.0", "r8.1", "r8.3", "r8.4", "r8.5", "r8.6", "r8.7", "r8.8", "r8.9", "r9.0", "r9.3", "r9.4", "r9.5", "r9.6", "r9.7", "r9.8", "r9.8.1", "r9.9", "r9.10", "r9.12", "r9.13", "r9.14", "r9.15", "r9.16")), f"APP_RELEASE 已提升到 r7.9 系（当前 {gui_mod.APP_RELEASE}）")

print()
print("== D. 假 widget 模拟：选中 → 下载 → 完成的几何与状态迁移 ==")


class FakePicker:
    """把面板的关键几何/状态搬到一个可计算的小模型里，逐步断言。"""

    def __init__(self, rows: int, win_h: int = vp.DEFAULT_WIN_H):
        self.sel = vp.Selection(rows)
        self.busy = False
        self.done = False
        self.failed = False
        self.win_h = win_h
        self.list_rect = (vp.PAD, vp.HEADER_H,
                          vp.DEFAULT_WIN_W - vp.PAD - vp.SCROLLBAR_COL_W,
                          vp.list_viewport_height(win_h))
        self.btn_rect = (vp.DEFAULT_WIN_W - vp.PAD - 132, win_h - 52, 132, 34)

    @property
    def enabled(self) -> bool:
        return vp.can_download(self.sel, busy=self.busy, done=self.done,
                               blocked_reason="")

    @property
    def text(self) -> str:
        return vp.button_text(self.sel, busy=self.busy, done=self.done, failed=self.failed)

    def click_row(self, i):
        self.sel.select(i)

    def click_download(self):
        if not self.enabled:
            return "blocked"
        self.busy = True
        return "started"

    def finish(self, ok=True):
        self.busy = False
        if ok:
            self.done = True
        else:
            self.failed = True

    def geometry_ok(self) -> bool:
        return (not vp.rects_overlap(self.list_rect, self.btn_rect)
                and vp.fits_inside(self.btn_rect, (0, 0, vp.DEFAULT_WIN_W, self.win_h)))


fp = FakePicker(9)
check(fp.text == "下载（先选版本）" and not fp.enabled, "打开面板：未选版本、按钮灰")
check(fp.click_download() == "blocked", "★ 未选就点下载 → 被拦住（什么都不会开始）")
fp.click_row(4)
check(fp.enabled and fp.text == "下载", "★ 点第 5 行 → 按钮变可用")
check(fp.click_download() == "started" and fp.busy, "点下载 → 进入下载中")
check(fp.text == "下载中…" and not fp.enabled, "★ 下载中按钮禁用（防重复点击）")
check(fp.click_download() == "blocked", "下载中再点一次 → 不会重复发起")
fp.finish(ok=True)
check(fp.text == "已安装" and not fp.enabled, "★ 完成 → 按钮变「已安装」")
check(fp.geometry_ok(), "三个状态下按钮矩形都不与列表重叠、且完整在可视区")
for h in (vp.min_window_height(5), 720, 840, 1000):
    f2 = FakePicker(9, win_h=h)
    f2.click_row(2)
    check(f2.geometry_ok() and vp.visible_rows(h) >= 5,
          f"窗口高 {h}px：按钮不压列表且可见 {vp.visible_rows(h)} 行 ≥ 5")
fp2 = FakePicker(9)
fp2.click_row(0)
fp2.click_download()
fp2.finish(ok=False)
check(fp2.text == "重试下载" and fp2.enabled, "下载失败 → 按钮变「重试下载」且可再点")

print()
print("== E. 与版本隔离的接线：目标目录 == 该版本自己的 game_dir ==")
check(hasattr(install_targets, "target_for_version"), "存在 target_for_version（版本 → 独立实例目录）")
check("resolve_dir" in dir(install_targets), "存在 resolve_dir（统一算落盘目录）")
check(vp.install_dir_text(vp.PickRow(version_id="26.4.1", game_dir=r"D:\Qingyao\instances\26_4_1"),
                          "mods").endswith(r"instances\26_4_1\mods"),
      "★ 选中 26.4.1 时「安装到」= 该版本 game_dir\\mods（不是共享根）")

print()
if FAILED:
    print("失败项：")
    for item in FAILED:
        print("  -", item)
print(f"UI19.38 r7.9 版本选择面板测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
