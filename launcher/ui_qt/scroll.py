"""UI19.3 滚动残影修复（冻结期：只动滚动，不改配色/布局/功能）。

用户实机反馈：切页已经稳，**滚轮往下滚时有一层淡淡残影拖尾**。

定位到的三条真实原因（都在版本列表上）：

1. `QTableWidget` + 每行 `setCellWidget(QPushButton)`：一行一个真按钮控件，
   滚动时 Qt 要重绘/移动这些子控件，像素滚动下每帧成本很高，容易留下拖尾。
2. 视口没声明 `WA_OpaquePaintEvent`：滚动后 Qt 认为底层内容可能透出来，
   会和上一帧叠加，半透明区域就出现“鬼影”。
3. 滚轮事件逐条同步滚动：一次拨动滚轮会连发多条 `wheelEvent`，
   每条都各自触发一次重绘，帧与帧之间来不及合成。

本模块给三件套：
* ``CoalescedTableView``：wheel 事件在 16ms 窗口内合并，一帧只 `setValue` 一次；
* ``apply_scroll_hygiene()``：不透明视口 + ScrollPerPixel + 固定行高（不做逐行测量）；
* ``visible_row_count()``：给日志/测试用的“当前可见行数”，用来证明虚拟化生效。

注意：这里**不用** `QListView` 重写整页，也不改表头/列宽/文案 —— 只把
`QTableWidget` 换成 `QTableView + model + delegate`，外观保持一致。
"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionButton,
    QTableView, QWidget,
)

#: 滚轮合并窗口：16ms ≈ 60fps 一帧，一帧内多长按/多格滚动只提交一次
WHEEL_COALESCE_MS = 16
#: 固定行高：避免逐项 sizeHint 测量（测量本身也是滚动卡顿来源）
ROW_HEIGHT = 34


class CoalescedTableView(QTableView):
    """像素滚动的表格：wheel 事件合并 + 不透明视口 + 固定行高。

    对外暴露 ``scroll_stats``（合并了几条 wheel、提交了几次、上次提交耗时），
    页面可以把它写进诊断日志，实机排查残影时直接看这些数字。
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pending_px = 0.0
        self._merged_events = 0
        self._row_step = float(ROW_HEIGHT)
        self.scroll_stats = {
            "commits": 0,
            "merged_events": 0,
            "last_commit_ms": 0.0,
            "last_delta_px": 0,
            "visible_rows": 0,
        }
        self.scroll_log = None  # 可注入 callable(stats: dict) -> None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WHEEL_COALESCE_MS)
        self._timer.timeout.connect(self._commit_wheel)

    # ---------------- 配置 ----------------
    def apply_scroll_hygiene(self, row_height: int = ROW_HEIGHT) -> None:
        """一次性把滚动相关属性设好（不要每次滚动再改 QSS/属性）。"""
        self._row_step = float(row_height)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setWordWrap(False)
        self.setAlternatingRowColors(False)
        header = self.verticalHeader()
        header.setSectionResizeMode(QHeaderView.Fixed)
        header.setDefaultSectionSize(row_height)
        header.setMinimumSectionSize(row_height)
        header.setVisible(False)
        self.horizontalHeader().setHighlightSections(False)
        # r8.1 关键修正（实测出来的，不是理论）：
        # **不设** WA_OpaquePaintEvent。设了它 Qt 会跳过擦背景，直接拿上一帧像素当底，
        # 于是一、空表区域和行外区域画成整块黑；二、切页/回切时残留上一页内容。
        # r8.0 版本表的「一行一行全黑」、模组页右侧版本表「整块黑」都是它造成的。
        # 防残影改用：ScrollPerPixel + 固定行高 + wheel 16ms 合并（下面这些）+ QSS 明确底色。
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.viewport().setAttribute(Qt.WA_StaticContents, False)
        self.viewport().setAutoFillBackground(False)
        self.setAutoFillBackground(False)
        # 视图本身不声明 WA_OpaquePaintEvent：真正滚动的是视口，视图级声明没有收益，
        # 还会让整体重绘时跳过父级底色。
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        # 视口既然声明了「我自己全画」，就必须给它一个和主题一致的底色；
        # 否则空表 / 行外区域会画成调色板默认的黑块（r8.0 的模组页右侧版本表就是这样）。
        self.sync_theme_palette()

    def sync_theme_palette(self, base_color: str | None = None) -> None:
        """把视口调色板的 Base/Window 对齐当前主题底色（换主题时主控会再调一次）。"""
        if base_color is None:
            try:
                from .theme import PALETTE

                base_color = PALETTE["base_1"]
            except Exception:  # noqa: BLE001 - 取不到主题就用白底，至少不会黑
                base_color = "#FFFFFF"
        color = QColor(base_color)
        palette = self.viewport().palette()
        palette.setColor(QPalette.Base, color)
        palette.setColor(QPalette.Window, color)
        palette.setColor(QPalette.AlternateBase, color)
        self.viewport().setPalette(palette)
        view_palette = self.palette()
        view_palette.setColor(QPalette.Base, color)
        view_palette.setColor(QPalette.Window, color)
        self.setPalette(view_palette)

    # ---------------- 滚轮合并 ----------------
    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        angle = event.angleDelta().y()
        pixels = event.pixelDelta().y()
        if angle == 0 and pixels == 0:
            super().wheelEvent(event)
            return
        # 一格滚轮 = 120；换算成约一行的高度，保留小数避免小幅度滚动丢失
        delta = (angle / 120.0) * self._row_step if angle else float(pixels)
        self._pending_px += delta
        self._merged_events += 1
        if not self._timer.isActive():
            self._timer.start()
        event.accept()

    def _commit_wheel(self) -> None:
        if not self._pending_px:
            self._merged_events = 0
            return
        delta = int(round(self._pending_px))
        self._pending_px -= delta
        if not delta:
            return
        bar = self.verticalScrollBar()
        self.verticalScrollBar().setValue(bar.value() - delta)
        self.scroll_stats["commits"] += 1
        self.scroll_stats["merged_events"] = self._merged_events
        self.scroll_stats["last_delta_px"] = delta
        self.scroll_stats["visible_rows"] = self.visible_row_count()
        self._merged_events = 0
        if callable(self.scroll_log):
            try:
                self.scroll_log(dict(self.scroll_stats))
            except Exception:  # noqa: BLE001 - 日志失败不能影响滚动
                pass

    def flush_wheel(self) -> None:
        """测试/切页前把挂起的滚动一次性提交掉。"""
        if self._timer.isActive():
            self._timer.stop()
        self._commit_wheel()

    # ---------------- 观测 ----------------
    def visible_row_count(self) -> int:
        model = self.model()
        if model is None:
            return 0
        rect = self.viewport().rect()
        first = self.rowAt(rect.top())
        last = self.rowAt(rect.bottom() - 1)
        if first < 0 and last < 0:
            return 0
        first = max(first, 0)
        last = last if last >= 0 else model.rowCount() - 1
        return max(0, last - first + 1)


class VersionTableModel(QAbstractTableModel):
    """版本清单模型：只存数据，不建控件（虚拟化的前提）。"""

    HEADERS = ("版本", "类型", "发布时间", "操作")
    #: 类型列的显示名（键为清单里的 ``type`` 原值）
    TYPE_LABELS = {
        "release": "正式版",
        "snapshot": "预览版",
        "old_beta": "远古版",
        "old_alpha": "远古版",
        "april_fools": "愚人节版",
    }

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, str, str]] = []

    # ---- Qt 接口 ----
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal and 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        version_id, kind, released = self._rows[index.row()]
        if role == Qt.DisplayRole:
            if index.column() == 0:
                return version_id
            if index.column() == 1:
                # 类型列用中文（release / snapshot / old_* / april_fools → 正式版/预览版/远古版/愚人节版）
                return TYPE_LABELS.get(str(kind).lower(), kind)
            if index.column() == 2:
                return released
            return None
        if role == Qt.UserRole:  # 给 delegate 取版本 id 用
            return version_id
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignVCenter | Qt.AlignLeft)
        return None

    # ---- 数据 ----
    def set_rows(self, rows: list[tuple[str, str, str]]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def version_at(self, row: int) -> str:
        if 0 <= row < len(self._rows):
            return self._rows[row][0]
        return ""


class InstallButtonDelegate(QStyledItemDelegate):
    """「安装」列用 delegate 直接画按钮，不再给每一行塞一个 QPushButton。"""

    clicked = Signal(str)

    def __init__(self, view: QTableView | None = None, parent=None) -> None:
        super().__init__(parent)
        self._view = view
        self._hover_row = -1

    def _button_rect(self, option):
        return option.rect.adjusted(8, 5, -8, -5)

    def paint(self, painter, option, index) -> None:  # noqa: N802
        opt = QStyleOptionButton()
        opt.rect = self._button_rect(option)
        opt.text = "安装"
        opt.state = QStyle.State_Enabled
        if self._hover_row == index.row():
            opt.state |= QStyle.State_MouseOver
        style = (self._view.style() if self._view is not None else None)
        if style is None:
            super().paint(painter, option, index)
            return
        style.drawControl(QStyle.CE_PushButton, opt, painter, self._view)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(92, ROW_HEIGHT)

    def editorEvent(self, event, model, option, index):  # noqa: N802
        from PySide6.QtCore import QEvent

        if index.column() != 3:
            return False
        rect = self._button_rect(option)
        if event.type() == QEvent.MouseMove:
            self._hover_row = index.row() if rect.contains(event.position().toPoint()) else -1
            return False
        if event.type() == QEvent.MouseButtonRelease and rect.contains(event.position().toPoint()):
            version_id = str(model.data(index, Qt.UserRole) or "")
            self._hover_row = -1
            if version_id:
                self.clicked.emit(version_id)
            return True
        return False


def enable_opaque_viewport(widget: QWidget) -> None:
    """历史接口（保留名字，行为已改）。

    原来给视口开 WA_OpaquePaintEvent + autoFillBackground 想防残影，实测适得其反：
    跳过擦背景 → 空区域/行外区域整块黑、切页残留上一页像素。现在统一**关掉**，
    底色交给 QSS，滚动流畅靠 ScrollPerPixel + 合并滚轮事件。
    """
    viewport = getattr(widget, "viewport", None)
    target = viewport() if callable(viewport) else widget
    if target is not None:
        target.setAttribute(Qt.WA_OpaquePaintEvent, False)
