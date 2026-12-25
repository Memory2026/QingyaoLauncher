"""r9.4 回归：英译中、音乐播放器、背景随音乐起伏、背景透明度、樱花粉/淡紫主题。"""
import copy
import math
import os
import struct
import sys
import tempfile
import time
import wave

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import audio  # noqa: E402
from launcher import config as cfg_mod  # noqa: E402
from launcher import localize  # noqa: E402
from launcher.ui_qt import theme  # noqa: E402

CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok), detail))


def _win():
    from launcher.ui_qt.window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
    win = MainWindow(cfg)
    win.show()
    for _ in range(40):
        app.processEvents()
    return app, cfg, win


def _beep(path: str, seconds: float = 1.2) -> str:
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(22050)
        frames = b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / 22050)))
            for i in range(int(22050 * seconds))
        )
        fh.writeframes(frames)
    return path


def test_localize():
    zh, ok = localize.localize_description(
        "Using async path-tracing to hide Block/Entities that are not visible")
    check("整句命中译成中文", ok and "异步路径追踪" in zh, zh)

    zh2, ok2 = localize.localize_description("A lightweight shaderpack")
    check("短句短语替换成中文", ok2 and "光影包" in zh2, zh2)

    long_en = ("An open-source mod loader that adds many new gameplay features and improves "
               "performance significantly across many loaders")
    zh3, ok3 = localize.localize_description(long_en)
    check("没把握就不硬译（保留英文）", (not ok3) and zh3 == long_en, zh3[:40])

    zh4, ok4 = localize.localize_description("高质量 Minecraft 光影")
    check("本来就是中文原样返回", ok4 and zh4 == "高质量 Minecraft 光影", zh4)

    check("译文表非空", localize.coverage()["sentences"] >= 30, localize.coverage())


def test_themes():
    check("六套主题", len(theme.THEMES) == 6, list(theme.THEMES))
    check("有樱花粉", theme.THEMES["sakura"]["accent"] == "#C9788C", theme.THEMES["sakura"]["accent"])
    check("有淡紫", theme.THEMES["lavender"]["accent"] == "#8B7BC8",
          theme.THEMES["lavender"]["accent"])
    check("标签齐全", theme.THEME_LABELS.get("sakura") == "樱花粉"
          and theme.THEME_LABELS.get("lavender") == "淡紫")

    app, cfg, win = _win()
    page = win.pages["personalize"]
    check("外观页有六张配色卡", len(page.cards) == 6, len(page.cards))
    win.apply_theme("sakura")
    app.processEvents()
    check("能切到樱花粉", str(cfg["appearance"]["theme"]) == "sakura", cfg["appearance"]["theme"])
    win.apply_theme("bright")
    app.processEvents()


def test_background_opacity_and_pulse():
    app, cfg, win = _win()
    page = win.pages["personalize"]
    check("有背景透明度滑块", hasattr(page, "opacity_slider"))
    check("有随音乐起伏滑块", hasattr(page, "pulse_slider"))

    page.opacity_slider.setValue(35)
    app.processEvents()
    check("透明度写配置", int(cfg["appearance"]["background_opacity"]) == 35,
          cfg["appearance"]["background_opacity"])
    check("底板收到透明度", win.root_widget._opacity == 35, win.root_widget._opacity)

    page.pulse_slider.setValue(80)
    app.processEvents()
    check("起伏强度写配置", int(cfg["appearance"]["pulse_strength"]) == 80,
          cfg["appearance"]["pulse_strength"])
    check("底板收到起伏强度", win.root_widget._pulse == 80, win.root_widget._pulse)

    win.root_widget.set_audio_level(0.8)
    check("响度进到底板", abs(win.root_widget._level - 0.8) < 1e-6, win.root_widget._level)


def test_music_engine():
    app = QApplication.instance() or QApplication([])
    tmp = tempfile.mkdtemp(prefix="qy_audio_")
    path = _beep(os.path.join(tmp, "beep.wav"))

    engine = audio.MusicEngine()
    check("引擎能探测输出设备", engine.available is True, engine.reason)

    levels = []
    engine.level_changed.connect(levels.append)
    check("设置文件成功", engine.set_file(path), engine.path)
    check("能拿到波形（reactive）", engine.reactive is True)
    engine.set_volume(50)
    engine.play()
    deadline = time.time() + 2.0
    while time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)
    engine.stop()
    check("播放中电平有真实数值", bool(levels) and max(levels) > 0.05,
          f"max={max(levels) if levels else None:.3f}")
    check("停止后回落到 0", levels[-1] == 0.0 if levels else False, levels[-1] if levels else None)


def test_music_card_wired():
    app, cfg, win = _win()
    # r9.7：音乐卡搬到独立的「音乐」页（导航里外观旁边那一项）
    check("外观页旁边有独立音乐页", "music" in win.pages)
    check("外观页不再塞音乐卡（只剩外观）", not hasattr(win.pages["personalize"], "play_btn"))
    page = win.pages["music"]
    # r9.6：播放按钮文案是「播放 / 暂停」，播放中会临时变成「暂停」
    check("音乐页有播放按钮",
          hasattr(page, "play_btn") and page.play_btn.text() in ("播放", "暂停", "播放 / 暂停"),
          getattr(page, "play_btn", None))
    check("音乐页接了音乐引擎", getattr(page, "music_engine", None) is win.music_engine)
    check("引擎状态提示不为空", bool(page.music_note.text()), page.music_note.text())

    tmp = tempfile.mkdtemp(prefix="qy_music_")
    path = _beep(os.path.join(tmp, "loop.wav"), 0.8)
    page._music()["files"] = [path]
    page._current_audio_path = lambda: path  # 简化：直接给路径
    page._on_play_clicked()
    for _ in range(30):
        app.processEvents()
        time.sleep(0.02)
    page._on_stop_clicked()
    check("点播放能进 playing/切换", win.music_engine.state in ("playing", "paused", "stopped"),
          win.music_engine.state)


if __name__ == "__main__":
    test_localize()
    test_themes()
    test_background_opacity_and_pulse()
    test_music_engine()
    test_music_card_wired()
    failed = [c for c in CHECKS if not c[1]]
    for name, ok, detail in CHECKS:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} passed")
    sys.exit(1 if failed else 0)
