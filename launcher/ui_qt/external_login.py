"""r9.16：LittleSkin 皮肤站登录窗口。

首页空间有限（三条输入框会把注册按钮挤到看不见），所以登录表单独立成一个窗口：
地址预填、带注册入口、注入器随包自带无需填。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

from .. import external_auth
from .form_layout import grow_fields


class ExternalLoginDialog(QDialog):
    """收集服务器 / 用户名 / 密码；真正的请求交给首页的后台任务跑。"""

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        ext = (cfg.get("auth", {}) or {}).get("external", {}) or {}
        self.setWindowTitle("登录皮肤站（LittleSkin）")
        self.setModal(True)
        self.setMinimumWidth(460)

        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 14)
        box.setSpacing(10)

        title = QLabel("登录 LittleSkin 皮肤站")
        title.setObjectName("CardTitle")
        box.addWidget(title)

        tip = QLabel("用皮肤站的邮箱（或角色名）和密码登录；密码只用于这次登录，不保存到本机配置。")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        box.addWidget(tip)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        grow_fields(form)

        self.server_edit = QLineEdit(str(ext.get("server_url") or external_auth.DEFAULT_SERVER))
        self.server_edit.setPlaceholderText(external_auth.DEFAULT_SERVER)
        self.user_edit = QLineEdit(str(ext.get("username") or ""))
        self.user_edit.setPlaceholderText("LittleSkin 的邮箱或角色名")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("LittleSkin 密码（不保存）")
        form.addRow("服务器", self.server_edit)
        form.addRow("用户名", self.user_edit)
        form.addRow("密码", self.password_edit)
        box.addLayout(form)

        self.jar_note = QLabel(
            "登录所需的注入器（authlib-injector 1.2.8）已随程序自带，不用另找文件。"
            if external_auth.bundled_agent_jar() else
            "包内缺少 authlib-injector，登录会失败：请重新下载完整压缩包。")
        self.jar_note.setObjectName("Muted")
        self.jar_note.setWordWrap(True)
        box.addWidget(self.jar_note)

        self.hint = QLabel("")
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.register_btn = QPushButton("去 LittleSkin 注册")
        self.register_btn.setObjectName("Ghost")
        self.register_btn.clicked.connect(self._open_register)
        self.ok_btn = QPushButton("登录")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._on_ok)
        cancel = QPushButton("取消")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        row.addWidget(self.register_btn)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.ok_btn)
        box.addLayout(row)

    # ---------------- 行为 ----------------
    def _open_register(self) -> None:
        QDesktopServices.openUrl(QUrl(external_auth.REGISTER_URL))
        self.hint.setText(f"已尝试打开注册页：{external_auth.REGISTER_URL}")

    def _on_ok(self) -> None:
        server = self.server_edit.text().strip() or external_auth.DEFAULT_SERVER
        user = self.user_edit.text().strip()
        password = self.password_edit.text()
        if not user or not password:
            self.hint.setText("用户名和密码都要填。还没账号就先点「去 LittleSkin 注册」。")
            return
        self._payload = {"server": server, "user": user, "password": password}
        self.accept()

    def payload(self) -> dict:
        return dict(getattr(self, "_payload", {}) or {})
