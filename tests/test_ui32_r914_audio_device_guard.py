"""r9.14：输出设备守卫——麦克风不当音响、虚拟声卡不当默认。"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from launcher import config as cfg_mod
from launcher.audio import MusicEngine
from launcher.ui_qt.window import MainWindow

app = QApplication.instance() or QApplication([])
ok = 0
bad = []


def check(cond, msg):
    global ok
    if cond:
        ok += 1
        print("PASS -", msg)
    else:
        bad.append(msg)
        print("FAIL -", msg)


# 1) 录音设备一律不算放音设备
for name in ("麦克风 (Realtek High Definition Audio)", "Microphone (USB Audio)",
             "立体声混音 (Realtek)", "Line In (Realtek)", "Stereo Mix"):
    check(MusicEngine.looks_like_input(name), f"录音设备被识别：{name}")

# 2) 真实扬声器/耳机不算输入
for name in ("扬声器 (Realtek High Definition Audio)", "耳机 (WH-1000XM5)",
             "Realtek Digital Output (Realtek High Definition Audio)"):
    check(not MusicEngine.looks_like_input(name), f"真实放音设备不误判：{name}")

# 3) 虚拟声卡识别（用户实机就是选了 ToDesk 虚拟声卡才没声）
for name in ("扬声器 (ToDesk Virtual Audio)", "CABLE Input (VB-Audio Virtual Cable)",
             "Voicemeeter Input", "BlackHole 2ch", "OBS Virtual Camera Audio"):
    check(MusicEngine.looks_like_virtual(name), f"虚拟声卡被识别：{name}")

# 4) 真实设备不会被当成虚拟
for name in ("扬声器 (Realtek High Definition Audio)", "耳机 (WH-1000XM5)"):
    check(not MusicEngine.looks_like_virtual(name), f"真实设备不误判为虚拟：{name}")

# 5) 界面：跟随录音设备默认收起
win = MainWindow(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
win.resize(1180, 720)
win.show()
win.show_page("music")
for _ in range(40):
    app.processEvents()
page = win.music_page
check(hasattr(page, "adv_toggle"), "有「高级设置」折叠按钮")
check(not page.music_settings_card.isVisible(), "输出设备/自检整卡默认收起")
check(not page.follow_box.isVisible(), "录音设备那一栏默认不出现（不直接露麦克风）")
check("高级设置" in page.adv_toggle.text(), "折叠按钮文案不带麦克风字眼")
check(page.current_source() == "net", "来源默认是在线歌单，打开就有歌")
page.adv_toggle.click()
for _ in range(10):
    app.processEvents()
check(page.music_settings_card.isVisible(), "点开后能展开输出设备/自检")
check(not page.follow_box.isVisible(), "来源不是跟随时，录音设备仍不出现")
page.adv_toggle.click()
for _ in range(10):
    app.processEvents()
check(not page.music_settings_card.isVisible(), "再点一下收起")

# 来源下拉里已经没有「跟随系统声音」这个坏掉的选项
srcs = [page.source_combo.itemText(i) for i in range(page.source_combo.count())]
check(all("跟随" not in s for s in srcs), f"来源下拉已去掉跟随系统声音：{srcs}")

# QAudioInput 构造签名（PySide6 只吃 2 个参数）
import inspect
src = inspect.getsource(__import__("launcher.audio", fromlist=["x"]))
check("QAudioInput(device, self)" in src, "QAudioInput 构造只传 2 个参数")

# 6) 输出设备下拉存在，且没有把麦克风列进去
check(hasattr(page, "out_dev_combo"), "有输出设备下拉")
texts = [page.out_dev_combo.itemText(i) for i in range(page.out_dev_combo.count())]
check(all("麦克风" not in t and "Microphone" not in t for t in texts),
      "输出设备下拉里没有麦克风")

print()
if bad:
    print(f"FAILED {len(bad)} 项：")
    for b in bad:
        print("  -", b)
    sys.exit(1)
print(f"ALL PASS（{ok} 项）")
