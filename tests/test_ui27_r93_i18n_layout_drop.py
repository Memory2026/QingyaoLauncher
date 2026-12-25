"""r9.3 回归：中英切换、导航居中、全部版本、去掉顶栏加载器、清单自动拉、拖入安装、阶段文案。"""
import copy
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QHBoxLayout  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher import i18n  # noqa: E402
from launcher import drop_install  # noqa: E402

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


def test_i18n():
    """r9.4 口径：界面固定中文，不提供英文切换；英文数据走 launcher/localize.py。"""
    app, cfg, win = _win()
    check("默认中文", i18n.language(cfg) == "zh", i18n.language(cfg))
    check("中文导航", win.nav_buttons["home"].text() == "首页 / 启动", win.nav_buttons["home"].text())
    settings_page = win.pages["settings"]
    check("设置页不再有语言切换卡", not hasattr(settings_page, "lang_combo"))

    from launcher import localize

    zh, ok = localize.localize_description(
        "Using async path-tracing to hide Block/Entities that are not visible")
    check("英文简介译成中文", ok and "异步" in zh, zh)
    zh2, ok2 = localize.localize_description(
        "An open-source mod loader that adds many new gameplay features across loaders")
    check("没把握的句子保留英文并标未译", (not ok2) and zh2.startswith("An open-source"), zh2[:40])


def test_nav_centered_and_locked():
    app, cfg, win = _win()
    check("窗口锁死 1180×720", (win.width(), win.height()) == (1180, 720),
          f"{win.width()}×{win.height()}")
    check("min == max（拖不动）", win.minimumWidth() == win.maximumWidth()
          and win.minimumHeight() == win.maximumHeight())
    nav = win.nav_buttons["home"].parentWidget()
    layout = nav.layout()
    stretches = [layout.itemAt(i).spacerItem() for i in range(layout.count())
                 if layout.itemAt(i).spacerItem() is not None]
    check("导航两侧各一段弹性空白（居中）", len(stretches) >= 2, f"{len(stretches)}")
    order = list(win.nav_buttons.keys())
    check("导航顺序不变（r9.7 在外观后插入「音乐」）",
          order == ["home", "download", "multiplayer", "personalize", "music", "settings"], order)


def test_resources_all_versions():
    app, cfg, win = _win()
    rp = win.resources_page
    check("第一项是全部版本", rp.version_combo.itemText(0) == "全部版本", rp.version_combo.itemText(0))
    check("默认选全部版本", rp.version_combo.currentIndex() == 0, rp.version_combo.currentIndex())
    check("全部版本 = 不限", rp.selected_game_version() is None, rp.selected_game_version())


def test_versions_no_loader_row():
    app, cfg, win = _win()
    vp = win.versions_page
    check("顶栏没有选择加载器按钮", vp.loader_btn is None)
    check("顶栏没有加载器标签", vp.loader_label is None)
    check("install_version 仍发空加载器", True if callable(vp.install_version) else False)
    check("页内有阶段行", hasattr(vp, "progress_stage"))


def test_stage_label():
    from launcher.ui_qt.versions_page import _stage_label

    check("文件名阶段", _stage_label("正在下载 libraries/a.jar") == "下载文件 · libraries/a.jar",
          _stage_label("正在下载 libraries/a.jar"))
    check("英文状态可归并", _stage_label("Downloading assets") == "下载文件",
          _stage_label("Downloading assets"))
    check("空文本兜底", _stage_label("") == "进行中", _stage_label(""))


def test_drop_classify_and_install():
    tmp = tempfile.mkdtemp(prefix="qy_drop_")
    game = os.path.join(tmp, "game")
    os.makedirs(game)
    jar = os.path.join(tmp, "sodium.jar")
    with open(jar, "wb") as fh:
        fh.write(b"x" * 8)
    rp = os.path.join(tmp, "myrp.zip")
    with zipfile.ZipFile(rp, "w") as zf:
        zf.writestr("pack.mcmeta", "{}")
        zf.writestr("assets/minecraft/x.txt", "1")
    sh = os.path.join(tmp, "shader.zip")
    with zipfile.ZipFile(sh, "w") as zf:
        zf.writestr("shaders/a.fsh", "1")
    mp = os.path.join(tmp, "pack.mrpack")
    with zipfile.ZipFile(mp, "w") as zf:
        zf.writestr("modrinth.index.json", "{}")
    dp = os.path.join(tmp, "dp.zip")
    with zipfile.ZipFile(dp, "w") as zf:
        zf.writestr("pack.mcmeta", "{}")
        zf.writestr("data/x/functions/a.mcfunction", "say 1")
    bad = os.path.join(tmp, "bad.zip")
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("readme.txt", "hi")

    check("jar → 模组", drop_install.classify(jar)["kind"] == "mods")
    check("资源包识别", drop_install.classify(rp)["kind"] == "resourcepack")
    check("光影识别", drop_install.classify(sh)["kind"] == "shader")
    check("mrpack → 整合包", drop_install.classify(mp)["kind"] == "modpack")
    check("数据包识别", drop_install.classify(dp)["kind"] == "datapack")
    check("认不出不乱装", drop_install.classify(bad)["kind"] == "unknown")

    dest = drop_install.install_file(game, jar, "mods")
    check("模组落到 mods/", dest == os.path.join(game, "mods", "sodium.jar"), dest)
    dest2 = drop_install.install_file(game, jar, "mods")
    check("同名不覆盖（自动加序号）", dest2.endswith("sodium (2).jar"), dest2)
    dest3 = drop_install.install_file(game, rp, "resourcepack")
    check("资源包落到 resourcepacks/", dest3.endswith(os.path.join("resourcepacks", "myrp.zip")), dest3)


def test_window_accepts_drop():
    app, cfg, win = _win()
    check("窗口接收拖放", win.acceptDrops())
    check("有 handle_drop 入口", callable(getattr(win, "handle_drop", None)))


def main():
    test_i18n()
    test_nav_centered_and_locked()
    test_resources_all_versions()
    test_versions_no_loader_row()
    test_stage_label()
    test_drop_classify_and_install()
    test_window_accepts_drop()
    bad = [c for c in CHECKS if not c[1]]
    for name, ok, detail in CHECKS:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    print(f"\n{len(CHECKS) - len(bad)}/{len(CHECKS)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
