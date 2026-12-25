"""生成界面截图（离屏渲染），用于改前/改后对比。

用法：
    QT_QPA_PLATFORM=offscreen python3 tools/shot_ui.py <输出目录> <前缀>
例如：
    QT_QPA_PLATFORM=offscreen python3 tools/shot_ui.py screenshots-ui19 before
"""
from __future__ import annotations

import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402


def pump(app, ms: int = 400) -> None:
    waited = 0
    while waited < ms:
        QTest.qWait(20)
        app.processEvents()
        waited += 20


def main() -> int:
    out_dir = os.path.join(ROOT, sys.argv[1] if len(sys.argv) > 1 else "screenshots-ui19")
    prefix = sys.argv[2] if len(sys.argv) > 2 else "shot"
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication.instance() or QApplication([])
    cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
    cfg.setdefault("auth", {})["offline_username"] = "修竹泽"
    cfg.setdefault("appearance", {})["theme"] = os.environ.get("SHOT_THEME", "bright")
    win = MainWindow(cfg)
    win.resize(1180, 720)
    win.show()

    for page in ("home", "settings", "personalize"):
        win.show_page(page)
        pump(app, 300)
        win.repaint()
        app.processEvents()
        pump(app, 200)
        # offscreen 平台的 grab() 会读到未绘制的后备存储（黑块/彩条）；
        # render() 是真的走一遍绘制流程，和实机看到的一致。
        canvas = QPixmap(win.size())
        canvas.fill(QColor("#000000"))
        win.render(canvas)
        path = os.path.join(out_dir, f"{prefix}_qt_{page}.png")
        win.grab().save(path)
        print("saved", os.path.relpath(path, ROOT))
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
