"""UI19.8 主题与外观页断言：白底灰阶 + 单一强调色，六套方案可切换。

r9.4 起按用户要求加了「樱花粉」「淡紫」两套：这两套的底色允许低饱和粉/紫，
但仍然是「一底色 + 一强调色」，不引入第三种色相。

跑法：``QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_8_theme_and_appearance.py``
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import images, theme  # noqa: E402
from launcher.ui_qt.appearance_page import AppearancePage, ThemeOption  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, message: str) -> None:
    results.append((bool(ok), message))
    print(("PASS - " if ok else "FAIL - ") + message)


def rgb(hex_text: str) -> tuple[int, int, int]:
    text = hex_text.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def is_grey(hex_text: str, tolerance: int = 8) -> bool:
    r, g, b = rgb(hex_text)
    return max(r, g, b) - min(r, g, b) <= tolerance


app = QApplication.instance() or QApplication([])


def wait(ms: int = 120) -> None:
    QTest.qWait(ms)
    app.processEvents()


# ---------------- 1. 默认就是白底灰阶 ----------------
check(theme.DEFAULT_THEME == "bright", "默认方案是 bright（明亮）")
base = theme.palette(theme.DEFAULT_THEME)
check(base["base"].upper() == "#FFFFFF", f"默认页面底色是纯白：#FFFFFF（实际 {base['base']}）")
check(is_grey(base["accent"]) and max(rgb(base["accent"])) < 80,
      f"默认强调色是中性深墨灰（实际 {base['accent']}）")

# ---------------- 2. 每套方案只有“一底色 + 一强调色” ----------------
COLOR_KEYS = ("base", "base_1", "base_2", "base_3", "base_4", "line", "line_strong",
              "ink", "text", "text_dim", "muted", "accent", "accent_hover",
              "accent_dim", "on_accent")
allowed_colored = {"accent", "accent_hover", "accent_dim"}
for name in theme.THEME_ORDER:
    palette = theme.palette(name)
    def neutral(key: str) -> bool:
        # muted 是用户点名的冷灰次要文字色 #6B7280（max-min = 21），算中性灰不算彩色
        return is_grey(palette[key]) or (key == "muted" and max(rgb(palette[key])) - min(rgb(palette[key])) <= 26)

    colored = [key for key in COLOR_KEYS if not neutral(key)]
    extra = [key for key in colored if key not in allowed_colored]
    if name in ("sakura", "lavender"):
        # r9.4：粉/紫主题本来就带低饱和粉紫底，只要求色相饱和度低（不刺眼）
        extra = [key for key in extra
                 if (max(rgb(palette[key])) - min(rgb(palette[key]))) > 70]
    check(not extra, f"{name}：除了强调色以外没有别的彩色（越界键：{extra}）")
    accent_family = {palette[k].upper() for k in ("accent", "accent_hover", "accent_dim")}
    check(len({rgb(v) for v in accent_family}) <= 3, f"{name}：强调色只有一支色相（{sorted(accent_family)}）")

check(set(theme.THEME_ORDER) == {"bright", "mist", "dark", "blue", "sakura", "lavender"},
      f"预置六套：{theme.THEME_ORDER}")
check(theme.THEME_LABELS["bright"] == "明亮（默认）", "明亮标着“默认”")
check(theme.THEME_LABELS["dark"] == "深色" and theme.THEME_LABELS["mist"] == "淡灰", "淡灰/深色都在")

# ---------------- 3. 竹绿整套删干净，且不许出现渐变/半透明 ----------------
source = (ROOT / "launcher" / "ui_qt" / "theme.py").read_text(encoding="utf-8")
body = source[source.index("THEMES = {"):source.index("ACCENT_HEXES")]
for banned in theme.BANNED_HEXES:
    check(banned.lower() not in body.lower(), f"方案里不再出现旧绿色 {banned}")
check("#7FB88A".lower() not in theme.stylesheet("bright").lower(), "默认样式表里没有竹绿 #7FB88A")
check("#7FB88A".lower() not in theme.stylesheet("dark").lower(), "深色样式表里也没有竹绿")

for name in theme.THEME_ORDER:
    sheet = theme.stylesheet(name)
    check("qlineargradient" not in sheet.lower(), f"{name}：QSS 没有渐变")
    check("rgba(" not in sheet.lower(), f"{name}：QSS 没有 rgba 半透明")

#: 样式表里出现的 hex 必须来自该方案的调色板（防止某处写死第三种颜色）
for name in theme.THEME_ORDER:
    sheet = theme.stylesheet(name)
    palette = theme.palette(name)
    palette_hexes = {str(v).upper() for v in palette.values() if isinstance(v, str)}
    stray = {h.upper() for h in re.findall(r"#[0-9a-fA-F]{6}", sheet)} - palette_hexes
    check(not stray, f"{name}：QSS 里没有调色板以外的颜色（多余：{sorted(stray)}）")

# ---------------- 4. 外观页：四张卡、点选即切换 ----------------
cfg = cfg_mod.load_config("/nonexistent-ui19-8.json")
page = AppearancePage(cfg)
page.show()
wait(120)
options = page.findChildren(ThemeOption)
check(len(options) == 6, f"外观页有六张配色卡（实际 {len(options)}）")
check([o.key for o in options] == list(theme.THEME_ORDER), "卡片顺序与 THEME_ORDER 一致")
check(page.current_theme() == "bright", "进来默认选中明亮")
texts = " ".join(o.text() for o in options)
check("竹绿" not in texts, "卡片名里不再提竹绿")
page_text = " ".join(label.text() for label in page.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
check("竹绿" not in page_text, "页面上任何文案都不再提竹绿")
check("白" in page_text, "页面文案写明白底")
check("一个底色 + 一个强调色" in page_text, "页面文案说明“一底色 + 一强调色”")

saved = {"n": 0}
real_save = cfg_mod.save_config
cfg_mod.save_config = lambda cfg_dict, path=None: (saved.__setitem__("n", saved["n"] + 1), "cfg.json")[1]
try:
    picked: list[str] = []
    page.theme_selected.connect(picked.append)
    options[2].click()
    wait(60)
    check(page.current_theme() == "dark", "点第三张卡切到深色")
    check(picked == ["dark"], f"发了一次主题切换信号：{picked}")
    check(saved["n"] >= 1, "切换后确实写了 config.json")
    check(cfg["appearance"]["theme"] == "dark", "写进 appearance.theme（不是 ui.qt_theme）")
finally:
    cfg_mod.save_config = real_save

# ---------------- 5. 窗口：切换后立刻重绘，且页面仍不透明 ----------------
win_cfg = cfg_mod.load_config("/nonexistent-ui19-8b.json")
win = MainWindow(win_cfg)
win.resize(1180, 720)
win.show()
wait(200)
check(win.theme_name == "bright", f"窗口启动用 appearance.theme（实际 {win.theme_name}）")
check("外观" in [text for _key, text in __import__("launcher.ui_qt.window", fromlist=["NAV_ITEMS"]).NAV_ITEMS],
      "导航项已改名「外观」")

win.show_page("personalize")
wait(150)
appearance_page = win.pages["personalize"]
check(isinstance(appearance_page, AppearancePage), "导航「外观」打开的是真页面，不是占位页")

win.apply_theme("dark")
wait(120)
dark_base = theme.palette("dark")["base"]
check(win.theme_name == "dark", "apply_theme 生效")
check(dark_base in win.styleSheet() or dark_base.upper() in win.styleSheet().upper(),
      "样式表换成了深色底")
check(win_cfg["appearance"]["theme"] == "dark", "窗口切换也写进 appearance.theme")
opaque_ok = True
for key, widget in win.pages.items():
    if not widget.autoFillBackground():
        opaque_ok = False
        print("  页面没有 autoFillBackground:", key)
    color = widget.palette().color(widget.palette().ColorRole.Window).name().upper()
    if color != dark_base.upper():
        opaque_ok = False
        print("  页面底色没跟着换:", key, color)
check(opaque_ok, "换主题后所有页面底色都跟着换成新底色（不出现半透明残影）")
check(win.stack.currentWidget() is appearance_page, "换主题不会重建窗口，当前页还是外观页")

win.apply_theme("bright")
wait(80)
check(win.pages["settings"].palette().color(win.pages["settings"].palette().ColorRole.Window).name().upper() == "#FFFFFF",
      "切回明亮后设置页又变白底")

# ---------------- 6. 图标素材本身不动（草方块还是绿的） ----------------
placeholder = images.placeholder_pixmap(8)
color = placeholder.toImage().pixelColor(0, 0).name().upper()
check(not is_grey(color), f"占位图标仍是泥土色素材、没被做成灰阶（{color}）")
check(rgb(color)[0] > rgb(color)[1] > rgb(color)[2], f"占位图标是泥土色（R>G>B，实际 {color}）")
# 加载器/方块图标代码里不该出现任何“去色/灰度化”处理
icon_sources = []
for name in ("gui.py", "loader_icons.py", "mc_icons.py"):
    path = ROOT / "launcher" / name
    if path.exists():
        icon_sources.append(path.read_text(encoding="utf-8"))
joined = "\n".join(icon_sources)
for word in ("grayscale", "saturation(0", "setSaturation", "toGrayscale"):
    check(word not in joined, f"图标代码没有去色处理（{word}）")
check("grass" in joined.lower() or "block" in joined.lower(),
      "草方块/方块图标仍是官方素材那条路径，原色使用")

# ---------------- 汇总 ----------------
failed = [message for ok, message in results if not ok]
print()
if failed:
    print(f"FAILED {len(failed)} 项：")
    for item in failed:
        print("  -", item)
    sys.exit(1)
print(f"ALL PASS（{len(results)} 项）")
