"""真窗口截图（不是离屏渲染）：在 Xvfb 上用 xcb 平台真实开窗，再用 ImageMagick 抓 X 画面。

用法（必须在 xvfb-run 里跑，且屏幕尺寸与窗口一致，抓 root 就等于抓窗口）：

    LD_LIBRARY_PATH=/tmp/xcblibs/usr/lib/x86_64-linux-gnu \
    xvfb-run -a -s "-screen 0 1180x720x24" python3 tools/shot_real.py --out screenshots-ui19

产出：
* ``real_home.png`` / ``real_appearance.png``：X 服务器上真实窗口的像素
* ``real_pixels.json``：若干控件在窗口里的坐标（给像素断言用）
* ``real_button_zoom.png``：主按钮区域 4 倍最近邻放大（给人看“是不是纯色”）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def grab(path: str) -> bool:
    """抓整个 X 画面（窗口与屏幕同尺寸，等于抓窗口）。"""
    try:
        subprocess.run(["import", "-window", "root", path], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        return os.path.isfile(path)
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] 抓图失败：{type(exc).__name__}: {exc}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="screenshots-ui19")
    args = parser.parse_args()
    out_dir = args.out if os.path.isabs(args.out) else os.path.join(ROOT, args.out)
    os.makedirs(out_dir, exist_ok=True)

    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from launcher import config as cfg_mod
    from launcher.ui_qt.window import MainWindow

    cfg = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
    cfg.setdefault("auth", {})["offline_username"] = "修竹泽"
    cfg.setdefault("appearance", {})["theme"] = "bright"

    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow(cfg=cfg)
    win.resize(1180, 720)
    win.move(0, 0)
    win.show()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.03)
    time.sleep(0.4)
    app.processEvents()

    print("platform =", app.platformName())

    def rect(widget) -> list[int]:
        point = widget.mapTo(win, QPoint(0, 0))
        return [int(point.x()), int(point.y()), int(widget.width()), int(widget.height())]

    home = win.home_page
    pixels = {
        "window": [0, 0, win.width(), win.height()],
        "launch_btn": rect(home.launch_btn),
        "stop_btn": rect(home.stop_btn),
        "foot_version": rect(home.foot_version),
        "hero_sub": rect(home.hero_sub),
        "log_view": rect(home.log_view),
        "dock_btn": rect(win.dock_btn),
    }

    home_png = os.path.join(out_dir, "real_home.png")
    ok_home = grab(home_png)

    win.show_page("personalize")
    for _ in range(12):
        app.processEvents()
        time.sleep(0.03)
    time.sleep(0.3)
    app.processEvents()
    appearance_png = os.path.join(out_dir, "real_appearance.png")
    ok_appearance = grab(appearance_png)

    with open(os.path.join(out_dir, "real_pixels.json"), "w", encoding="utf-8") as fh:
        json.dump(pixels, fh, ensure_ascii=False, indent=2)

    # 按钮放大图：从真截图裁一块，最近邻放大 4 倍（不改颜色，只放大）
    if ok_home:
        try:
            from PIL import Image

            img = Image.open(home_png)
            x, y, w, h = pixels["launch_btn"]
            pad = 8
            # 多留 64px，把按钮下面那行次要文字（版本：未选择）也框进来，一起看是不是实色
            box = (max(0, x - pad), max(0, y - pad),
                   min(img.width, x + w + pad), min(img.height, y + h + pad + 64))
            crop = img.crop(box)
            crop.resize((crop.width * 4, crop.height * 4), Image.NEAREST).save(
                os.path.join(out_dir, "real_button_zoom.png"))
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] 放大图生成失败：{exc}")

    win.close()
    print("home:", ok_home, home_png)
    print("appearance:", ok_appearance, appearance_png)
    return 0 if (ok_home and ok_appearance) else 1


if __name__ == "__main__":
    raise SystemExit(main())
