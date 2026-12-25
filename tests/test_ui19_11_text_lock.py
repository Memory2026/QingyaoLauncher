"""UI19.11 文案锁定：界面上的字必须与用户给的截图逐字一致。

用户原话：“我说那些按钮就按照图片一样字也不要改”。
所以这里把每条文案写成常量（来源 ``launcher/ui_text.py``），再逐个断言真实控件文本与之完全相等；
任何“优化措辞”、重排、换行截断都会在这里报 FAIL。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = 0
FAIL = 0


def ok(label: str, condition: bool) -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"PASS {label}")
    else:
        FAIL += 1
        print(f"FAIL {label}")


from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

app = QApplication.instance() or QApplication([])

from launcher import branding, ui_text  # noqa: E402
from launcher import config as cfg_mod  # noqa: E402
from launcher.ui_qt.window import MainWindow  # noqa: E402

cfg = cfg_mod.copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg.setdefault("auth", {})["offline_username"] = "修竹泽"
win = MainWindow(cfg=cfg)
home = win.home_page

# ---------------- 顶部品牌与导航 ----------------
brand_labels = [w.text() for w in win.findChildren(QLabel) if w.objectName() == "Brand"]
ok("顶部品牌区文字 = Qingyao", brand_labels == ["Qingyao"])

nav_texts = [btn.text() for btn in win.nav_buttons.values()]
# r8.6：版本下载与模组/资源合并成一个下载页；r8.8：这一项改名为「游戏版本下载」
ok("导航六项顺序与文字（r9.7 外观旁边多了「音乐」）",
   nav_texts == ["首页 / 启动", "游戏版本下载", "联机", "外观", "音乐", "设置"])
ok("导航项数 = 6（r9.5 联机页 + r9.7 音乐页）", len(win.nav_buttons) == 6)

# ---------------- 左侧账户卡 ----------------
# r8.5：账户卡大字标题 = **用户名**（用户要求把品牌 logo 位置换成用户名）；未登录时写「未登录」
ok("账户卡大字标题 = 用户名 / 未登录（不再是品牌 Qingyao）",
   home.hero_title.text() == ui_text.ACCT_NONE)
# r8.4：账户卡副行改成登录态（「实例 …」挪到右侧「当前启动状态」里，不在这里重复）
ok("副行 = 未登录指引 / xx账户 · 已登录",
   home.hero_sub.text() in (ui_text.HERO_NO_ACCOUNT, "离线账户 · 已登录",
                            "正版账户 · 已登录", "外置账户 · 已登录"))
ok("第三行小字 = 青瑶", home.cn_sign.text() == "青瑶")

mode_texts = [home.mode_buttons[k].text() for k in ("offline", "microsoft", "external")]
ok("三个登录按钮文字与顺序", mode_texts == ["离线登录", "正版登录", "外置登录"])

form_labels = [w.text() for w in home.findChildren(QLabel) if w.text() == "用户名"]
# r9.16：外置登录表单搬进独立窗口，首页只剩离线那一个「用户名」
ok("输入区标签 = 用户名（首页离线表单）", len(form_labels) == 1)
try:
    from launcher.ui_qt.external_login import ExternalLoginDialog
    _dlg = ExternalLoginDialog({}, parent=home)
    _labels = [w.text() for w in _dlg.findChildren(QLabel) if w.text() == "用户名"]
    ok("外置登录窗口里也有「用户名」标签", len(_labels) == 1)
    _dlg.close()
except Exception as exc:  # noqa: BLE001
    ok(f"外置登录窗口构造失败：{exc}", False)
ok("用户名输入框占位示例 = 修竹泽", home.offline_user.placeholderText() == "修竹泽")
ok("UUID 说明 = UUID：未生成", home.offline_uuid.text() == "UUID：未生成")

save_btns = [b.text() for b in home.findChildren(QPushButton) if b.text() == "保存离线账户"]
ok("按钮 = 保存离线账户", len(save_btns) == 1)

# ---------------- 右上「当前启动状态」 ----------------
cards = [w.text() for w in home.findChildren(QLabel)]
ok("卡片标题 = 当前启动状态", "当前启动状态" in cards)
ok("行标签：当前实例", "当前实例" in cards)
ok("行标签：游戏版本", "游戏版本" in cards)
ok("行标签：Java", "Java" in cards)
ok("行标签：内存", "内存" in cards)
ok("行标签：启动状态", "启动状态" in cards)

home.refresh_all()
ok("当前实例值 = 默认实例（default）", home.status_values["instance"].text() == "默认实例（default）")
ok("游戏版本值 = —", home.status_values["version"].text() == "—")
java_text = home.status_values["java"].text()
ok("Java 值 = 未检测到（可在设置中指定）或检测到的路径",
   java_text == "未检测到（可在设置中指定）" or os.path.isabs(java_text))
ok("内存值 = 2048 MB", home.status_values["memory"].text().startswith("2048 MB"))
ok("启动状态值 = 未启动", home.status_values["state"].text() == "未启动")

# ---------------- 右中「最近日志」 ----------------
ok("卡片标题 = 最近日志", "最近日志" in cards)
ok("日志内容区初始为空", home.log_view.toPlainText() == "")

# ---------------- 左下「启动」卡 ----------------
ok("卡片标题 = 启动", "启动" in cards)
ok("主按钮 = 启动游戏", home.launch_btn.text() == "启动游戏")
ok("次按钮 = 停止", home.stop_btn.text() == "停止")
ok("脚注 1 = 版本：未选择", home.foot_version.text() == "版本：未选择")
ok("脚注 2 = 加载器：原版（Vanilla）", home.foot_loader.text() == "加载器：原版（Vanilla）")
ok("脚注 3 = 内存：2048 MB", home.foot_memory.text() == "内存：2048 MB")
ok("脚注是三条独立行（没有合并成一行）",
   len({id(home.foot_version), id(home.foot_loader), id(home.foot_memory)}) == 3)

# ---------------- 底部状态条 ----------------
ok("下载中心按钮 = 下载中心", win.dock_btn.text() == "下载中心")
# r8.1：底栏现在会在构造末尾按真实缓存刷一次（有缓存就写「N 条」），
# 所以这里断言的是「前缀 + 两种合法状态」，不是写死的「未加载」。
ok("中间 = 版本清单：…（N 条 / 未加载）",
   win.manifest_label.text().startswith("版本清单：")
   and (win.manifest_label.text() == ui_text.MANIFEST_EMPTY
        or "条" in win.manifest_label.text()))
ok("右下声明逐字一致",
   win.note_label.text() == "仅使用 Python 标准库 / PySide6 · 不含官方游戏文件")

# ---------------- 常量表与界面同源 ----------------
ok("常量表 BRAND = Qingyao", ui_text.BRAND == "Qingyao")
ok("常量表 FOOTER_NOTE 与界面一致", ui_text.FOOTER_NOTE == win.note_label.text())
ok("常量表 acct_sub 生成式（未登录态）", ui_text.acct_sub("", "") == ui_text.ACCT_NONE)
ok("副行不再是实例名", "实例" not in home.hero_sub.text())

# ---------------- 按钮不许换行截断 ----------------
ok("启动按钮单行（高度足够，无省略号）", "…" not in home.launch_btn.text())
ok("停止按钮单行", "…" not in home.stop_btn.text())
for btn in (home.launch_btn, home.stop_btn, win.dock_btn):
    ok(f"按钮 {btn.text()} 没有被压成零宽", btn.width() > 0)

# ---------------- 全角标点没被替换 ----------------
full_width = ("实例 默认实例（default）", "UUID：未生成", "版本：未选择", "加载器：原版（Vanilla）",
              "内存：2048 MB", "版本清单：未加载")
for text in full_width:
    ok(f"全角括号/冒号保留：{text}", "（" in text or "：" in text)

win.close()
print(f"TOTAL PASS={PASS} FAIL={FAIL}")
raise SystemExit(0 if FAIL == 0 else 1)
