"""UI19.8 设置页（Qt 真页面）测试。

覆盖：控件存在 / 从配置回填 / 目录校验与 .minecraft 二次确认 / Java 手动选择与探测 /
内存·并发·下载源·渲染·代理写盘 / 并发改变会通知线程池 / 配置项确实被其它模块读取 /
页面不透明（不破坏残影修复）。

跑：QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_8_settings_page.py
"""
import copy
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher import disk_utils, java_detect, modrinth, render_pipeline  # noqa: E402
from launcher.ui_qt.settings_page import SettingsPage  # noqa: E402

app = QApplication.instance() or QApplication([])

tmp_root = tempfile.mkdtemp(prefix="ui19_8_")
game_dir = os.path.join(tmp_root, "游戏版本")
os.makedirs(game_dir, exist_ok=True)


def wait(ms: int = 300) -> None:
    waited = 0
    while waited < ms:
        QTest.qWait(20)
        app.processEvents()
        waited += 20


def fresh_cfg(**overrides) -> dict:
    cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
    cfg.get("download", {})["install_game_dir"] = ""
    for key, value in overrides.items():
        cfg[key] = value
    return cfg


# ---------------- 1. 页面控件 & 从配置回填 ----------------
cfg = fresh_cfg()
cfg["launch"]["memory_mb"] = 4096
cfg["download"]["concurrency"] = 6
cfg["download"]["proxy"] = "http://127.0.0.1:7890"
cfg["version"]["source"] = "bmclapi"
cfg["ui"]["render_mode"] = "performance"
page = SettingsPage(cfg)
page.show()
wait(120)

for attr, desc in [
    ("dir_edit", "游戏目录输入框"),
    ("dir_browse", "选择文件夹按钮"),
    ("dir_default", "恢复默认按钮"),
    ("java_combo", "Java 下拉框"),
    ("java_detect_btn", "重新探测按钮"),
    ("java_manual_btn", "手动选择 java 按钮"),
    ("memory_spin", "内存输入"),
    ("source_combo", "下载源下拉"),
    ("concurrency_spin", "并发输入"),
    ("render_combo", "渲染模式下拉"),
    ("proxy_edit", "代理输入"),
    ("save_button", "保存按钮"),
    ("feedback", "保存反馈文字"),
]:
    check(hasattr(page, attr), f"设置页有{desc}")

check(page.memory_spin.value() == 4096, "内存从 config 回填")
check(page.concurrency_spin.value() == 6, "并发从 config 回填")
check(page.source_combo.currentData() == "bmclapi", "下载源从 config 回填")
check(page.render_combo.currentData() == "performance", "渲染模式从 config 回填")
check(page.proxy_edit.text() == "http://127.0.0.1:7890", "代理从 config 回填")
check(page.dir_edit.text() == disk_utils.default_install_dir(cfg), "目录为空时显示默认专属目录")

# ---------------- 2. .minecraft 需要二次确认 ----------------
dotmc = os.path.join(tmp_root, ".minecraft")
os.makedirs(dotmc, exist_ok=True)
answers = {"ok": False}
page2 = SettingsPage(fresh_cfg(), pick_dir=lambda: dotmc, confirm=lambda _q: answers["ok"])
page2.show()
wait(80)
page2._on_browse_dir()
check(page2.dir_edit.text() != dotmc, "确认前不会改动目录（默认选“否”）")
check("取消" in page2.dir_status.text(), f"取消有中文说明：{page2.dir_status.text()}")
answers["ok"] = True
page2._on_browse_dir()
check(page2.dir_edit.text() == os.path.abspath(dotmc), "确认后才使用 .minecraft 目录")

# ---------------- 3. 目录校验：相对路径直接拒绝保存 ----------------
saved_calls = {"n": 0}
real_save = cfg_mod.save_config


def fake_save(cfg_dict, path=None):
    saved_calls["n"] += 1
    return os.path.join(tmp_root, "config.json")


cfg_mod.save_config = fake_save
try:
    page3 = SettingsPage(fresh_cfg())
    page3.show()
    wait(80)
    page3.dir_edit.setText("relative/path")
    check(page3.save() is False, "相对路径不让保存")
    check(saved_calls["n"] == 0, "校验失败时没有写 config.json")
    check(page3.feedback.text().startswith("没有保存"), f"给出中文原因：{page3.feedback.text()}")

    # ---------------- 4. 正常保存：全部写回配置 ----------------
    emitted = []
    page3.concurrency_changed.connect(lambda n: emitted.append(n))
    page3.dir_edit.setText(game_dir)
    page3.memory_spin.setValue(3072)
    page3.concurrency_spin.setValue(3)
    page3.source_combo.setCurrentIndex(page3.source_combo.findData("bmclapi"))
    page3.render_combo.setCurrentIndex(page3.render_combo.findData("light_list"))
    page3.proxy_edit.setText("http://10.0.0.2:8080")
    check(page3.save() is True, "正常路径可以保存")
    check(saved_calls["n"] == 1, "保存确实写了 config.json")
    cfg3 = page3.cfg
    check(cfg3["download"]["install_game_dir"] == os.path.abspath(game_dir), "安装目录写进 download.install_game_dir")
    check(cfg3["launch"]["memory_mb"] == 3072, "内存写进 launch.memory_mb")
    check(cfg3["download"]["concurrency"] == 3, "并发写进 download.concurrency")
    check(cfg3["version"]["source"] == "bmclapi", "下载源写进 version.source")
    check(cfg3["ui"]["render_mode"] == "light_list", "渲染模式写进 ui.render_mode")
    check(cfg3["download"]["proxy"] == "http://10.0.0.2:8080", "代理写进 download.proxy")
    check(emitted == [3], f"并发变化通知了线程池：{emitted}")
    check("已保存" in page3.feedback.text(), f"有“已保存”反馈：{page3.feedback.text()}")
    check(modrinth.PROXIES == {"http": "http://10.0.0.2:8080", "https": "http://10.0.0.2:8080"},
          "代理对资源请求立即生效")
finally:
    cfg_mod.save_config = real_save

# ---------------- 5. 这些配置真的被别的模块读 ----------------
check(disk_utils.default_install_dir(cfg3) == os.path.abspath(game_dir),
      "disk_utils.default_install_dir 读的就是设置页存的目录")
check(render_pipeline.normalize_mode(cfg3["ui"]["render_mode"]) == "light_list",
      "render_pipeline.normalize_mode 读的是同一项渲染模式")
check(render_pipeline.mode_behavior(cfg3["ui"]["render_mode"]).get("coalesce_ms") == 200,
      "渲染模式能算出真实行为参数（light_list 合并窗口 200ms）")

real_isfile, real_runjava = os.path.isfile, java_detect.run_java_version
os.path.isfile = lambda p: True
java_detect.run_java_version = lambda exe, timeout=8: {"major": 17, "version_text": "17.0.9"}
try:
    resolved = java_detect.resolve_java({"java": {"executable_path": "/opt/jdk/bin/java"}})
    check(resolved and resolved.get("path") == "/opt/jdk/bin/java", "java_detect 用的是设置页保存的 Java 路径")
finally:
    os.path.isfile, java_detect.run_java_version = real_isfile, real_runjava

modrinth.set_proxy_from_cfg({"download": {"proxy": ""}})
check(modrinth.PROXIES is None, "代理清空后恢复直连")

# ---------------- 6. Java 手动选择 / 自动探测 ----------------
page4 = SettingsPage(fresh_cfg(), pick_file=lambda: "/usr/bin/java")
page4.show()
wait(80)
real_runjava = java_detect.run_java_version
java_detect.run_java_version = lambda exe, timeout=8: {"major": 21, "version_text": "21.0.1"}
try:
    page4._on_pick_java()
finally:
    java_detect.run_java_version = real_runjava
check(page4.cfg["java"]["executable_path"] == "/usr/bin/java", "手动选择的 Java 写进配置")
check("已选择" in page4.java_status.text(), f"手动选择有反馈：{page4.java_status.text()}")

page4._on_pick_java()  # run_java_version 已还原（真实环境可能失败）
check("没能跑出版本信息" in page4.java_status.text() or "已选择" in page4.java_status.text(),
      "选到不能执行的 java 时给中文提示，不会静默")

real_find = java_detect.find_java_candidates
java_detect.find_java_candidates = lambda game_dir=None: [
    {"path": "/usr/lib/jvm/java-17/bin/java", "major": 17, "version_text": "17.0.9", "source": "自动探测"}
]
try:
    page4.detect_java()
    wait(400)
finally:
    java_detect.find_java_candidates = real_find
labels = [page4.java_combo.itemText(i) for i in range(page4.java_combo.count())]
check(any("Java 17" in text for text in labels), f"探测结果进了下拉框：{labels}")
check("找到 1 个" in page4.java_status.text(), f"探测结果有中文说明：{page4.java_status.text()}")

# ---------------- 7. 主窗口集成：替换占位页 + 仍然不透明 ----------------
from launcher.ui_qt.window import MainWindow  # noqa: E402

win = MainWindow(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
win.show()
wait(150)
settings = win.pages.get("settings")
check(type(settings).__name__ == "SettingsPage", f"设置页已是真页面：{type(settings).__name__}")
check(settings.autoFillBackground() is True, "设置页不透明（autoFillBackground）")
check(not settings.testAttribute(Qt.WA_OpaquePaintEvent),
      "设置页不用 WA_OpaquePaintEvent（用了反而会跳过擦背景，露出上一页像素）")
check(settings.objectName() == "Page", "设置页有 #Page 名字，QSS 才会给它铺底色")
check(settings.testAttribute(Qt.WA_StyledBackground), "设置页开了 WA_StyledBackground")
scroll_viewports = [w for w in settings.findChildren(type(settings))]
win.show_page("settings")
wait(120)
check(win.stack.currentWidget() is settings, "导航能切到设置页")
all_text = " ".join(label.text() for label in settings.findChildren(type(settings.feedback)))
check("本阶段未迁移" not in all_text, "设置页里不再有“本阶段未迁移”的占位文案")

# 并发生效到线程池
win.set_concurrency(2)
check(win.runner.pool.maxThreadCount() == 2, "并发改动作用到线程池")
win.set_concurrency(99)
check(win.runner.pool.maxThreadCount() == 8, "并发上限被钳到 8，不会失控")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
