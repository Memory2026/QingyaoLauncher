"""r9.10 回归：包内自带原创试听曲（内置曲库）。

不碰网络、不碰真实声卡：只验
1. assets/builtin_music 里确实有 8 首 mp3，体积不是空壳；
2. manifest 字段齐全，顺序与列表一致；
3. 音乐页在「没配 API 地址」时自动把内置曲库摆出来，chip 高亮；
4. 点一首走的是本地文件播放（把 set_file 的入参抓下来看），不去请求音源 API；
5. 点榜单 chip 会取消内置 chip 的高亮。
"""

from __future__ import annotations

import copy
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CHECKS = []


def check(cond, message: str) -> None:
    CHECKS.append((bool(cond), message))
    print(f"[{'PASS' if cond else 'FAIL'}] {message}")


class _FakeEngine:
    """只记参数，不出声（云主机没声卡）。"""

    available = True
    reactive = False
    reason = "测试用假引擎"

    def __init__(self) -> None:
        self.path = ""
        self.calls = []
        self.volume = 40

    def set_file(self, path: str) -> bool:
        self.calls.append(str(path))
        self.path = str(path)
        return True

    def set_volume(self, value: int) -> None:
        self.volume = int(value)

    def play(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def toggle(self) -> None:
        pass


def main() -> int:
    from launcher import builtin_music, config as cfg_mod

    # ---------------- 文件本身 ----------------
    rows = builtin_music.tracks()
    check(len(rows) == 8, f"内置曲库有 8 首（实际 {len(rows)}）")
    check(builtin_music.available(), "内置曲库可用")
    check("首" in builtin_music.describe(), f"说明文案带数量：{builtin_music.describe()}")
    dir_ok = os.path.isdir(builtin_music.folder())
    check(dir_ok, f"内置曲目目录存在：{builtin_music.folder()}")
    for row in rows:
        path = row["local"]
        ok = os.path.isfile(path)
        size = os.path.getsize(path) if ok else 0
        check(ok and size > 80_000, f"{row['name']} 是真音频文件（{size // 1024}KB）")
        check(row["seconds"] >= 15, f"{row['name']} 时长记录了 {row['seconds']}s")
        check(os.path.basename(path).startswith(row["name"]), f"{row['name']} 文件名与歌名一致")
        check(path.lower().endswith(".mp3"), f"{row['name']} 是 mp3（体积小，包里带得动）")
    total = sum(os.path.getsize(r["local"]) for r in rows if os.path.isfile(r["local"]))
    check(total < 4 * 1024 * 1024, f"8 首合计 {total / 1024 / 1024:.2f}MB，没把包撑爆")
    names = [r["name"] for r in rows]
    check(len(set(names)) == len(names), "歌名不重复")

    # ---------------- 界面 ----------------
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.appearance_page import MusicPage

    cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
    cfg.setdefault("music", {})["api_base"] = ""      # 关键：没配音源地址
    page = MusicPage(cfg)
    engine = _FakeEngine()
    page.attach_music(engine)
    page.source_combo.setCurrentIndex(page.source_combo.findData("net"))
    for _ in range(40):
        app.processEvents()
        time.sleep(0.01)
    # r9.12 起：没配地址时默认去拉公共歌单，所以这里显式点「内置曲库」验证离线兜底
    page.show_builtin_library()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)

    check(page.net_list.rowCount() == 8, f"点「内置曲库」摆出 8 首（实际 {page.net_list.rowCount()}）")
    check(page.net_list.isVisibleTo(page), "歌曲表可见，不是空态")
    check(page.net_chip_builtin.isChecked(), "点过之后内置曲库 chip 高亮")
    check("内置曲库" in page.net_chip_builtin.text(), "chip 文案写着内置曲库")
    first = page.net_list.item(0, 1).text()
    check(first == rows[0]["name"], f"表格第一首是 {rows[0]['name']}（实际 {first}）")
    clock = page.net_list.item(0, 3).text()
    check(":" in clock and clock != "--:--", f"时长列有值：{clock}")
    note = page.net_note.text()
    check("8 首" in note or "点一首" in note, f"状态行提示能点：{note}")

    # 点第一首 → 交给播放器的是本地文件路径
    page.net_list.selectRow(0)
    page.play_online_selected(0)
    for _ in range(30):
        app.processEvents()
        time.sleep(0.01)
    check(bool(engine.calls), f"点内置曲目会调播放器（{len(engine.calls)} 次）")
    if engine.calls:
        called = engine.calls[-1]
        check(os.path.isfile(called), f"交给播放器的是真实存在的本地文件：{os.path.basename(called)}")
        check(called == rows[0]["local"], "放的就是点的那一首")
        check(not called.lower().startswith("http"), "内置曲目不走网络取直链")
    check(page.now_playing.text().startswith("♪ "), f"底部播放条显示曲名：{page.now_playing.text()}")
    check(rows[0]["name"] in page.now_playing.text(), "播放条上就是这首歌的名字")

    # 点榜单 chip → 内置 chip 取消高亮（它俩互斥）
    page.net_chip_builtin.click()
    check(page.net_chip_builtin.isChecked(), "再点内置曲库仍是选中")
    page.pick_chart("3778678")
    check(not page.net_chip_builtin.isChecked(), "切到榜单后内置曲库 chip 取消高亮")

    failed = [m for ok_, m in CHECKS if not ok_]
    print(f"\n==== r9.10 内置曲库回归 ====\nPASS={len(CHECKS) - len(failed)}  FAIL={len(failed)}  总计={len(CHECKS)}")
    for item in failed:
        print("  FAIL:", item)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
