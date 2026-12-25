# -*- coding: utf-8 -*-
"""UI19.11：旧 Tk 界面（launcher/gui.py）也必须是白底灰阶 + 零透明度。

为什么单独一个用例：本机是无显示器的 Linux 容器，Tk 在 Xvfb 下会
`xcb_xlib_unknown_seq_number` abort（环境问题，非本次改动引入），所以
依赖真实 Tk 窗口的用例（test_ui15_* / test_ui17_* / test_ui18_download_dir_visual）
在这个环境跑不起来。这里改为**源码级静态校验**，能跑、可重复：

  1. 调色板必须与 Qt 侧 bright 主题一致（白 #FFFFFF / 淡灰 #F5F6F7 / 深墨灰 #2B2F33）；
  2. 全文不许出现历史竹绿/墨绿/泥棕/天蓝 hex；
  3. 不许出现任何透明度能力（-alpha / Image.blend / putalpha / ALPHA_* / window_alpha）；
  4. 同一行配对的 background/foreground 对比度必须 ≥ 3.0（不许白对白、灰对灰看不清）。

置信度说明：静态校验能证明“没有半透明、没有绿、色值正确、对比度够”，
不能替代 Windows 实机观感——实机仍以 run.bat 打开为准。
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PATH = os.path.join(ROOT, "launcher", "gui.py")
SOURCE = open(PATH, encoding="utf-8").read()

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


def rgb(hex_text: str) -> tuple[int, int, int]:
    text = hex_text.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def luminance(hex_text: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(v) for v in rgb(hex_text))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ---------------- 1. 调色板 = bright 主题 ----------------

from launcher import gui  # noqa: E402  只导入模块，不创建 Tk 根窗口（LauncherApp 才会建）

p = gui.PALETTE

check(p["rice"] == "#FFFFFF", f"窗口底色是纯白（实际 {p['rice']}）")
check(p["card"] == "#FFFFFF", f"卡片底色是纯白（实际 {p['card']}）")
check(p["ink"] == "#FFFFFF", f"顶栏底色是纯白（实际 {p['ink']}）")
check(p["pale"] == "#F5F6F7", f"分区浅底是 #F5F6F7（实际 {p['pale']}）")
check(p["bamboo"] == "#2B2F33", f"强调色是深墨灰 #2B2F33（实际 {p['bamboo']}）")
check(p["text"] == "#1B1B1B", f"正文色是 #1B1B1B（实际 {p['text']}）")
check(p["muted"] == "#6B7280", f"次要文字是浅灰实色 #6B7280（实际 {p['muted']}）")
check(p["line"] == "#E6E6E6", f"描边是细灰 #E6E6E6（实际 {p['line']}）")
check(len(p) == 14, f"调色板仍是 14 个键（键名未改，实际 {len(p)}）")

for key, value in p.items():
    check(re.fullmatch(r"#[0-9A-Fa-f]{6}", value) is not None, f"{key} 是实色 hex：{value}")
    r, g, b = rgb(value)
    check(max(r, g, b) - min(r, g, b) <= 26, f"{key} 是中性灰阶（不是彩色）：{value}")


# ---------------- 2. 历史绿/棕/蓝 hex 清零 ----------------

BANNED = [
    "#121a17", "#4f8a5b", "#356b43", "#2C3A30", "#4E855A", "#a9cfb1", "#2f7d4f",
    "#b6d7bd", "#2f5d7c", "#263349", "#8b5a2b", "#b4554a", "#8a7a55", "#5fa832", "#6aa84f",
]
lowered = SOURCE.lower()
for hex_text in BANNED:
    check(hex_text.lower() not in lowered, f"不再出现历史配色 {hex_text}")

check("竹青" not in SOURCE or "不再是竹青" in SOURCE or "旧" in SOURCE,
      "文件里不再把主题称作竹青（说明性文字除外）")


# ---------------- 3. 透明度能力清零 ----------------

for token in ('"-alpha"', "'-alpha'", "Image.blend", "putalpha", "ALPHA_MIN", "ALPHA_MAX",
              "window_alpha", "_apply_alpha", "_set_alpha", "_restore_alpha", "_persist_alpha"):
    check(token not in SOURCE, f"源码里没有 {token}")


def strip_comments(text: str) -> str:
    lines = []
    for line in text.splitlines():
        cut = line.split("#", 1)[0]
        lines.append(cut)
    return "\n".join(lines)


code = strip_comments(SOURCE)
check("alpha" not in code.lower(), "去掉注释后代码里不再出现 alpha（无半透明调用）")
check("rgba(" not in lowered, "头像/图标绘制里不用 rgba 半透明")


# ---------------- 4. 同一行 background/foreground 对比度 ≥ 3.0 ----------------

pairs = []
for match in re.finditer(r"background=(p\[\"[a-z_]+\"\]|[^,)]+).*?foreground=(p\[\"[a-z_]+\"\]|[^,)]+)", SOURCE):
    bg_raw, fg_raw = match.group(1).strip(), match.group(2).strip()

    def resolve(raw: str) -> str | None:
        key = re.fullmatch(r'p\["([a-z_]+)"\]', raw)
        if key:
            return p.get(key.group(1))
        hexed = re.fullmatch(r'"(#[0-9A-Fa-f]{6})"', raw)
        return hexed.group(1) if hexed else None

    bg, fg = resolve(bg_raw), resolve(fg_raw)
    if bg and fg:
        pairs.append((bg, fg, contrast(bg, fg)))

check(len(pairs) >= 15, f"扫到足够多的同行配色组合（实际 {len(pairs)}）")
low = [(bg, fg, round(ratio, 2)) for bg, fg, ratio in pairs if ratio < 3.0]
check(not low, f"所有同行配色对比度 ≥ 3.0（低于的：{low}）")
worst = min(pairs, key=lambda row: row[2])
print(f"   最低对比度 {worst[2]:.2f}（底 {worst[0]} / 字 {worst[1]}）")

# 白字只允许出现在深底上
for bg, fg, ratio in pairs:
    if fg.upper() == "#FFFFFF":
        check(luminance(bg) < 0.35, f"白字只配深底：{bg}（对比度 {ratio:.2f}）")

print()
print(f"TOTAL PASS={PASS} FAIL={FAIL}")
if FAIL:
    print("UI19_11_TK_BRIGHT_NO_ALPHA_FAILED")
    raise SystemExit(1)
print("UI19_11_TK_BRIGHT_NO_ALPHA_ALL_PASSED")
