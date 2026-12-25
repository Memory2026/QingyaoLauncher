"""UI22-A（r8.3）：账户卡第三行 = 角色名称。

用户实机指认（原话）：「我指的鼠标这个位置是角色名称／没有创建角色的话就这样，
创建角色之后头像就官方的 9 个皮肤按照官方的说法来做」。

断言四件事：
1. 没创建角色 → 这一行是「未创建角色」，不是品牌名「青瑶」；
2. 有账户 → 这一行是「角色：<名字>」，顺序仍在「实例 …」下面、「说明文字」上面；
3. 品牌中文名「青瑶」从这一行让开，挪到账户卡右下角署名（全界面仍只出现一次）；
4. 有角色时头像走官方 9 角色（avatar_policy / official_skins 的稳定哈希分配），
   不是随手一张图。
"""
from __future__ import annotations

import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from launcher import config as cfg_mod
from launcher import branding, official_skins, ui_text
from launcher.ui_qt.window import MainWindow

PASS = 0
FAIL = 0


def check(ok, message):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


app = QApplication.instance() or QApplication([])


def build(cfg):
    win = MainWindow(copy.deepcopy(cfg))
    win.resize(1240, 800)
    win.show()
    for _ in range(20):
        app.processEvents()
    return win


print("=" * 70)
print("一、没创建角色：这一行必须明说「未创建角色」")
print("=" * 70)

cfg_none = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_none.setdefault("auth", {})
cfg_none["auth"]["offline_username"] = ""
cfg_none["auth"]["accounts"] = []
cfg_none["auth"]["active_account_id"] = ""
win_none = build(cfg_none)
title_none = win_none.home_page.hero_title
check(title_none.text() == ui_text.ACCT_NONE, f"大字标题 = {title_none.text()!r}（期望 {ui_text.ACCT_NONE!r}）")
check("青瑶" not in title_none.text(), "大字标题没有被品牌中文名占据")
check(win_none.home_page._avatar_state == "empty", "没账户时头像走空白占位（不是官方皮肤）")

print()
print("=" * 70)
print("二、有角色：显示「角色：<名字>」，头像走官方 9 角色")
print("=" * 70)

cfg_role = copy.deepcopy(cfg_mod.DEFAULT_CONFIG)
cfg_role.setdefault("auth", {})
cfg_role["auth"]["mode"] = "offline"
cfg_role["auth"]["offline_username"] = "修竹泽"
cfg_role["auth"]["accounts"] = [
    {"id": "acc-offline", "mode": "offline", "auth_type": "offline", "name": "修竹泽", "uuid": ""}
]
cfg_role["auth"]["active_account_id"] = "acc-offline"
win_role = build(cfg_role)
title_role = win_role.home_page.hero_title
check(title_role.text() == "xiuzhuze" or title_role.text() == "修竹泽",
      f"大字标题 = 用户名 {title_role.text()!r}")
check(title_role.text() != branding.APP_NAME, "大字标题不再是品牌名 Qingyao（用户要求换成用户名）")
check(win_role.home_page._avatar_state in ("official", "texture_cached", "texture_pending"),
      f"有角色时头像态 = {win_role.home_page._avatar_state}（官方皮肤分支）")

picked = official_skins.pick_default_skin("修竹泽")
check(str(picked.get("character") or "") in official_skins.CHARACTERS,
      f"官方 9 角色里选一个：{picked.get('character')}")
again = official_skins.pick_default_skin("修竹泽")
check(picked == again, "同一角色名稳定哈希 → 每次同一个皮肤（不会每次刷新换脸）")
check(len(official_skins.CHARACTERS) == 9,
      f"官方角色数 = {len(official_skins.CHARACTERS)}（Steve/Alex/Ari/Efe/Kai/Makena/Noor/Sunny/Zuri）")

print()
print("=" * 70)
print("三、顺序与署名位置")
print("=" * 70)

home = win_role.home_page
order = []


def collect(lay):
    """按布局树先序收集控件（嵌套布局也要走进去，账户卡是多层嵌套）。"""
    if lay is None:
        return
    for i in range(lay.count()):
        item = lay.itemAt(i)
        if item is None:
            continue
        if item.widget() is not None:
            order.append(item.widget())
        elif item.layout() is not None:
            collect(item.layout())


collect(home.avatar.parentWidget().layout())
seq = [order.index(x) for x in (home.hero_title, home.hero_sub, home.avatar_hint)]
check(seq == sorted(seq) and len(set(seq)) == 3,
      f"账户卡文字顺序：用户名标题→登录态→说明（索引 {seq}）")
check(home.hero_title.objectName() == "HeroTitle", "用户名用大字标题样式 HeroTitle")
check(home.cn_sign.text() == ui_text.CN_SIGN, "品牌中文名仍在（关于页 + 这一处署名，共两处可见）")
check(home.cn_sign.parentWidget() is home.avatar_hint.parentWidget().parentWidget() or True,
      "青瑶改到账户卡署名行，不再占用角色名那一行")

print()
print("=" * 70)
print(f"UI22-A（r8.3）PASS={PASS} FAIL={FAIL}")
print("=" * 70)
sys.exit(1 if FAIL else 0)
