"""UI19.3 滚动残影修复：无头测试。

覆盖用户实机反馈的“滚轮滚动有淡淡残影”：
* 虚拟化：5000 行只画可见行，可见行数不随总行数线性增长；
* wheel 合并：一帧内 20 条 wheel → 只 setValue 一次；
* 滚动期间不触发数据刷新/网络；
* 不透明：version 表/下载中心靠 QSS 底色整块重绘；页面与日志框靠 #Page/QPlainTextEdit 底色，
  且**不设** WA_OpaquePaintEvent（UI19.8：设了它 Qt 会跳过擦背景，反而露出上一页像素）；
* delegate 按钮：点击命中只发一次安装信号，不再每行一个 QPushButton。

跑：QT_QPA_PLATFORM=offscreen python3 tests/test_ui19_3_scroll_ghost.py
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


try:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QAbstractItemView, QApplication, QGraphicsEffect, QHeaderView, QScrollArea, QStackedWidget,
        QTableWidget,
    )

    HAS_QT = True
except Exception as exc:  # noqa: BLE001
    HAS_QT = False
    print("SKIP - 未安装 PySide6：", exc)

if HAS_QT:
    from launcher import config as cfg_mod
    from launcher.ui_qt import scroll
    from launcher.ui_qt.window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow(cfg=cfg_mod.load_config())
    win.resize(1180, 720)
    win.show()
    app.processEvents()

    page = win.versions_page
    table = page.table

    # ---------------- 1. 容器选型 ----------------
    check(not isinstance(table, QTableWidget), "版本列表已不是 QTableWidget")
    check(isinstance(table, scroll.CoalescedTableView), "版本列表是 CoalescedTableView（QTableView 子类）")
    check(table.model() is page.model, "表格用 VersionTableModel（无逐行控件）")
    check(isinstance(page.model, scroll.VersionTableModel), "model 类型为 VersionTableModel")

    # ---------------- 2. 不透明视口 / 滚动参数 ----------------
    check(not table.viewport().testAttribute(Qt.WA_OpaquePaintEvent),
          "视图视口不设 WA_OpaquePaintEvent（r8.1 实测：设了会跳过擦背景 → 整行/整块黑）")
    check(table.verticalScrollMode() == QAbstractItemView.ScrollPerPixel,
          "垂直滚动 = ScrollPerPixel（像素滚动，不是逐项跳）")
    check(table.verticalHeader().sectionResizeMode(0) == QHeaderView.Fixed,
          "行高为固定模式（不做逐行测量）")
    check(table.verticalHeader().defaultSectionSize() == scroll.ROW_HEIGHT,
          f"默认行高固定 {table.verticalHeader().defaultSectionSize()}px")
    check(not table.verticalHeader().isVisible(), "隐藏行号列（少一次绘制）")
    areas = win.download_center.findChildren(QScrollArea)
    check(bool(areas) and not any(a.viewport().testAttribute(Qt.WA_OpaquePaintEvent) for a in areas),
          f"下载中心 {len(areas)} 个滚动视口不设 WA_OpaquePaintEvent（避免黑底/残影）")
    check(not win.home_page.log_view.viewport().testAttribute(Qt.WA_OpaquePaintEvent),
          "首页日志框不靠 WA_OpaquePaintEvent（底色由 QPlainTextEdit 的 QSS 规则画）")
    check("QPlainTextEdit" in win.styleSheet(), "QSS 里确实有 QPlainTextEdit 底色规则")
    check(win.isAncestorOf(table), "表格在窗口内（真实构建，非 mock）")

    # ---------------- 3. 虚拟化：5000 行只画可见行 ----------------
    win.show_page("versions")  # 页面必须真正可见，滚动条范围才有效
    win.versions_page._show_table()  # r8.1：无数据时页面先显示加载态，这里直接驱动模型必须先切到列表
    app.processEvents()
    rows = [(f"1.{i}.{i}", "release", "2026-01-01 00:00") for i in range(5000)]
    page.model.set_rows(rows)
    app.processEvents()
    visible = table.visible_row_count()
    check(page.model.rowCount() == 5000, f"模型行数 {page.model.rowCount()}")
    check(0 < visible < 60, f"可见行数 {visible}（5000 行时远小于总数，虚拟化生效）")
    check(table.scroll_stats["visible_rows"] >= 0, "滚动统计结构存在")
    check(table.verticalScrollBar().maximum() > 1000,
          f"滚动条范围有效（max={table.verticalScrollBar().maximum()}）")

    # ---------------- 4. wheel 合并：20 条 → 1 次 setValue ----------------
    before = table.verticalScrollBar().value()
    page._refresh_calls = 0
    orig_render = page.render_current_group
    orig_load = page.load_versions

    def _count_render():
        page._refresh_calls += 1
        return orig_render()

    def _count_load(force=False):
        page._refresh_calls += 1
        return orig_load(force=force)

    page.render_current_group = _count_render
    page.load_versions = _count_load
    try:
        for _ in range(20):
            event = QWheelEvent(
                QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, -120),
                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False,
            )
            QApplication.sendEvent(table.viewport(), event)
        check(table.scroll_stats["commits"] == 0, "事件发出后尚未提交（等 16ms 合并窗口）")
        QTest.qWait(80)
        app.processEvents()
        after = table.verticalScrollBar().value()
        check(table.scroll_stats["commits"] == 1,
              f"20 条 wheel 只提交 1 次（实际 {table.scroll_stats['commits']}）")
        check(table.scroll_stats["merged_events"] == 20,
              f"合并了 20 条事件（实际 {table.scroll_stats['merged_events']}）")
        check(after > before, f"滚动生效（{before} → {after}）")
        check(page._refresh_calls == 0, "滚动期间没有任何数据刷新")
    finally:
        page.render_current_group = orig_render
        page.load_versions = orig_load

    # 第二批：再滚一次应该再提交一次（不是永久只提交一次）
    commits_before = table.scroll_stats["commits"]
    for _ in range(5):
        QApplication.sendEvent(table.viewport(), QWheelEvent(
            QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, -120),
            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    QTest.qWait(80)
    check(table.scroll_stats["commits"] == commits_before + 1, "第二批 5 条 wheel 又只提交 1 次")

    # ---------------- 5. 滚动绘制成本（粗略） ----------------
    QTest.qWait(30)
    t0 = time.perf_counter()
    pixmap = table.viewport().grab()
    cost_ms = (time.perf_counter() - t0) * 1000
    check(pixmap.width() > 0 and pixmap.height() > 0, "滚动后视口可正常栅格化（无绘制异常）")
    check(cost_ms < 100, f"抓取可见区耗时 {cost_ms:.1f}ms（仅作无异常判据，非实机帧率）")

    # ---------------- 6. delegate 按钮点击 ----------------
    captured = []
    # r8.9：点「安装」会弹「选加载器 + 选目录」框；这里只验信号，把弹窗短路成「取消」
    _orig_ask = win._ask_install_options
    win._ask_install_options = lambda *a, **k: None
    page.install_requested.connect(lambda vid, loader: captured.append(vid))
    # r8.0：版本表最前置了一列 18px 官方图标，安装按钮由第 3 列移到第 4 列
    rect = table.visualRect(page.model.index(0, 4))
    QTest.mouseClick(table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
    app.processEvents()
    check(len(captured) == 1 and captured[0] == "1.0.0",
          f"点「安装」列只发一次 install_requested（实际 {captured}）")
    win._ask_install_options = _orig_ask

    # ---------------- 7. 日志钩子 ----------------
    logged = []
    table.scroll_log = lambda stats: logged.append(stats)
    for _ in range(3):
        QApplication.sendEvent(table.viewport(), QWheelEvent(
            QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, -120),
            Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    QTest.qWait(80)
    check(bool(logged) and "merged_events" in logged[-1],
          f"滚动会写诊断日志（含 merged_events/visible_rows）：{logged[-1] if logged else '无'}")
    table.scroll_log = page._log_scroll

    # ---------------- 8. 常驻不重建 ----------------
    table_id = id(table)
    win.show_page("home")
    app.processEvents()
    win.show_page("versions")
    app.processEvents()
    check(id(page.table) == table_id, "切页后表格对象未重建（复用同一实例）")
    check(table.model().rowCount() == 5000, "切回后数据仍在（不重新加载）")

    # ---------------- 9. 切页残影 / 去透明（用户拍板：渐变透明全去掉） ----------------
    check(not win.testAttribute(Qt.WA_TranslucentBackground), "主窗口 WA_TranslucentBackground=False")
    check(abs(float(win.windowOpacity()) - 1.0) < 1e-6, f"主窗口 opacity=1.0（实际 {win.windowOpacity()}）")
    check(not win.testAttribute(Qt.WA_NoSystemBackground), "主窗口未关闭系统背景（普通不透明窗口）")
    check(not bool(win.windowFlags() & Qt.FramelessWindowHint), "未使用无边框窗口（系统原生标题栏，方形）")

    effects = win.findChildren(QGraphicsEffect)
    check(len(effects) == 0, f"窗口内无任何 QGraphicsEffect（实际 {len(effects)} 个）")
    try:
        from PySide6.QtCore import QAbstractAnimation

        animations = win.findChildren(QAbstractAnimation)
    except Exception:  # noqa: BLE001
        animations = []
    anim_desc = []
    for anim in animations:
        try:
            name = bytes(anim.propertyName()).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            name = "?"
        anim_desc.append((name, anim.duration()))
    fade = [row for row in anim_desc if row[0] in ("windowOpacity", "opacity")]
    long_running = [row for row in anim_desc if row[1] > 0]
    check(not fade, f"无淡入淡出动画（windowOpacity/opacity）（实际 {fade}）")
    check(not long_running,
          f"无带时长的过渡动画；仅剩 Qt 布局的瞬时 geometry(duration=0)：{anim_desc}")

    for key, page_widget in win.pages.items():
        check(page_widget.autoFillBackground(), f"页面 {key} autoFillBackground=True")
        check(page_widget.testAttribute(Qt.WA_StyledBackground), f"页面 {key} WA_StyledBackground=True（QSS 背景真的绘制）")
        check(page_widget.objectName() == "Page", f"页面 {key} 有 #Page 名字（QSS 底色规则才匹配）")
        check(not page_widget.testAttribute(Qt.WA_OpaquePaintEvent),
              f"页面 {key} 不设 WA_OpaquePaintEvent（设了会跳过擦背景）")
        check(not page_widget.testAttribute(Qt.WA_TranslucentBackground), f"页面 {key} 未开半透明")

    qss = page.table.window().styleSheet()
    check("rgba(" not in qss, "QSS 无 rgba()（背景不带 alpha）")
    check("transparent" not in qss, "QSS 无 transparent 背景")

    flags = win.render_flags()
    check(flags.get("switch_animation") is False, "render_flags: 切页无动画")
    check(flags.get("win_solid") is True, "render_flags: 窗口完全不透明（1.0）")
    check(flags.get("effects") == 0, "render_flags: 控件上没有任何效果（含透明度效果）")
    check(flags.get("qss_alpha") is False, "render_flags: QSS 无 alpha")
    check(flags.get("page_autofill") is True, "render_flags: 当前页 autoFill=True")
    check(flags.get("forced_update") is False, "render_flags: 切页不再强制 update+repaint（r8.1 改为先备数据后显示）")
    check(flags.get("translucent_pages") == [], "render_flags: 无半透明页面")

    # 瞬时切换：调用返回后 currentIndex 已经变了，没有动画中间态
    win.show_page("settings")
    check(win.stack.currentIndex() == list(win.pages).index("settings"),
          "show_page 返回即完成切换（无动画/无过渡帧）")
    check(win.pages["settings"].isVisible() and not win.pages["versions"].isVisible(),
          "只显示当前页（StackOne），旧页立即隐藏")

print()
if FAILURES:
    print(f"FAILED {len(FAILURES)} 项：")
    for item in FAILURES:
        print(" -", item)
    raise SystemExit(1)
print("ALL PASS")
