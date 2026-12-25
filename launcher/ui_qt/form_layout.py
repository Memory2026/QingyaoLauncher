"""QFormLayout 的跨平台小修补。

为什么要单独一个文件：``QFormLayout`` 的默认 ``fieldGrowthPolicy`` 是**按平台样式**取的
（Windows 上 AllNonFixedFieldsGrow，macOS 的 cocoa 样式上是 FieldsStayAtSizeHint）。
在 macOS 上不显式指定，右侧输入框就会缩成中间一小条，跟 Windows 观感完全不同。
两处表单（首页离线登录、皮肤站登录窗口）都用这里，省得各写一遍。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout


def grow_fields(form: QFormLayout) -> QFormLayout:
    """让表单右侧的输入框铺满可用宽度，并让标签右对齐。"""
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return form
