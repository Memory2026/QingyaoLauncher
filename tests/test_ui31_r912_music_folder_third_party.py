"""r9.12 回归：固定音乐文件夹（模组式）+ 第三方软件曲目读取。

云主机不是 Windows，所以第三方那条只验「如实报不可用、不假装能用」；
音乐文件夹可以真验：建目录、写说明、扫文件、进表格。
"""

from __future__ import annotations

import copy
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CHECKS = []


def check(cond, message: str) -> None:
    CHECKS.append((bool(cond), message))
    print(f"[{'PASS' if cond else 'FAIL'}] {message}")


def main() -> int:
    from launcher import music_folder, third_party_music

    tmp = tempfile.mkdtemp(prefix="qy_music_")
    try:
        # ---------------- 固定音乐文件夹 ----------------
        music_folder._candidates = lambda: [os.path.join(tmp, "music")]   # 指到临时目录
        path = music_folder.ensure()
        check(os.path.isdir(path), f"第一次访问就把目录建好：{path}")
        check(os.path.isfile(os.path.join(path, music_folder.README)), "目录里写了「放歌说明.txt」")
        check(music_folder.scan() == [], "空目录扫出来是空列表，不瞎报")

        # 造两首歌（用包里的真 mp3 复制，格式合法）
        src = os.path.join(ROOT, "assets", "builtin_music")
        mp3s = sorted(f for f in os.listdir(src) if f.endswith(".mp3")) if os.path.isdir(src) else []
        if mp3s:
            sub = os.path.join(path, "周杰伦")
            os.makedirs(sub, exist_ok=True)
            shutil.copy(os.path.join(src, mp3s[0]), os.path.join(path, "晴天.mp3"))
            shutil.copy(os.path.join(src, mp3s[1]), os.path.join(sub, "夜曲.mp3"))
            open(os.path.join(path, "不是歌.txt"), "w").write("x")
            found = music_folder.scan()
            check(len(found) == 2, f"扫到 2 首（含子文件夹），实际 {len(found)}")
            check(all(p.lower().endswith(".mp3") for p in found), "只认音频后缀，txt 不算")
            check(any(os.sep + "周杰伦" + os.sep in p for p in found), "子文件夹里的歌也扫到了")
        else:
            check(False, "缺 assets/builtin_music 的 mp3，无法造样本")

        # ---------------- 界面：本地曲库直接列固定文件夹 ----------------
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication([])
        from launcher import config as cfg_mod
        from launcher.ui_qt.appearance_page import MusicPage

        cfg = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
        cfg.setdefault("music", {})["library"] = ""      # 没手动选过目录
        page = MusicPage(cfg)
        page.show_local_library()
        for _ in range(20):
            app.processEvents()
            time.sleep(0.01)
        check(page.net_list.rowCount() == 2, f"没选目录也列出固定文件夹里的 2 首（{page.net_list.rowCount()}）")
        artists = {page.net_list.item(r, 2).text() for r in range(page.net_list.rowCount())}
        check("周杰伦" in artists, f"歌手列取的是子文件夹名：{artists}")
        check(page.net_chip_local.isChecked(), "本地曲库 chip 高亮")
        check(hasattr(page, "lib_open"), "本地库有「打开音乐文件夹」按钮")

        # 点一首 → 走本地文件播放
        class _E:
            available = True
            reactive = False
            reason = "假引擎"
            path = ""
            def set_file(self, p):
                self.path = str(p); return True
            def set_volume(self, v): pass
            def play(self): pass
            def stop(self): pass
            def toggle(self): pass

        engine = _E()
        page.attach_music(engine)
        page.net_list.selectRow(0)
        page.play_online_selected(0)
        for _ in range(20):
            app.processEvents()
            time.sleep(0.01)
        check(engine.path and os.path.isfile(engine.path), f"点一首就把本地文件交给播放器：{os.path.basename(engine.path)}")

        # ---------------- 第三方软件（非 Windows） ----------------
        probe = third_party_music.NowPlaying()
        if sys.platform.startswith("win"):
            check(isinstance(probe.available, bool), "Windows 上能探测到能力状态")
        else:
            check(probe.available is False, "非 Windows 如实报不可用")
            check("Windows" in probe.reason, f"原因写清是平台问题：{probe.reason}")
        check(probe.current() == {}, "读不到时返回空字典，不编歌名")
        check(probe.control("play_pause") is False, "读不到时遥控返回 False，不假装成功")
        line = third_party_music.describe({"title": "晴天", "artist": "周杰伦", "app": "网易云音乐"})
        check(line == "晴天 — 周杰伦（网易云音乐）", f"展示格式对：{line}")
        check(third_party_music.describe({}) == "", "没歌名时返回空串")

        page.source_combo.setCurrentIndex(page.source_combo.findData("follow"))
        for _ in range(20):
            app.processEvents()
            time.sleep(0.01)
        check(page.now_playing.text().startswith("♪ "), f"跟随模式不会崩，播放条正常：{page.now_playing.text()}")
        timer = getattr(page, "_tp_timer", None)
        check(timer is None or not timer.isActive(), "读不到第三方信息时不起轮询（不空转）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [m for ok_, m in CHECKS if not ok_]
    print(f"\n==== r9.12 回归 ====\nPASS={len(CHECKS) - len(failed)}  FAIL={len(failed)}  总计={len(CHECKS)}")
    for item in failed:
        print("  FAIL:", item)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
