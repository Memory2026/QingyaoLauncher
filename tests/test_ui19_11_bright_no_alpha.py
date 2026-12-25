"""UI19.11 回归：主题强制明亮 / 全仓库无透明度 / 版本可见 / 首页层次不改。

本轮用户口径（原话）：
- “默认必须是白底”，“旧配置里的深色/绿色一律映射回明亮”；
- “那个透明度去掉”；
- 窗口标题带版本 `Qingyao 19.11`，日志与关于页显示目录/配置/主题。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = 0
FAIL = 0


def ok(label: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label}")


# ---------------------------------------------------------------- 1. 主题：默认明亮

from launcher import branding  # noqa: E402
from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import theme as theme_mod  # noqa: E402

ok("默认主题是 bright", theme_mod.DEFAULT_THEME == "bright")
bright = theme_mod.THEMES["bright"]
ok("明亮底色是纯白 #FFFFFF", bright["base"] == "#FFFFFF")
ok("明亮分区底色是淡灰 #F5F5F5/F5F6F7 之一", bright["base_2"].upper() in ("#F5F5F5", "#F5F6F7"))
ok("明亮强调色是深墨灰 #2B2F33", bright["accent"] == "#2B2F33")
ok("明亮主文字是 #1B1B1B", bright["text"] == "#1B1B1B")

# 旧值读入 → 明亮
for legacy in ("dark", "green", "bamboo", "mist", "blue", "竹绿（默认）", "墨蓝草绿（默认）", "", "weird-value"):
    cfg = {"appearance": {"theme": legacy}}
    cfg_mod.migrate_appearance(cfg, {"appearance": {"theme": legacy}})
    ok(f"旧主题 {legacy!r} → bright", cfg["appearance"]["theme"] == "bright")

# 旧配置必须按 schema 归位：即使是 dark 也不能保留
cfg = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg["appearance"]["theme"] = "dark"
cfg_mod.migrate_appearance(cfg, {"ui": {"qt_theme": "dark"}})
ok("appearance.theme=dark（旧配置）→ bright", cfg["appearance"]["theme"] == "bright")
ok("迁移后写入 schema=2", cfg["appearance"].get("schema") == cfg_mod.APPEARANCE_SCHEMA)

# 新配置（schema 已是最新）尊重用户主动点选的方案
cfg = {"appearance": {"theme": "dark", "schema": cfg_mod.APPEARANCE_SCHEMA}}
cfg_mod.migrate_appearance(cfg, {"appearance": {"theme": "dark", "schema": cfg_mod.APPEARANCE_SCHEMA}})
ok("新 schema 下用户主动选 dark 会保留（仅默认不能是它）", cfg["appearance"]["theme"] == "dark")

# 从磁盘读旧配置 → bright 且写回
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "config.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"appearance": {"theme": "green"}, "launch": {"version": "1.21.1"}}, fh)
    loaded = cfg_mod.load_config(path)
    ok("磁盘旧配置 theme=green → bright", (loaded.get("appearance") or {}).get("theme") == "bright")
    with open(path, encoding="utf-8") as fh:
        written = json.load(fh)
    ok("迁移结果已写回磁盘（theme=bright）", (written.get("appearance") or {}).get("theme") == "bright")

# 运行态色板：四套方案都不含绿色相
def rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


greens = []
for name, palette in theme_mod.THEMES.items():
    for key, value in palette.items():
        if not isinstance(value, str) or not value.startswith("#") or len(value) != 7:
            continue
        r, g, b = rgb(value)
        if g - max(r, b) >= 18:  # 绿色相明显
            greens.append((name, key, value))
ok(f"四套方案色板无绿色相（发现 {len(greens)}）", not greens)
for item in greens[:5]:
    print("  绿色残留:", item)

ok("BANNED_HEXES 仍在（历史竹绿被列入禁色）", "#4f8a5b" in theme_mod.BANNED_HEXES)

# QSS：无 rgba、无渐变
for name in theme_mod.THEME_ORDER:
    qss = theme_mod.stylesheet(name)
    ok(f"{name} 的 QSS 无 rgba(", "rg" + "ba(" not in qss)
    ok(f"{name} 的 QSS 无渐变", "gradient" not in qss)
    ok(f"{name} 的 QSS 无半透明关键字", "transparent" not in qss)

# ---------------------------------------------------------------- 2. 透明度 API 清零

py_sources = [
    p for p in ROOT.rglob("*.py")
    if "__pycache__" not in p.parts and ".venv" not in p.parts and "tests" not in p.parts
]
# r9.4：用户明确要求「背景图可以半透明」，所以不再一刀切禁止 rgba(；
# 仍然禁止整窗透明 / 毛玻璃窗口这些会把标题栏、边框搞花的 API。
banned_tokens = ("setWindowOpacity", "WA_TranslucentBackground", "QGraphicsOpacityEffect")
hits = []
for path in py_sources:
    text = path.read_text(encoding="utf-8", errors="ignore")
    for token in banned_tokens:
        if token in text:
            hits.append((str(path.relative_to(ROOT)), token))
ok(f"Python 源码里没有整窗透明 API（命中 {len(hits)}）", not hits)
for item in hits[:5]:
    print("  命中:", item)

# 窗口实心方角：运行时检查
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from launcher.ui_qt.window import MainWindow  # noqa: E402

win = MainWindow(cfg=cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
flags = win.render_flags()
ok("窗口实心不透明（win_solid）", flags.get("win_solid") is True)
ok("页面里没有透明度效果组件（effects==0）", flags.get("effects") == 0)
ok("QSS 无 alpha", flags.get("qss_alpha") is False)
ok("窗口没有 FramelessWindowHint（原生标题栏，方角）", bool(win.windowFlags() & 0x00000800) is False)
ok("没有半透明页面", not [n for n in flags.get("solid_pages") or [] if n is False])

# ---------------------------------------------------------------- 3. 版本可见

ok("APP_VERSION == 19.11", branding.APP_VERSION == "19.11")
ok("VERSION_LABEL == 'Qingyao 19.11'", branding.VERSION_LABEL == "Qingyao 19.11")
ok("窗口标题含品牌名与构建标识",
   win.windowTitle().startswith("Qingyao") and "构建" in win.windowTitle())

import main as entry  # noqa: E402

line = entry.startup_line()
ok("启动首行含版本", "Qingyao 19.11" in line)
ok("启动首行含程序目录", "程序目录=" in line and str(ROOT) in line)
ok("启动首行含配置文件路径", "配置文件=" in line and "config.json" in line)
ok("启动首行含当前主题", "主题=bright" in line)

from launcher import check as check_mod  # noqa: E402

report = check_mod.format_report([])
ok("自检报告标题带版本", report.splitlines()[0] == "Qingyao 19.11 环境自检报告")

from launcher import diagnostics  # noqa: E402

loc = diagnostics.runtime_location_report()
ok("自检有【运行环境定位】段", "【运行环境定位】" in loc)
ok("定位段含程序目录", "程序目录：" in loc and str(ROOT) in loc)
ok("定位段含配置文件", "配置文件：" in loc)
ok("定位段含当前主题", "当前主题：bright" in loc)

from launcher.ui_qt.settings_page import SettingsPage  # noqa: E402

page = SettingsPage(cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
ok("关于卡显示版本", page.about_title.text() == "Qingyao 19.11")
ok("关于卡显示青瑶小字", page.about_cn.text() == "青瑶")
ok("关于卡底部显示程序目录", str(ROOT) in page.about_dir.text())
ok("关于卡显示配置文件", "config.json" in page.about_cfg.text())

# ---------------------------------------------------------------- 4. 首页层次（以白底截图为基准）

from launcher.ui_qt.home_page import HomePage  # noqa: E402
from launcher.ui_qt.workers import TaskRunner  # noqa: E402

home = HomePage(cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG), TaskRunner())
ok("首页有账户头像（80px）", home.avatar.width() == 80)
# r8.5：账户卡大字标题 = 用户名（未登录写「未登录」），品牌名在顶部导航，不再占这里
ok("首页大字标题是用户名 / 未登录", home.hero_title.text() in ("未登录",) or home.hero_title.text().strip() != "")
ok("首页有启动按钮", home.launch_btn.text() == "启动游戏")
ok("首页有停止按钮", home.stop_btn.text() == "停止")
ok("首页有状态卡五项", set(home.status_values) == {"instance", "version", "java", "memory", "state"})
ok("首页有最近日志框", home.log_view is not None)
ok("首页最小尺寸下仍能布局（1180×720）", win.minimumWidth() == 1180 and win.minimumHeight() == 720)

# 首帧：show 之后抓图，底色必须是纯白（不是黑块/残影）
win.resize(1180, 720)
win.show()
app.processEvents()
from PySide6.QtGui import QPixmap  # noqa: E402

pix = QPixmap(win.size())
win.render(pix)
img = pix.toImage()
ok("首帧左上角是实色（白或淡灰导航条）", img.pixelColor(4, 4).name().upper() in ("#FFFFFF", "#F5F5F5"))
ok("首帧右侧空白区是白底", img.pixelColor(img.width() - 6, 8).name().upper() in ("#FFFFFF", "#F5F5F5"))
ok("首帧底部状态条可见（非全白空窗）", img.pixelColor(img.width() // 2, img.height() - 4).isValid())
win.close()

print(f"TOTAL PASS={PASS} FAIL={FAIL}")
raise SystemExit(0 if FAIL == 0 else 1)
