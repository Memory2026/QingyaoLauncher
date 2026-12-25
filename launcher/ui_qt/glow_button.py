"""会发光的按钮：边框上有一圈随音乐电平呼吸的彩色光。

实机反馈（r9.5）：单独摆一颗呼吸灯圆点占地方又突兀，用户要的是「按钮边框自己发光」。
所以这里不画额外的控件，而是在按钮**自己**的描边上叠光：静音时也有很淡的呼吸，
音乐响起来时外圈变粗、变亮，颜色在主题色和偏紫的第二色之间来回走。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QPushButton

FRAME_MS = 33


class GlowButton(QPushButton):
    """普通按钮 + 描边发光。用法与 QPushButton 一样，多两个 setter。"""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self._level = 0.0
        self._phase = 0.0
        self._color = QColor("#C9788C")
        self._alt = QColor("#8B7BC8")
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ---------------- 对外 ----------------
    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level or 0.0)))

    def set_glow_color(self, color: str, second: str = "") -> None:
        first = QColor(color)
        if first.isValid():
            self._color = first
        if second:
            alt = QColor(second)
            self._alt = alt if alt.isValid() else self._shift(first)
        else:
            self._alt = self._shift(first)
        self.update()

    def level(self) -> float:
        return self._level

    # ---------------- 内部 ----------------
    @staticmethod
    def _shift(base: QColor) -> QColor:
        hue = base.hsvHue()
        hue = 305 if hue < 0 else (hue - 45) % 360
        return QColor.fromHsv(hue, min(255, int(base.hsvSaturation() * 0.80)),
                              min(255, base.value() + 8))

    def _tick(self) -> None:
        self._phase = (self._phase + 0.05 + 0.12 * self._level) % (2 * math.pi)
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        level = self._level
        breath = 0.5 + 0.5 * math.sin(self._phase)
        glow = 0.32 + 0.68 * max(breath * 0.45, level)
        blend = 0.5 + 0.5 * math.sin(self._phase * 0.7 + 1.1)
        color = QColor(
            int(self._color.red() * (1 - blend) + self._alt.red() * blend),
            int(self._color.green() * (1 - blend) + self._alt.green() * blend),
            int(self._color.blue() * (1 - blend) + self._alt.blue() * blend),
        )
        super().paintEvent(event)   # 先让 QSS 把按钮画完，光要盖在它上面
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        # 铺一层很淡的底色，光强时整个按钮泛色
        tint = QColor(color)
        tint.setAlpha(max(0, min(255, int(14 * glow * (0.35 + level)))))
        painter.setPen(Qt.NoPen)
        painter.setBrush(tint)
        painter.drawRoundedRect(QRectF(self.rect()), 8, 8)
        # 再沿边框内侧画三层彩色描边（QWidget 只能画在自己 rect 内，所以是内发光）
        painter.setBrush(Qt.NoBrush)
        # 只加一点点：一道细描边 + 一层更淡的内圈
        for pad, alpha, width in ((0.6, 175, 1.2), (2.2, 70, 1.0)):
            c = QColor(color)
            c.setAlpha(max(0, min(255, int(alpha * glow))))
            painter.setPen(QPen(c, width))
            rect = QRectF(self.rect()).adjusted(pad, pad, -pad, -pad)
            painter.drawRoundedRect(rect, max(2.0, 8 - pad), max(2.0, 8 - pad))
        painter.end()
