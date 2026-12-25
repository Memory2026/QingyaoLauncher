"""r8.0 模组 / 资源页的数据模型与行绘制 delegate。

口径与 ``scroll.py`` 的既有写法保持一致：

* 模型只存数据行（dict），不在模型里建任何控件；
* 图标一律走 :func:`services.icon_pixmap`（本地缓存 + 解码计数），模型 ``data()`` 不自己
  ``QPixmap(path)`` 解码；
* 行外观由 delegate 直接画（图标 + 标题 + 副标题 + 下载量），不逐行塞 QPushButton；
* 版本列表复用 r7.9 定稿的选择语义（``version_picker.Selection``），不在模型里另造状态机。
"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QStyle, QStyleOptionButton, QStyledItemDelegate, QTableView,
)

from .. import localize
from . import services as svc
from .theme import PALETTE

#: 主列表固定行高（r8.6：三行信息版式，56 → 78，仍然定高，视口虚拟化不受影响）
ROW_HEIGHT = 78
#: 版本列表行高
VERSION_ROW_HEIGHT = 44
#: 图标边长（三行版式放大到 48，图标与文字块左边对齐）
ICON_SIZE = 48


class ModListModel(QAbstractTableModel):
    """在线资源命中列表：只存规范化后的 hit dict。

    字段来自 ``resource_browser.normalize_hit``：title / description / icon_url /
    downloads / downloads_text / author / categories / versions / source / id …
    """

    HEADERS = ("资源",)  # r8.8：行尾下载按钮列已去掉，只剩资源一列

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict] = []

    # ---------------- Qt 接口 ----------------
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role != Qt.DisplayRole or orientation != Qt.Horizontal:
            return None
        if 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        hit = self._rows[index.row()]
        if role == Qt.UserRole:
            return hit
        if index.column() == 0:
            if role == Qt.DisplayRole:
                return str(hit.get("title") or "未命名资源")
            if role == Qt.DecorationRole:
                # 图标走服务层缓存（带解码计数）；未缓存时返回空 pixmap，由 delegate 画灰块
                return svc.icon_pixmap(str(hit.get("icon_url") or ""), ICON_SIZE)
            if role == Qt.TextAlignmentRole:
                return int(Qt.AlignVCenter | Qt.AlignLeft)
        return None

    # ---------------- 数据 ----------------
    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self._rows = list(rows or [])
        self.endResetModel()

    def append_rows(self, rows: list[dict]) -> None:
        if not rows:
            return
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        self._rows.extend(rows or [])
        self.endInsertRows()

    def row_at(self, row: int) -> dict | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def clear(self) -> None:
        self.set_rows([])


class ModCardDelegate(QStyledItemDelegate):
    """主列表行：图标 + 标题 + 副标题（作者 / 兼容信息）+ 右侧下载量。"""

    def __init__(self, view: QTableView | None = None, parent=None) -> None:
        super().__init__(parent)
        self._view = view

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        """三行版式（参考 PCL 的条目信息量，但用本启动器自己的配色与字号）：

        第 1 行：标题（加粗）+ 中文标签           右：下载量
        第 2 行：英文简介（自动省略）
        第 3 行：加载器 / 兼容版本 · 更新时间 · 来源
        """
        painter.save()
        rect = option.rect
        hit = index.data(Qt.UserRole) or {}

        # 图标：服务层缓存 pixmap；未缓存（空 url / 本地无图）画灰阶色块，不联网。
        pixmap = svc.icon_pixmap(str(hit.get("icon_url") or ""), ICON_SIZE)
        icon_x = rect.left() + 14
        icon_y = rect.top() + (rect.height() - ICON_SIZE) // 2
        icon_rect = QRect(icon_x, icon_y, ICON_SIZE, ICON_SIZE)
        if pixmap is not None and not pixmap.isNull():
            painter.drawPixmap(icon_rect, pixmap)
        else:
            painter.setPen(QPen(QColor(PALETTE["line_strong"]), 1))
            painter.setBrush(QColor(PALETTE["base_3"]))
            painter.drawRoundedRect(icon_rect, 8, 8)
            # 未缓存时不写字（避免「图标待缓存」这种说明挤在方块里），只画一个中性占位块
            painter.setPen(QPen(QColor(PALETTE["line_strong"]), 1))
            inner = icon_rect.adjusted(12, 12, -12, -12)
            painter.drawRoundedRect(inner, 4, 4)

        text_x = icon_x + ICON_SIZE + 14
        right_pad = 116  # 给右侧「下载量 / 更多」留位
        text_w = max(60, rect.width() - text_x - right_pad)
        fm = QFontMetrics(option.font)

        # ---- 第 1 行：标题 + 中文标签
        title = str(hit.get("title") or "未命名资源")
        title_font = option.font
        title_font.setPointSizeF(max(9.0, option.font.pointSizeF() + 1.0))
        title_font.setBold(True)
        painter.setFont(title_font)
        title_rect = QRect(text_x, rect.top() + 10, text_w, 22)
        painter.setPen(QColor(PALETTE["text"]))
        title_fm = QFontMetrics(title_font)
        drawn_title = title_fm.elidedText(title, Qt.ElideRight, int(title_rect.width() * 0.62))
        painter.drawText(title_rect, Qt.AlignVCenter | Qt.AlignLeft, drawn_title)
        title_w = min(title_fm.horizontalAdvance(drawn_title), title_rect.width())

        tags = [str(t) for t in (hit.get("tags") or []) if t][:3]
        if tags:
            tag_text = "  " + " ".join(tags)
            tag_rect = QRect(text_x + title_w + 6, rect.top() + 11,
                             max(0, text_w - title_w - 6), 20)
            painter.setFont(option.font)
            painter.setPen(QColor(PALETTE["muted"]))
            painter.drawText(tag_rect, Qt.AlignVCenter | Qt.AlignLeft,
                             fm.elidedText(tag_text, Qt.ElideRight, tag_rect.width()))
        painter.setFont(option.font)

        # ---- 第 2 行：简介（英文简介按 r9.4 规则译成中文；没把握的保留原文并标注）
        desc = str(hit.get("description") or "").strip()
        if desc:
            desc, translated = localize.localize_description(desc)
            if not translated:
                desc = f"{desc}（英文原文）"
            desc_rect = QRect(text_x, rect.top() + 33, text_w, 18)
            painter.setPen(QColor(PALETTE["text_dim"]))
            painter.drawText(desc_rect, Qt.AlignVCenter | Qt.AlignLeft,
                             fm.elidedText(desc, Qt.ElideRight, desc_rect.width()))

        # ---- 第 3 行：加载器 / 版本 · 更新时间 · 来源
        meta = self._meta_line(hit)
        if meta:
            meta_rect = QRect(text_x, rect.top() + 53, text_w, 16)
            painter.setPen(QColor(PALETTE["muted"]))
            painter.drawText(meta_rect, Qt.AlignVCenter | Qt.AlignLeft,
                             fm.elidedText(meta, Qt.ElideRight, meta_rect.width()))

        # ---- 右上：下载量
        downloads = str(hit.get("downloads_text") or "")
        if downloads:
            dl_rect = QRect(rect.right() - 118, rect.top() + 8, 104, 22)
            painter.setPen(QColor(PALETTE["text_dim"]))
            painter.drawText(dl_rect, Qt.AlignVCenter | Qt.AlignRight, downloads)
            hint_rect = QRect(rect.right() - 118, rect.top() + 30, 104, 16)
            painter.setPen(QColor(PALETTE["muted"]))
            painter.drawText(hint_rect, Qt.AlignVCenter | Qt.AlignRight, "下载量")
        painter.restore()

    @staticmethod
    def _meta_line(hit: dict) -> str:
        """第 3 行：兼容加载器 / 版本 · 更新时间 · 来源（都是真实字段，不编）。"""
        parts: list[str] = []
        loaders = [str(x) for x in (hit.get("loaders") or hit.get("raw", {}).get("categories") or [])]
        loader_names = [x for x in loaders if x.lower() in ("fabric", "forge", "neoforge", "quilt")]
        if loader_names:
            parts.append(" / ".join(dict.fromkeys(n.capitalize() for n in loader_names)))
        versions = [str(v) for v in (hit.get("versions") or []) if v]
        if versions:
            head = versions[0]
            if len(versions) > 1:
                parts.append(f"{head} – {versions[-1]}")
            else:
                parts.append(head)
        updated = str(hit.get("updated_text") or "")
        if updated:
            parts.append(f"更新于 {updated}")
        source = str(hit.get("source") or "")
        if source:
            parts.append(source)
        return " · ".join(parts)

    @staticmethod
    def _subtitle(hit: dict) -> str:
        parts: list[str] = []
        author = str(hit.get("author") or "").strip()
        if author:
            parts.append(author)
        versions = [str(v) for v in (hit.get("versions") or []) if v]
        if versions:
            parts.append(f"兼容 {len(versions)} 个版本")
        categories = [str(c) for c in (hit.get("categories") or []) if c]
        if categories:
            parts.append(" / ".join(categories[:3]))
        return " · ".join(parts) if parts else "兼容版本/加载器未标注"


class ActionButtonDelegate(QStyledItemDelegate):
    """列上的「下载」按钮：delegate 直接画，点击事件走 editorEvent（同 InstallButtonDelegate）。

    主列表里这个按钮触发的是 r7.9 定稿流程的第一步：选中该条目并打开版本列表；
    真正的文件下载发生在右侧面板选中某个版本之后。
    """

    clicked = Signal(int)

    def __init__(self, view: QTableView | None = None, parent=None) -> None:
        super().__init__(parent)
        self._view = view
        self._hover_row = -1
        self._label = "下载"

    def set_label(self, text: str) -> None:
        self._label = str(text or "下载")

    def _button_rect(self, option) -> QRect:
        return option.rect.adjusted(8, 9, -8, -9)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        opt = QStyleOptionButton()
        opt.rect = self._button_rect(option)
        opt.text = self._label
        opt.state = QStyle.State_Enabled
        if self._hover_row == index.row():
            opt.state |= QStyle.State_MouseOver
        style = self._view.style() if self._view is not None else None
        if style is None:
            super().paint(painter, option, index)
            return
        style.drawControl(QStyle.CE_PushButton, opt, painter, self._view)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(92, ROW_HEIGHT)

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if index.column() != 1:
            return False
        rect = self._button_rect(option)
        if event.type() == QEvent.MouseMove:
            self._hover_row = index.row() if rect.contains(event.position().toPoint()) else -1
            return False
        if event.type() == QEvent.MouseButtonRelease and rect.contains(event.position().toPoint()):
            row = index.row()
            self._hover_row = -1
            self.clicked.emit(row)
            return True
        return False


class VersionListModel(QAbstractTableModel):
    """选中项目的文件版本列表：一行一个版本 dict（``modrinth.list_versions`` 结构）。"""

    HEADERS = ("版本", "兼容", "发布时间")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role != Qt.DisplayRole or orientation != Qt.Horizontal:
            return None
        if 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        version = self._rows[index.row()]
        if role == Qt.UserRole:
            return version
        if role == Qt.DisplayRole:
            if index.column() == 0:
                return str(version.get("version_number") or version.get("name") or version.get("id") or "")
            if index.column() == 1:
                return self._compat(version)
            if index.column() == 2:
                return str(version.get("date_published") or "").replace("T", " ")[:16]
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignVCenter | Qt.AlignLeft)
        return None

    @staticmethod
    def _compat(version: dict) -> str:
        mc = [str(v) for v in (version.get("game_versions") or []) if v]
        loaders = [str(v) for v in (version.get("loaders") or []) if v]
        parts = []
        if mc:
            parts.append("/".join(mc[:3]))
        if loaders:
            parts.append("/".join(loaders[:3]))
        return " · ".join(parts) if parts else "—"

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self._rows = list(rows or [])
        self.endResetModel()

    def version_at(self, row: int) -> dict | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def clear(self) -> None:
        self.set_rows([])


class VersionRowDelegate(QStyledItemDelegate):
    """版本行：普通行 + 选中行高亮（选中行号由页面经 ``selected_row`` 写入）。"""

    def __init__(self, view: QTableView | None = None, parent=None) -> None:
        super().__init__(parent)
        self._view = view
        self.selected_row = -1

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(option.rect.width(), VERSION_ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        painter.save()
        rect = option.rect
        if index.row() == self.selected_row:
            painter.setBrush(QColor(PALETTE["accent_dim"]))
            painter.setPen(Qt.NoPen)
            painter.drawRect(rect)
        super().paint(painter, option, index)
        painter.restore()
