"""r8.9 安装选项自测：点「安装」先选加载器 → 再确认安装目录（默认已填）。

全部离线跑，只验界面状态与主控接线：
1. 弹窗默认加载器是「原版」（空串），不继承上次残留的加载器；
2. 目录框预填默认安装目录，恢复默认可一键回到默认值；
3. 切换加载器后预览文案变成 versions/<版本>（<加载器>）；
4. 主控 _on_install：弹窗确定 → 用弹窗里的加载器和目录；取消 → 不建安装任务、不改 cfg；
5. 装完之后选中的目录写回 cfg.download.install_game_dir，下次默认带上。
"""
from __future__ import annotations

import copy
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

app = QApplication.instance() or QApplication([])

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt import versions_page as vp  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

PASS = 0
FAIL = 0


def check(condition: bool, message: str) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


def pump(limit: int = 20) -> None:
    for _ in range(limit):
        app.processEvents()
        time.sleep(0.01)


DEFAULT_DIR = r"D:\Qingyao\游戏版本"

# ---------------- 1. 对话框本身 ----------------
dlg = vp.InstallOptionsDialog("26.4.1", "", DEFAULT_DIR, DEFAULT_DIR)
pump(6)
check(dlg.loader_id is None, f"打开时还没选加载器（实际 {dlg.loader_id!r}）")
check(not any(b.isChecked() for b in dlg.loader_buttons.values()), "五个加载器按钮都没被预选")
check(not dlg.ok_button.isEnabled(), "没选加载器时「开始安装」不可点")
check(dlg.dir_edit.text() == DEFAULT_DIR, f"目录框预填默认目录：{dlg.dir_edit.text()}")
check("versions" in dlg.preview_label.text() and "26.4.1" in dlg.preview_label.text(),
      f"预览显示落点：{dlg.preview_label.text()}")

dlg._pick_loader("")   # 新手点「原版」也算选过了，才解锁开始安装
check(dlg.ok_button.isEnabled(), "点了「原版」后「开始安装」解锁")
dlg._pick_loader("fabric")
dlg._refresh_preview()
check(dlg.loader_id == "fabric" and "Fabric" in dlg.preview_label.text(),
      f"切到 Fabric 后预览带上加载器：{dlg.preview_label.text()}")
check(not dlg.loader_buttons[""].isChecked(), "切换后原版按钮取消选中")

dlg.dir_edit.setText(r"D:\别的目录")
check(r"D:\别的目录" in dlg.preview_label.text(), "改目录后预览跟着变")
dlg.dir_edit.setText(DEFAULT_DIR)
check(dlg.preview_label.text().count("默认目录是") == 0, "填回默认目录不再提示默认值")

dlg._on_accept()
check(dlg.result() == QDialog.Accepted and dlg.game_dir == DEFAULT_DIR,
      f"确定后拿到目录（{dlg.game_dir}）")

empty = vp.InstallOptionsDialog("26.4.1", "", DEFAULT_DIR, DEFAULT_DIR)
empty.dir_edit.setText("")
check(empty.preview_label.text() == "还没填安装目录。", "清空目录给出明确提示")

# ---------------- 2. 主控接线 ----------------
cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg.setdefault("instances", [{}])
cfg["instances"][0]["game_dir"] = DEFAULT_DIR
cfg.setdefault("launch", {})["loader"] = "quilt"  # 故意留一个旧加载器，弹窗必须仍默认原版
win = MainWindow(cfg)
win.resize(1200, 760)
win.show()
pump(10)

calls: list[tuple] = []
started: list[tuple] = []          # 拦掉真实下载：只记录主控传下来的参数
win.download_center.start_install = lambda vid, lid, gdir: (started.append((vid, lid, gdir)) or "dl-stub")
origin_exec = vp.InstallOptionsDialog.exec


def fake_accept(self):
    calls.append(("exec", self.loader_id, self.dir_edit.text()))
    self._pick_loader("forge")
    self.dir_edit.setText(r"D:\Qingyao\实机目录")
    self._on_accept()
    return self.result()


vp.InstallOptionsDialog.exec = fake_accept
win._on_install("26.4.1", "quilt")
pump(10)
check(calls and calls[0][1] is None,
      f"弹窗打开时没预选加载器、也不继承 quilt（实际 {calls}）")
check(win.cfg["launch"].get("loader") == "forge", f"按弹窗选中的加载器写回 cfg：{win.cfg['launch'].get('loader')}")
check(win.cfg["download"].get("install_game_dir") == r"D:\Qingyao\实机目录",
      f"选中目录写回 cfg：{win.cfg.get('download', {}).get('install_game_dir')}")
check(started and started[-1] == ("26.4.1", "forge", r"D:\Qingyao\实机目录"),
      f"确定后按「版本 + 弹窗加载器 + 弹窗目录」发起安装：{started}")


def fake_cancel(self):
    self.reject()
    return self.result()


vp.InstallOptionsDialog.exec = fake_cancel
before_tasks = len(started)
before_version = win.cfg.get("launch", {}).get("version")
win._on_install("26.4", "forge")
pump(6)
check(len(started) == before_tasks, "取消弹窗不发起安装")
check(win.cfg.get("launch", {}).get("version") == before_version, "取消弹窗不改 launch.version")

# ---------------- 3. 版本页发请求不再自带加载器 ----------------
captured: list[tuple] = []
win.versions_page.install_requested.connect(lambda vid, lid: captured.append((vid, lid)))
win.versions_page.cfg.setdefault("launch", {})["loader"] = "fabric"
win.versions_page.install_version("26.4")
check(captured and captured[-1] == ("26.4", ""),
      f"版本页发 install_requested 时加载器为空串（实际 {captured}）")

vp.InstallOptionsDialog.exec = origin_exec
win.close()

print()
if FAIL:
    print(f"r8.9 安装选项测试失败：{FAIL} 项（PASS={PASS}）")
    sys.exit(1)
print(f"UI24_r89_INSTALL_OPTIONS_ALL_PASSED  PASS={PASS} FAIL=0")
