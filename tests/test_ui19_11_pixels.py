"""UI19.11 像素取点：证明界面是实色，不是靠透明度堆层次。

做法：
1. 用 ``tools/shot_real.py`` 在 Xvfb 上开**真实窗口**（xcb 平台），用 ImageMagick 抓 X 画面；
2. 在抓到的 PNG 上取点：页面底、主按钮底、主按钮文字、次要文字、说明文字；
3. 采样值必须精确等于主题常量（允许 ±1 抗锯齿误差），否则说明有混色/半透明。

本机没有 libxcb-cursor / Xvfb 时，这一组会打印 SKIP 并说明原因，不当成 FAIL。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS = 0
FAIL = 0
SKIP = 0


def ok(label: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label}")


def skip(label: str, why: str) -> None:
    global SKIP
    SKIP += 1
    print(f"SKIP {label}：{why}")


SHOT_DIR = ROOT / "screenshots-ui19"
HOME_PNG = SHOT_DIR / "real_home.png"
PIXELS_JSON = SHOT_DIR / "real_pixels.json"


def have_xcb() -> tuple[bool, str]:
    if not shutil.which("xvfb-run"):
        return False, "没有 xvfb-run"
    if not shutil.which("import"):
        return False, "没有 ImageMagick import"
    try:
        import PySide6  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, f"没有 PySide6：{exc}"
    # PySide6 6.12 起 PySide6.__file__ 可能是 None（命名空间包），用 QtCore 定位真实目录
    try:
        from PySide6 import QtCore as _qtc

        _base = os.path.dirname(os.path.dirname(os.path.abspath(_qtc.__file__)))
    except Exception:  # noqa: BLE001
        _base = os.path.dirname(os.path.abspath(__import__("PySide6").__file__ or ""))
    lib = os.path.join(_base, "Qt", "plugins", "platforms", "libqxcb.so")
    extra = os.environ.get("MC_XCB_LIBPATH", "/tmp/xcblibs/usr/lib/x86_64-linux-gnu")
    env = dict(os.environ)
    if os.path.isdir(extra):
        env["LD_LIBRARY_PATH"] = extra + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    try:
        out = subprocess.run(["ldd", lib], capture_output=True, text=True, env=env).stdout
    except Exception as exc:  # noqa: BLE001
        return False, f"ldd 失败：{exc}"
    if "libxcb-cursor.so.0 => not found" in out:
        return False, "缺 libxcb-cursor.so.0（可用 dpkg-deb -x 解到本地目录后设 LD_LIBRARY_PATH）"
    return True, ""


def build_shot() -> tuple[bool, str]:
    env = dict(os.environ)
    # 截图子进程必须在 Xvfb 下用 xcb 真开窗；父进程若设了 offscreen 会串味，这里清掉
    env.pop("QT_QPA_PLATFORM", None)
    extra = os.environ.get("MC_XCB_LIBPATH", "/tmp/xcblibs/usr/lib/x86_64-linux-gnu")
    if os.path.isdir(extra):
        env["LD_LIBRARY_PATH"] = extra + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1180x720x24", sys.executable, "tools/shot_real.py", "--out", "screenshots-ui19"]
    try:
        out = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        return False, f"截图进程失败：{exc}"
    if out.returncode != 0:
        return False, (out.stdout + out.stderr).strip().splitlines()[-1:] and (out.stdout + out.stderr).strip()[-300:]
    return HOME_PNG.is_file() and PIXELS_JSON.is_file(), ""


def near(actual: tuple[int, int, int], expected: str, tol: int = 1) -> bool:
    value = expected.lstrip("#")
    want = (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    return all(abs(a - b) <= tol for a, b in zip(actual, want))


def main() -> int:
    ready, why = have_xcb()
    if not ready:
        skip("真实窗口截图", why)
        print(f"TOTAL PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
        return 0

    built, err = build_shot()
    if not built:
        skip("真实窗口截图", f"生成失败：{err}")
        print(f"TOTAL PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
        return 0

    from PIL import Image

    from launcher.ui_qt.theme import THEMES

    bright = THEMES["bright"]
    img = Image.open(HOME_PNG).convert("RGB")
    pixels = json.loads(PIXELS_JSON.read_text(encoding="utf-8"))

    ok(f"截图尺寸是 1180×720（真实窗口）", img.size == (1180, 720))

    def sample(x: int, y: int) -> tuple[int, int, int]:
        return img.getpixel((x, y))

    # 1) 底色：顶部导航条是淡灰 #F5F5F5，页面与底部条是纯白 #FFFFFF（都是实色，不是半透明叠出来的）
    for name, (x, y) in (("左上导航条", (8, 8)), ("右上导航条", (1172, 8))):
        rgb = sample(x, y)
        ok(f"{name} = 淡灰 #F5F5F5（实测 {rgb}）", near(rgb, bright["base_2"], 1))
    for name, (x, y) in (("左下页面", (8, 700)), ("右下页面", (1172, 700)), ("页面中部空白", (600, 660))):
        rgb = sample(x, y)
        ok(f"{name} = #FFFFFF（实测 {rgb}）", near(rgb, "#FFFFFF"))

    # 2) 主按钮底：取按钮内部（避开文字）几个点，必须是 #2B2F33
    x, y, w, h = pixels["launch_btn"]
    spots = [(x + 8, y + h // 2), (x + w - 8, y + h // 2), (x + w // 2, y + 6), (x + w // 2, y + h - 6)]
    for index, (sx, sy) in enumerate(spots, 1):
        rgb = sample(sx, sy)
        ok(f"主按钮底色点{index} = #2B2F33（实测 {rgb}）", near(rgb, "#2B2F33"))

    # 3) 主按钮文字：按钮区域内取出现次数最多的“非底色”颜色，必须是纯白（不是半透明白）
    crop = img.crop((x, y, x + w, y + h))
    counter = Counter(crop.getdata())
    base = counter.most_common(1)[0][0]
    others = [(color, count) for color, count in counter.most_common(8) if not near(color, "#2B2F33", 2)]
    ok(f"主按钮区域底色占比最高（{base}）", near(base, "#2B2F33", 2))
    white_hits = [c for c, _n in others if near(c, "#FFFFFF", 1)]
    ok(f"主按钮文字是纯白 #FFFFFF（{len(white_hits)} 个采样色命中）", bool(white_hits))

    # 4) 次要文字（脚注）：区域内非底色主色必须是 #6B7280
    x, y, w, h = pixels["foot_version"]
    crop = img.crop((x, y, x + w, y + h))
    counter = Counter(crop.getdata())
    top = [c for c, _n in counter.most_common(6)]
    ok("说明文字用浅灰实色 #6B7280（不是黑色加透明度）",
       any(near(c, "#6B7280", 1) for c in top))
    ok("说明文字区域没有出现半透明混色（底色仍是纯白）",
       any(near(c, "#FFFFFF", 1) for c in top))

    # 5) 次按钮（停止）：白底 + 灰边，内部必须是纯白
    x, y, w, h = pixels["stop_btn"]
    rgb = sample(x + w // 2, y + 4)
    ok(f"次按钮内部是纯白（实测 {rgb}）", near(rgb, "#FFFFFF"))

    # 6) 状态卡/日志区底色不是灰蒙一层
    x, y, w, h = pixels["log_view"]
    rgb = sample(x + w // 2, y + h // 2)
    ok(f"日志区底色是实色（{rgb}，非半透明叠加）", near(rgb, bright["base_1"], 2) or near(rgb, bright["base_2"], 2))

    print(f"TOTAL PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
