"""UI19 Qt（PySide6）第一阶段的离屏测试。

覆盖：窗口构建、四页切换、切走切回一致（页面对象/控件数/尺寸）、导航项不含资源/账户、
下载中心 toggle、加载器弹窗五项图标 key 互不相同、main.py 的 --ui 解析、Qt 自检段。
无显示环境用 QT_QPA_PLATFORM=offscreen；缺 PySide6 时整文件跳过（c 核心测试仍可跑）。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


try:
    from PySide6.QtWidgets import QApplication, QWidget
    HAS_QT = True
except Exception as exc:  # noqa: BLE001
    HAS_QT = False
    print("SKIP - 未安装 PySide6：", exc)

if HAS_QT:
    from launcher import config as cfg_mod
    from launcher.ui_qt import images
    from launcher.ui_qt.window import MainWindow, NAV_ITEMS
    from launcher.ui_qt.versions_page import LoaderPickerDialog

    app = QApplication.instance() or QApplication([])
    window = MainWindow(cfg=cfg_mod.load_config())
    window.resize(1180, 720)
    window.show()
    app.processEvents()

    # ---------------- 1. 导航项 ----------------
    nav_keys = [key for key, _text in NAV_ITEMS]
    check(nav_keys == ["home", "download", "multiplayer", "personalize", "music", "settings"],
          "顶部导航为 首页/启动、下载、联机、外观、音乐、设置（r9.5 联机页 + r9.7 音乐页）")
    check("accounts" not in window.pages, "Qt 版一级页面不含独立账户页（账户卡在首页）")
    check("下载" in " ".join(t for _k, t in NAV_ITEMS), "r8.6 导航含「下载」（原版游戏 + 资源合并）")
    check("账户" not in " ".join(t for _k, t in NAV_ITEMS), "导航文案不含「账户」")
    check(window.stack.count() == 6, "QStackedWidget 常驻 6 个页面（r9.5 + r9.7）")

    # ---------------- 2. 四页切换 ----------------
    for index, key in enumerate(nav_keys):
        window.show_page(key)
        app.processEvents()
        check(window.stack.currentIndex() == index, f"切到 {key} 页索引正确（{index}）")
        check(window.nav_buttons[key].isChecked(), f"切到 {key} 页该导航按钮选中")
        others = [k for k in nav_keys if k != key and window.nav_buttons[k].isChecked()]
        check(not others, f"切到 {key} 页其它导航按钮取消选中")

    # ---------------- 3. 切走切回一致 ----------------
    window.show_page("home")
    app.processEvents()
    before = window.page_snapshot("home")
    home_page_id = id(window.home_page)
    home_widgets = len(window.home_page.findChildren(QWidget))
    check(before["widgets"] == home_widgets and home_widgets > 20,
          f"首页控件数快照与实时一致（{home_widgets}）")

    window.show_page("versions")
    app.processEvents()
    window.show_page("home")
    app.processEvents()
    after = window.page_snapshot("home")
    check(id(window.home_page) == home_page_id, "切回后首页仍是同一个页面对象（未重建）")
    check(after["page_id"] == before["page_id"], "切回后页面对象 id 不变")
    check(after["widgets"] == before["widgets"],
          f"切回后控件数一致（{before['widgets']} → {after['widgets']}）")
    check(after["size"] == before["size"], f"切回后页面尺寸一致（{before['size']} → {after['size']}）")
    check(window.stack.currentWidget() is window.home_page, "切回后 StackedWidget 当前页是首页实例")

    # 连续 10 次切走切回：不漂移、不泄漏
    sizes = [tuple(after["size"])]
    counts = [after["widgets"]]
    for _ in range(10):
        window.show_page("versions")
        app.processEvents()
        window.show_page("home")
        app.processEvents()
        snapshot = window.page_snapshot("home")
        sizes.append(tuple(snapshot["size"]))
        counts.append(snapshot["widgets"])
    check(len(set(sizes)) == 1, f"连续 10 次切走切回页面尺寸不漂移（{set(sizes)}）")
    check(len(set(counts)) == 1, f"连续 10 次切走切回控件数不增长（{set(counts)}）")
    check(id(window.home_page) == home_page_id, "10 次切页后首页仍是同一实例")

    # ---------------- 4. 下载中心 toggle ----------------
    window.show_page("home")
    app.processEvents()
    check(not window.download_center.visible, "下载中心默认收起")
    check(window.dock_btn.text() == "下载中心", f"左下角保留下载中心入口（文案逐字「下载中心」，实际 {window.dock_btn.text()}）")
    window.download_center.toggle()
    app.processEvents()
    check(window.download_center.visible, "点一次入口展开下载中心")
    window.download_center.toggle()
    app.processEvents()
    check(not window.download_center.visible, "再点同一入口收起下载中心")

    # ---------------- 5. 加载器弹窗五图标 ----------------
    dialog = LoaderPickerDialog("")
    check(len(dialog.icon_keys) == 5, "加载器弹窗有 5 个选项（原版 + 4 个加载器）")
    check(len(set(dialog.icon_keys)) == 5, f"五项图标 key 互不相同：{dialog.icon_keys}")
    check(dialog.icon_keys[0] == "vanilla", "原版图标 key 为 vanilla（走官方贴图链）")
    pixmaps = [images.loader_pixmap(key, 40, "") for key in dialog.icon_keys]
    check(all(not p.isNull() for p in pixmaps), "五项图标都能取到 pixmap（缺失时退泥土占位，不空白）")

    # ---------------- 6. 底部文案 ----------------
    check("不含官方游戏文件" in window.note_label.text(), "底部保留「不含官方游戏文件」说明")
    check("仅" in window.note_label.text(), "底部文案未退回旧装饰条写法")

    # ---------------- 7. 切页日志结构 ----------------
    window.show_page("settings")
    app.processEvents()
    window.show_page("home")
    app.processEvents()
    check(window._page_switch_count >= 12, f"切页计数在工作（{window._page_switch_count}）")
    last = window._page_state_last.get("settings", {})
    check(last.get("page_id") is not None and last.get("widgets", 0) > 0,
          "离开页面时记录了控件数与页面 id，供切回比对")

    window.close()

# ---------------- 8. main.py 的 --ui 解析（与 Qt 可用性无关） ----------------
sys.path.insert(0, ROOT)
import main as entry  # noqa: E402

check(entry.parse_ui([]) == "qt", "默认界面是 qt（r8.1 主线）")
check(entry.parse_ui(["--ui", "tk"]) == "tk", "--ui tk 显式使用旧界面")
check(entry.parse_ui(["--ui=qt"]) == "qt", "--ui=qt 等价写法可用（可选增强）")
check(entry.parse_ui(["--ui", "bogus"]) == "qt", "非法 --ui 值回退默认 qt")

# ---------------- 9. Qt 自检段 ----------------
from launcher import diagnostics  # noqa: E402

report = diagnostics.qt_environment_report()
check("【UI19 Qt 环境】" in report, "--check 输出包含 UI19 Qt 环境段")
if HAS_QT:
    check("PySide6：" in report, "自检段报告 PySide6 版本")
    check("屏幕" in report or "平台插件" in report, "自检段报告平台插件/屏幕信息")

print()
if FAILURES:
    print(f"UI19 Qt 第一阶段测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI19_QT_STAGE1_ALL_PASSED")
