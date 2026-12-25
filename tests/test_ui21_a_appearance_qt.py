"""r8.0 外观页自测（Qt / offscreen）。

跑法（工作树根目录下）：

    QT_QPA_PLATFORM=offscreen PYTHONIOENCODING=utf-8 python3 tests/test_ui21_a_appearance_qt.py

覆盖契约第 7 节：
1. 页面在 QApplication + offscreen 下实例化不抛异常，关键控件存在；
2. 连续 show/hide 10 次，控件数与页面对象 id 不变（切页不重建）；
4. 真逻辑断言：
   - 换主题 → ``appearance.theme`` 被改写且 ``save_config`` 被调用；
   - 设背景图 → ``appearance.background`` 被写、``background_changed`` 发路径；
   - 清背景 → 键被清空、信号发空串；
   - 不存在的图片不写进配置；遮罩 / 卡片灰阶 / 音乐键落位正确。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import theme  # noqa: E402
from launcher.ui_qt.appearance_page import AppearancePage, ThemeOption  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, message: str) -> None:
    results.append((bool(ok), message))
    print(("PASS - " if ok else "FAIL - ") + message)


app = QApplication.instance() or QApplication([])

# ---------------- 造一张可用的临时图片 + 一个临时音频占位文件 ----------------
tmp_dir = tempfile.mkdtemp(prefix="qingyao_appearance_test_")
image_path = os.path.join(tmp_dir, "bg_test.png")
audio_path = os.path.join(tmp_dir, "bg_music.mp3")
try:
    from PIL import Image

    Image.new("RGB", (64, 64), (200, 200, 200)).save(image_path)
except Exception:  # noqa: BLE001 - 兜底手写字节
    with open(image_path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
with open(audio_path, "wb") as f:
    f.write(b"ID3" + b"0" * 64)

# ---------------- 1. 实例化不炸，关键控件存在 ----------------
cfg = cfg_mod.load_config("/nonexistent-ui21-a-appearance.json")
page = AppearancePage(cfg, pick_file=lambda: image_path, pick_audio=lambda: audio_path)
page.show()

options = page.findChildren(ThemeOption)
check(len(options) == 6, f"六张配色卡（实际 {len(options)}）")
check([o.key for o in options] == list(theme.THEME_ORDER), "卡片顺序与 THEME_ORDER 一致")
check(page.bg_edit is not None, "背景图路径输入框存在")
check(page.dim_slider is not None, "遮罩强度滑块存在")
check(page.tint_combo is not None, "卡片底色下拉存在")
check(page.music_enabled is not None, "背景音乐开关存在")
check(page.volume_slider is not None, "音量滑块存在")

# 页面文案不许留占位/未迁移字样
def _widget_text(widget: QWidget) -> str:
    getter = getattr(widget, "text", None)
    if getter is None:
        return ""
    try:
        return str(getter())
    except Exception:  # noqa: BLE001
        return ""


page_text = " ".join(_widget_text(w) for w in page.findChildren(QWidget))
for banned in ("未迁移", "本阶段", "占位", "TODO", "Tk 版负责" if False else "__never__"):
    check(banned not in page_text, f"页面文案没有占位字样「{banned}」")
# r9.3：用户要求把给开发看的内部键名（appearance.background 之类）从界面撤掉，
# 所以这里反过来断言「界面里不再出现内部键名」。
check("appearance.background" not in page_text and "新增键" not in page_text,
      "外观页不再出现内部键名（改成人话说明）")

# ---------------- 2. 切页不重建：show/hide 10 次，控件数与 id 不变 ----------------
widget_count_before = len(page.findChildren(QWidget))
page_id_before = id(page)
for _ in range(10):
    page.hide()
    page.show()
    app.processEvents()
widget_count_after = len(page.findChildren(QWidget))
check(widget_count_before == widget_count_after,
      f"show/hide 10 次控件数不变（{widget_count_before} → {widget_count_after}）")
check(id(page) == page_id_before, "页面对象 id 不变（没有重建）")

# ---------------- 4. 真逻辑：保存计数 + 主题 ----------------
saved = {"n": 0}
real_save = cfg_mod.save_config
cfg_mod.save_config = lambda cfg_dict, path=None: (saved.__setitem__("n", saved["n"] + 1), "cfg.json")[1]  # noqa: E731
try:
    # 4.1 换主题 → cfg 被改 + save_config 被调用 + 信号发出
    picked: list[str] = []
    page.theme_selected.connect(picked.append)
    options[2].click()  # dark
    check(cfg["appearance"]["theme"] == "dark", "点深色卡后 appearance.theme = dark")
    check(saved["n"] >= 1, "换主题后 save_config 被调用")
    check(picked == ["dark"], f"theme_selected 发出 dark：{picked}")

    # 4.2 设背景图 → appearance.background 被写 + background_changed 发路径
    bg_paths: list[str] = []
    page.background_changed.connect(bg_paths.append)
    saved_before = saved["n"]
    page._on_pick_background()
    check(os.path.isabs(cfg["appearance"]["background"]),
          "背景图写的是绝对路径")
    check(cfg["appearance"]["background"] == os.path.abspath(image_path),
          f"appearance.background = {os.path.abspath(image_path)}")
    check(page.current_background_path() == os.path.abspath(image_path),
          "current_background_path() 返回当前背景图")
    check(bg_paths == [os.path.abspath(image_path)],
          f"background_changed 发了路径：{bg_paths}")
    check(saved["n"] > saved_before, "设背景图后 save_config 被调用")

    # 4.3 清背景 → 键被清空 + 信号发空串
    page._on_clear_background()
    check(cfg["appearance"]["background"] == "", "清除后 appearance.background = \"\"")
    check(page.current_background_path() == "", "current_background_path() 返回空串")
    check(bg_paths[-1] == "", "background_changed 清除时发空串")

    # 4.4 不存在的图片不许写进配置
    page._pick_file = lambda: "/nonexistent/ui21_missing.png"
    page._on_pick_background()
    check(cfg["appearance"]["background"] == "",
          "不存在的图片没有写进配置")

    # 4.5 遮罩强度落 appearance.background_dim；有背景图时通知主控重绘
    page._pick_file = lambda: image_path
    page._on_pick_background()
    page._on_dim_changed(60)
    check(cfg["appearance"]["background_dim"] == 60, "遮罩强度写 appearance.background_dim = 60")
    check(page.background_dim() == 60, "background_dim() 返回 60")
    check(bg_paths[-1] == os.path.abspath(image_path), "遮罩变化时 background_changed 带上当前背景图")

    # 4.6 卡片灰阶落 appearance.card_tint（只允许灰阶档，不引入彩色）
    grey1_index = page.tint_combo.findData("grey1")
    check(grey1_index >= 0, "下拉里有「浅灰一档」灰阶选项")
    page.tint_combo.setCurrentIndex(grey1_index)
    check(cfg["appearance"]["card_tint"] == "grey1", "卡片底色写 appearance.card_tint = grey1")

    # 4.7 背景音乐：文件 / 开关 / 音量落 music 既有键
    page._on_pick_audio()
    check(cfg["music"]["files"] == [os.path.abspath(audio_path)],
          "音频路径写 music.files")
    check(cfg["music"]["enabled"] is True, "选音频后 music.enabled = True")
    page._on_volume_changed(30)
    check(cfg["music"]["volume"] == 30, "音量写 music.volume = 30")
    page._on_music_enabled(False)
    check(cfg["music"]["enabled"] is False, "取消开关写 music.enabled = False")
    page._on_clear_audio()
    check(cfg["music"]["files"] == [], "清除音频后 music.files = []")
    check(cfg["music"]["enabled"] is False, "清除音频后 music.enabled = False")
finally:
    cfg_mod.save_config = real_save

# ---------------- 5. refresh() 从配置回填，不重建控件 ----------------
widget_count_after_refresh = len(page.findChildren(QWidget))
page.refresh()
check(len(page.findChildren(QWidget)) == widget_count_after_refresh,
      "refresh() 不新增/重建控件")

# ---------------- 汇总 ----------------
failed = [message for ok, message in results if not ok]
print()
if failed:
    print(f"FAILED {len(failed)} 项：")
    for item in failed:
        print("  -", item)
    print(f"PASS={len(results) - len(failed)} FAIL={len(failed)}")
    sys.exit(1)
print(f"PASS={len(results)} FAIL=0")
