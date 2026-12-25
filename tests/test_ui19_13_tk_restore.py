# -*- coding: utf-8 -*-
"""UI19.13：Tk 回退版守护测试（默认 Tk 启动 / 无 PySide6 启动闸门 / pack-grid 修复 / 四方案 / 文案锁定）。

云主机无显示器，真实 Tk 窗口会 xcb abort（环境问题），因此本文件以
源码静态断言 + 纯逻辑导入级校验为主，不创建 Tk 根窗口。
"""
from __future__ import annotations

import os
import py_compile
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


def read_cp936(rel: str) -> str:
    return open(os.path.join(ROOT, rel), "rb").read().decode("cp936")


# ---------- 1. main.py 默认 Tk，--ui qt 仍可选 ----------
import main  # noqa: E402

check(main.DEFAULT_UI == "qt", "main.py 默认界面为 qt（r8.1 起 Qt 是主线）")
check(main.parse_ui([]) == "qt", "无参数 parse_ui 返回 qt")
check(main.parse_ui(["--ui", "tk"]) == "tk", "--ui tk 显式返回 tk")
check(main.parse_ui(["--ui", "qt"]) == "qt", "--ui qt 仍可显式指定（可选增强）")
check(main.parse_ui(["--ui=qt"]) == "qt", "--ui=qt 形式可解析")

# ---------- 2. run.bat 启动链路不再检查/安装 PySide6 ----------
run_bat = read_cp936("run.bat")
check("call :ui_deps_gate" not in run_bat, "run.bat 不再调用 ui_deps_gate 闸门")
check("UI_ARG" not in run_bat, "run.bat 不再使用 UI_ARG 回退变量")
check("pip install -r requirements-ui.txt" in run_bat, "run.bat 启动链路会安装 requirements-ui.txt（Qt 为默认界面）")
check('"%VPY%" main.py %*' in run_bat, "run.bat 直接启动 main.py（默认 Tk）")
check("默认 Qt 新界面" in run_bat, "run.bat 启动提示写明默认 Qt 新界面")
check("call :install_optional" in run_bat, "run.bat 保留可选依赖（Pillow/tkinterdnd2）安装")
check("tkinterdnd2" in run_bat, "run.bat 仍安装 tkinterdnd2（Tk 拖拽依赖）")

# ---------- 3. 自检.bat：r9 起只有 Qt 一套界面，缺依赖就该引导安装 ----------
check_bat = read_cp936("自检.bat")
check("默认 Tk" not in check_bat and "默认界面仍是 Tk" not in check_bat,
      "自检.bat 不再写「默认 Tk」（r9 只有 Qt）")
check("安装界面依赖.bat" in check_bat, "自检.bat 会引导双击「安装界面依赖.bat」补依赖")

# ---------- 4. gui.py：崩溃修复 / 页面隔离 / 导航与按钮文案 / 四方案 ----------
gui = read("launcher/gui.py")
check("grid_slaves()" in gui and "frame.grid(" in gui, "_section 具备 pack/grid 自适应分支")
check("def _safe_build_page" in gui, "存在页面构建隔离方法 _safe_build_page")
check('_safe_build_page("home"' in gui and '_safe_build_page("personalize"' in gui,
      "七个页面均经 _safe_build_page 构建")
check("for key, text in ui_text.NAV:" in gui, "顶部导航使用 ui_text.NAV 锁定文案")
check("text=ui_text.BTN_LAUNCH" in gui, "首页主按钮使用锁定文案 BTN_LAUNCH")
check("text=ui_text.BTN_STOP" in gui, "首页停止按钮使用锁定文案 BTN_STOP")
check("text=ui_text.FOOTER_NOTE" in gui, "底部右侧使用锁定原文 FOOTER_NOTE")
check("def _build_theme_scheme_card" in gui, "外观页四方案卡片方法存在")
check("def _on_select_scheme" in gui, "方案点击切换方法存在")
check("divmod(idx, 2)" in gui, "四方案按 2×2 网格排列")
check("appearance.theme" in gui, "方案切换写回 config.json 的 appearance.theme")
check("APPEARANCE_BG_MUSIC_NOTE" in gui, "外观页背景/音乐说明卡使用锁定文案常量")

# ---------- 5. tk_theme 模块：四方案数据与配置读写 ----------
from launcher import tk_theme  # noqa: E402

check(tk_theme.DEFAULT_THEME == "bright", "默认主题 bright（唯一黑白方案）")
check(tk_theme.THEME_ORDER == ("bright", "blue", "green", "violet"),
      "四方案顺序 bright/blue/green/violet（1 黑白 + 3 彩色）")
check(tk_theme.THEME_LABELS["bright"] == "明亮（默认）", "明亮方案名逐字正确")
check(tk_theme.THEME_LABELS["blue"] == "晴空蓝", "蓝色方案名正确")
check(tk_theme.THEME_LABELS["green"] == "青草绿", "绿色方案名正确")
check(tk_theme.THEME_LABELS["violet"] == "薰衣紫", "紫色方案名正确")
check("黑白" in tk_theme.THEME_DESCRIPTIONS["bright"], "明亮说明标明唯一黑白方案")
check("蓝" in tk_theme.THEME_DESCRIPTIONS["blue"], "蓝色说明含蓝")
check(tk_theme.normalize("") == "bright" and tk_theme.normalize("unknown") == "bright",
      "非法/空主题归位 bright")
# 旧 mist/dark（灰底易看成黑）归位唯一黑白 bright；旧 blue（灰蓝）升级为新晴空蓝。
check(tk_theme.normalize("mist") == "bright", "旧 mist 淡灰映射到 bright")
check(tk_theme.normalize("dark") == "bright", "旧 dark 深色映射到 bright")
check(tk_theme.normalize("blue") == "blue", "旧 blue 灰蓝映射到新晴空蓝")
palette = {}
key = tk_theme.apply_to_palette(palette, "green")
check(key == "green" and palette["rice"] == "#FFFFFF" and palette["bamboo"] == "#15803D",
      "apply_to_palette 原地写入青草绿方案色值")
tk_theme.apply_to_palette(palette, "blue")
check(palette["bamboo"] == "#2563EB", "蓝色方案强调色生效")
tk_theme.apply_to_palette(palette, "violet")
check(palette["bamboo"] == "#7C3AED", "紫色方案强调色生效")
tk_theme.apply_to_palette(palette, "bright")
check(palette["bamboo"] == "#2B2F33", "切回 bright 强调色为 #2B2F33")
cfg = {}
check(tk_theme.write_theme(cfg, "blue") == "blue" and cfg["appearance"]["theme"] == "blue",
      "write_theme 写入 appearance.theme")
check(tk_theme.read_theme(cfg) == "blue", "read_theme 读回 blue")
check(tk_theme.read_theme({}) == "bright", "无配置时读回 bright")

# 方案写回后必须盖 schema=2 章，否则下次启动会被旧配置迁移强制归位 bright
from launcher import config as cfg_mod  # noqa: E402

cfg_green = {"appearance": {"theme": "green"}}
tk_theme.write_theme(cfg_green, "green")
cfg_green["appearance"][cfg_mod.APPEARANCE_SCHEMA_KEY] = cfg_mod.APPEARANCE_SCHEMA
cfg_mod.migrate_appearance(cfg_green, cfg_green)
check(cfg_green["appearance"]["theme"] == "green", "schema=2 时新彩色方案持久化不被迁移抹掉")
cfg_legacy = {"appearance": {"theme": "dark"}}
cfg_mod.migrate_appearance(cfg_legacy, cfg_legacy)
check(cfg_legacy["appearance"]["theme"] == "bright", "schema 缺失的旧配置仍强制归位 bright")
cfg_unknown = {"appearance": {"theme": "bamboo", "schema": 2}}
cfg_mod.migrate_appearance(cfg_unknown, cfg_unknown)
check(cfg_unknown["appearance"]["theme"] == "bright", "schema=2 但无法识别的主题归位 bright")

# ---------- 6. ui_text 锁定文案 ----------
from launcher import ui_text  # noqa: E402

check(ui_text.NAV == (("home", "首页 / 启动"), ("versions", "游戏版本下载"),
                      ("personalize", "外观"), ("settings", "设置")),
      "导航四项文案逐字锁定")
check(ui_text.BTN_LAUNCH == "启动游戏" and ui_text.BTN_STOP == "停止", "首页按钮文案锁定")
check(ui_text.FOOTER_NOTE == "仅使用 Python 标准库 / PySide6 · 不含官方游戏文件",
      "底部右侧锁定原文保留（PySide6 字样待用户确认）")
check(ui_text.THEME_CARD_TITLE == "配色方案", "外观页卡片标题锁定")
check("appearance.theme" in ui_text.THEME_STATUS_FMT, "主题状态行含配置键名")
check("预混合到不透明底图" in ui_text.APPEARANCE_BG_MUSIC_NOTE, "背景/音乐说明含截图原文关键句")
check("python main.py --ui tk" in ui_text.APPEARANCE_BG_MUSIC_NOTE, "背景/音乐说明含 --ui tk 原文")

# ---------- 7. diagnostics 自检提示不再引导安装 ----------
from launcher import diagnostics  # noqa: E402

hint = "\n".join(diagnostics._ui_install_hint_lines())
check("PySide6" in hint and "安装界面依赖" in hint, "自检提示 Qt 界面需要 PySide6")
check("--ui tk" in hint, "自检提示 Tk 只剩临时回退")
check("pip install" not in hint and "193 MB" not in hint and "634 MB" not in hint,
      "自检提示不含旧 pip 命令与旧体积数字")

# ---------- 8. Tk 运行依赖保留；gui.py 可编译 ----------
req_opt = read("requirements-optional.txt")
check("tkinterdnd2" in req_opt and "Pillow" in req_opt, "requirements-optional.txt 保留 Tk 可选依赖")
py_compile.compile(os.path.join(ROOT, "launcher", "gui.py"), doraise=True)
py_compile.compile(os.path.join(ROOT, "launcher", "tk_theme.py"), doraise=True)
py_compile.compile(os.path.join(ROOT, "main.py"), doraise=True)
check(True, "gui.py / tk_theme.py / main.py 均通过 py_compile")

print(f"\n==== UI19.13 Tk 回退守护：PASS={PASS} FAIL={FAIL} ====")
sys.exit(1 if FAIL else 0)
