"""UI19.4 微软登录：一个按钮 → 打开浏览器 → 自动完成（Qt 版）。

普通用户全程看不到 ``client_id`` / 租户 / 重定向 URI：
主界面只有一句说明、一个大按钮「用浏览器登录微软账号」、一个「取消」和一行状态。
应用 ID 藏在默认收起的「高级选项」里，**只填一次**（保存在 config.json）。

流程（点按钮之后自动跑完）：
    请求设备码 → 自动复制验证码 → 系统浏览器打开登录页 → 轮询授权
    → 成功后关闭弹窗、保存账户、刷新首页

错误全部翻成中文人话，见 ``launcher.ms_login_simple.describe_error``。
"""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import config as cfg_mod
from .. import ms_login_simple as simple
from .theme import PALETTE

PALETTE_LINE = PALETTE.get("line", "#d8ded9")

#: 微软通用的“输入代码”入口，换设备时用
LINK_URL = "https://www.microsoft.com/link"


class MicrosoftLoginDialog(QDialog):
    """极简微软登录弹窗（代码 id 不出现，高级选项才出现 client_id）。"""

    code_ready = Signal(object)      # 设备码字典（跨线程回主线程）
    finished_profile = Signal(object)  # 登录成功
    failed = Signal(object)          # 异常对象
    status_changed = Signal(str)

    def __init__(self, cfg: dict, parent=None, opener=None, clipboard_writer=None,
                 on_success=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("微软账号登录")
        self.setMinimumWidth(560)
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_success = on_success
        self._opener = opener or simple.open_browser
        self._clipboard = clipboard_writer or simple.copy_to_clipboard
        self._device: dict | None = None
        self.started = False
        self._build_ui()
        self._connect()

    # ---------------- 界面 ----------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(8)

        title = QLabel("微软账号登录")
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        self.hint = QLabel("请在浏览器中打开验证地址，输入下方代码完成授权。登录成功后本窗口会自动关闭。")
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        # 大号验证码：虚线框 + 等宽字体，不换行、不截断
        self.code_frame = QFrame()
        self.code_frame.setObjectName("CodeBox")
        self.code_frame.setMinimumHeight(92)
        self.code_frame.setStyleSheet(
            "QFrame#CodeBox { border: 2px dashed " + PALETTE_LINE + "; border-radius: 8px; }"
        )
        code_layout = QVBoxLayout(self.code_frame)
        code_layout.setContentsMargins(10, 8, 10, 8)
        self.code_label = QLabel("等待验证码…")
        self.code_label.setObjectName("CodeBig")
        self.code_label.setAlignment(Qt.AlignCenter)
        self.code_label.setWordWrap(False)
        self.code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        code_layout.addWidget(self.code_label)
        layout.addWidget(self.code_frame)

        self.copy_hint = self._muted("")
        self.copy_hint.setVisible(False)
        layout.addWidget(self.copy_hint)

        url_row = QHBoxLayout()
        self.url_label = self._muted("")
        url_row.addWidget(self.url_label, 1)
        self.open_page_button = QPushButton("打开验证页面")
        self.open_page_button.setObjectName("Primary")
        self.open_page_button.setVisible(False)
        url_row.addWidget(self.open_page_button, 0)
        layout.addLayout(url_row)

        self.link_hint = self._muted("")
        self.link_hint.setVisible(False)
        layout.addWidget(self.link_hint)

        self.status = QLabel("正在生成验证码…")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        # 只有“应用 ID 缺 Minecraft API 权限”时才出现，平时不存在感
        self.review_button = QPushButton("去提交申请（微软表单）")
        self.review_button.setAutoDefault(False)
        self.review_button.setVisible(False)
        layout.addWidget(self.review_button)

        # 只在没有应用 ID（也没有预置）时需要点这个按钮；有 ID 时窗口一打开就自动登录
        self.login_button = QPushButton("用浏览器登录微软账号")
        self.login_button.setObjectName("Primary")
        self.login_button.setMinimumHeight(42)
        layout.addWidget(self.login_button)

        # 只在“没有应用 ID”时露一行小字；预置了 ID 时这行不存在感
        self.prefill_hint = self._muted("需要先配置应用 ID（只填一次，点下面的「高级选项」）")
        self.prefill_hint.setVisible(not simple.has_client_id(self.cfg))
        layout.addWidget(self.prefill_hint)

        row = QHBoxLayout()
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("高级选项")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setAutoRaise(True)
        row.addWidget(self.advanced_toggle)
        row.addStretch(1)
        self.cancel_button = QPushButton("取消登录")
        row.addWidget(self.cancel_button)
        layout.addLayout(row)

        self.advanced_panel = QWidget()
        adv = QVBoxLayout(self.advanced_panel)
        adv.setContentsMargins(0, 0, 0, 0)
        adv.setSpacing(6)
        adv.addWidget(self._muted("应用 ID（只填一次，保存在 config.json；以后不再问）"))
        id_row = QHBoxLayout()
        self.client_id_edit = QLineEdit(simple.get_client_id(self.cfg) or simple.default_client_id())
        self.client_id_edit.setPlaceholderText("xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx")
        id_row.addWidget(self.client_id_edit, 1)
        self.save_id_button = QPushButton("保存")
        id_row.addWidget(self.save_id_button)
        adv.addLayout(id_row)
        self.register_link = QPushButton("还没注册？打开微软官方注册指引")
        self.register_link.setFlat(True)
        adv.addWidget(self.register_link, 0, Qt.AlignLeft)
        self.review_link = QPushButton("申请 Minecraft API 权限（表单）")
        self.review_link.setFlat(True)
        adv.addWidget(self.review_link, 0, Qt.AlignLeft)
        self.advanced_hint = self._muted(simple.FIRST_TIME_HINT)
        adv.addWidget(self.advanced_hint)
        self.advanced_panel.setVisible(False)
        layout.addWidget(self.advanced_panel)

        self._apply_code_font(0)

    def _apply_code_font(self, length: int) -> None:
        """按验证码长度选字号：8 位用 26px，更长就缩一点，绝不换行。"""
        size = 26 if length <= 8 else (22 if length <= 10 else 18)
        self.code_label.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace;"
            f" font-size: {size}px; font-weight: 700; letter-spacing: 6px;"
        )

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        return label

    def _connect(self) -> None:
        self.login_button.clicked.connect(self.start_login)
        self.cancel_button.clicked.connect(self.cancel_login)
        self.advanced_toggle.toggled.connect(self.advanced_panel.setVisible)
        self.save_id_button.clicked.connect(self.save_client_id)
        self.register_link.clicked.connect(lambda: self._opener(simple.REGISTER_URL))
        self.review_link.clicked.connect(self._open_review_form)
        self.open_page_button.clicked.connect(self.open_page)
        self.code_ready.connect(self._on_code_ready)
        self.finished_profile.connect(self._on_profile)
        self.failed.connect(self._on_failed)
        self.review_button.clicked.connect(self._open_review_form)
        self.status_changed.connect(self.status.setText)

    # ---------------- 应用 ID ----------------
    def save_client_id(self) -> bool:
        value = self.client_id_edit.text().strip()
        if not simple.save_client_id(self.cfg, value):
            self.status.setText(simple.ERROR_TEXT["invalid_id"][1])
            return False
        self.advanced_hint.setText("已保存，下次直接点上面的按钮即可。")
        self.status.setText("应用 ID 已保存。")
        self.refill_hint_visibility()
        return True

    def refill_hint_visibility(self) -> None:
        """预置/已配置应用 ID 后，主界面那行小字就不再出现。"""
        self.prefill_hint.setVisible(not simple.has_client_id(self.cfg))

    def expand_advanced(self, hint: str | None = None) -> None:
        self.advanced_toggle.setChecked(True)
        self.advanced_panel.setVisible(True)
        if hint:
            self.advanced_hint.setText(hint)
        self.client_id_edit.setFocus()

    # ---------------- 登录 ----------------
    def start_login(self) -> None:
        client_id = (simple.get_client_id(self.cfg) or simple.default_client_id()
                     or self.client_id_edit.text().strip())
        if not simple.has_client_id({"auth": {"microsoft": {"client_id": client_id}}}):
            self.login_button.setText("先填一次应用 ID（见下方高级选项）")
            self.expand_advanced(simple.FIRST_TIME_HINT)
            self.status.setText(simple.FIRST_TIME_HINT)
            return
        simple.save_client_id(self.cfg, client_id)
        self.started = True
        self.login_button.setEnabled(False)
        self.status.setText("正在生成验证码…")
        self._cancel_event.clear()
        self._thread = threading.Thread(target=self._run, args=(client_id,), daemon=True)
        self._thread.start()

    def _run(self, client_id: str) -> None:
        try:
            device = simple.start_session(client_id)
        except BaseException as exc:  # noqa: BLE001 - 交给界面翻译
            self.failed.emit(exc)
            return
        self._device = device
        self.code_ready.emit(device)
        try:
            profile = simple.login(
                client_id, device, self._cancel_event,
                on_status=lambda text: self.status_changed.emit(str(text)),
            )
        except BaseException as exc:  # noqa: BLE001
            self.failed.emit(exc)
            return
        self.finished_profile.emit(profile)

    def _on_code_ready(self, device: dict) -> None:
        code = str(device.get("user_code") or "").upper()
        url = str(device.get("verification_uri") or device.get("verification_uri_complete") or LINK_URL)
        copied = bool(self._clipboard(code))
        self._apply_code_font(len(code))
        self.code_label.setText(code)
        self.code_label.setVisible(bool(code))
        if copied:
            self.copy_hint.setText("✓ 已自动复制到剪贴板，到验证页直接粘贴即可")
        else:
            self.copy_hint.setText("复制失败，请手动选择上方代码复制")
        self.copy_hint.setVisible(True)
        self.url_label.setText(f"验证地址：{url}")
        self.open_page_button.setVisible(True)
        self.link_hint.setText(f"也可以在任意设备打开 {LINK_URL} 输入上面的代码。")
        self.link_hint.setVisible(True)
        opened = bool(self._opener(url))
        self.status.setText(simple.WAITING_TEXT if opened
                            else simple.OPEN_FAILED_TEXT + "\n点「打开验证页面」再试一次。")

    def open_page(self) -> None:
        """手动（重）开验证页：用于自动打开失败，或换一台设备操作。"""
        text = self.url_label.text()
        url = text.split("验证地址：", 1)[-1].strip() or LINK_URL
        ok = False
        try:
            ok = bool(self._opener(url))
        except Exception:  # noqa: BLE001
            ok = False
        self.status.setText(simple.WAITING_TEXT if ok else simple.OPEN_FAILED_TEXT)

    def _on_profile(self, profile: dict) -> None:
        auth = self.cfg.setdefault("auth", {})
        ms = auth.setdefault("microsoft", {})
        ms.update({
            "access_token": profile.get("access_token", ""),
            "refresh_token": profile.get("refresh_token", ""),
            "username": profile.get("name", ""),
            "uuid": profile.get("id", ""),
        })
        auth["mode"] = "microsoft"
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        self.status.setText("登录成功，正在保存账户…")
        if profile.get("name"):
            self.status.setText(f"登录成功，正在保存账户…（{profile.get('name')}）")
        if callable(self._on_success):
            try:
                self._on_success(profile)
            except Exception:  # noqa: BLE001
                pass
        self.accept()

    def _open_review_form(self) -> None:
        """打开微软的 Minecraft API 权限申请表单（官方 aka.ms 短链）。"""
        try:
            ok = bool(self._opener(simple.REVIEW_URL))
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            self.status.setText(simple.PERMISSION_TEXT + f"\n已尝试打开：{simple.REVIEW_URL}")
        else:
            self.status.setText(simple.PERMISSION_TEXT + f"\n请手动在浏览器打开：{simple.REVIEW_URL}")

    def _on_failed(self, exc) -> None:
        kind, text = simple.describe_error(exc if isinstance(exc, BaseException) else Exception(str(exc)))
        self.login_button.setEnabled(True)
        if kind in ("expired", "bad_code"):
            self.login_button.setText("重新生成验证码")
            self.code_label.setText("等待验证码…")
            self.copy_hint.setVisible(False)
        self.login_button.setVisible(True)
        self.review_button.setVisible(kind == "permission")
        self.status.setText(text)

    def cancel_login(self) -> None:
        self._cancel_event.set()
        self.login_button.setEnabled(True)
        self.status.setText(simple.ERROR_TEXT["cancelled"][1])
        self.reject()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        """一打开就自动开始（有应用 ID 时用户看不到额外按钮）。"""
        super().showEvent(event)
        if getattr(self, "_auto_started", False):
            return
        self._auto_started = True
        if simple.has_client_id(self.cfg):
            self.login_button.setVisible(False)
            QTimer.singleShot(0, self.start_login)
        else:
            self.expand_advanced(simple.FIRST_TIME_HINT)
            self.status.setText(simple.FIRST_TIME_HINT)
            self.login_button.setText("先填一次应用 ID（见下方高级选项）")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        self._cancel_event.set()
        super().closeEvent(event)

    # ---------------- 测试辅助 ----------------
    def wait_done(self, timeout_ms: int = 3000) -> bool:
        """测试用：等后台线程把结果送回来。"""
        from PySide6.QtTest import QTest

        waited = 0
        while self.isVisible() and waited < timeout_ms:
            QTest.qWait(20)
            waited += 20
            QApplication.processEvents()
        return not self.isVisible()
