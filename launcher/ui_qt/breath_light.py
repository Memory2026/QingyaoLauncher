"""彩色呼吸灯：跟着音乐电平一层层亮起来的小灯。

不是静态圆点——内部有自己的相位定时器，即使音乐是平的也会缓慢呼吸；音乐电平越高，
呼吸越快越亮，颜色在主题色和它的补色之间来回走，所以叫「彩色呼吸灯」。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

#: 呼吸帧率
FRAME_MS = 40


class BreathLight(QWidget):
    """一个随电平明暗 / 变色的呼吸灯。"""

    def __init__(self, parent=None, size: int = 64, color: str = "#C9788C") -> None:
        super().__init__(parent)
        self._level = 0.0
        self._phase = 0.0
        self._color = QColor(color)
        self._accent2 = QColor(color)
        self.setFixedSize(size, size)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ---------------- 对外接口 ----------------
    def set_level(self, level: float) -> None:
        """0~1 的音乐响度。"""
        self._level = max(0.0, min(1.0, float(level or 0.0)))

    def set_color(self, color: str, second: str = "") -> None:
        """主题色。``second`` 是第二种颜色（默认取主题色的偏紫版本）。"""
        first = QColor(color)
        if first.isValid():
            self._color = first
        if second:
            alt = QColor(second)
            self._accent2 = alt if alt.isValid() else self._shift(first)
        else:
            self._accent2 = self._shift(first)
        self.update()

    def level(self) -> float:
        return self._level

    # ---------------- 内部 ----------------
    @staticmethod
    def _shift(base: QColor) -> QColor:
        """把颜色往紫色挪一点，做第二层光晕。"""
        hue = base.hsvHue()
        # 往紫色方向偏 45°，和主题色拉开距离，灯才会「变色」
        hue = 305 if hue < 0 else (hue - 45) % 360
        alt = QColor.fromHsv(hue, min(255, int(base.hsvSaturation() * 0.80)), min(255, base.value() + 8))
        return alt

    def _tick(self) -> None:
        # 电平越高相位走得越快 → 呼吸更急促
        self._phase = (self._phase + 0.06 + 0.10 * self._level) % (2 * math.pi)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        side = min(self.width(), self.height())
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        # 呼吸曲线：平缓的正弦，电平把它往上顶
        breath = 0.5 + 0.5 * math.sin(self._phase)
        glow = 0.25 + 0.75 * max(breath * 0.55, self._level)
        radius = side * (0.22 + 0.24 * glow)

        for scale, color, alpha in (
            (2.05, self._accent2, 40 + int(70 * glow)),
            (1.55, self._color, 60 + int(90 * glow)),
        ):
            grad = QRadialGradient(QPointF(cx, cy), radius * scale)
            c = QColor(color)
            c.setAlpha(max(0, min(255, alpha)))
            grad.setColorAt(0.0, c)
            c2 = QColor(color)
            c2.setAlpha(0)
            grad.setColorAt(1.0, c2)
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(QPointF(cx, cy), radius * scale, radius * scale)

        # 核心色在「主题色 ↔ 第二色」之间来回渐变，所以灯是会变色而不是一直一个色
        blend = 0.5 + 0.5 * math.sin(self._phase * 0.7 + 1.1)
        core = QColor(
            int(self._color.red() * (1 - blend) + self._accent2.red() * blend),
            int(self._color.green() * (1 - blend) + self._accent2.green() * blend),
            int(self._color.blue() * (1 - blend) + self._accent2.blue() * blend),
        )
        core.setAlpha(min(255, 170 + int(85 * glow)))
        painter.setBrush(core)
        painter.setPen(Qt.NoPen)
        core_r = side * (0.115 + 0.045 * glow)
        painter.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2, core_r * 2))
        painter.end()
