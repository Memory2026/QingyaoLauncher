"""UI19 首页/启动台：三种账户入口 + 启动状态卡 + 最近日志。

布局一次构建，切页只显隐（QStackedWidget 常驻），数据通过信号刷新，不重建控件。
"""
from __future__ import annotations

import queue
import threading
import time
import uuid

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from .form_layout import grow_fields
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import branding
from .. import config as cfg_mod
from .. import i18n
from .. import launch_profile as lp
from .. import ui_text
from .. import external_auth, java_detect
from .. import launcher as game_launcher
from . import images
from . import services as svc
from .workers import TaskRunner

LOADER_LABELS = {"": "原版（Vanilla）", "fabric": "Fabric", "forge": "Forge",
                 "quilt": "Quilt", "neoforge": "NeoForge"}


def _grow_form_fields(form: QFormLayout) -> None:
    """表单字段铺满宽度（macOS 的 QFormLayout 默认不拉伸，详见 form_layout.py）。"""
    grow_fields(form)


class HomePage(QWidget):
    """首页：账户（离线/正版/外置）→ 启动；右侧为当前启动状态 + 日志。"""

    log_message = Signal(str)

    def __init__(self, cfg: dict, runner: TaskRunner, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self.cfg = cfg
        self.runner = runner
        self.proc = None
        self.log_queue: queue.Queue = queue.Queue()
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._drain_log_queue)
        self._timer.start(120)
        self.refresh_all()

    # ---------------- 构建 ----------------
    def _card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        if title:
            label = QLabel(title)
            label.setObjectName("CardTitle")
            layout.addWidget(label)
        return card, layout

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(12)
        hero_card, hero = self._card("")
        head = QHBoxLayout()
        # r8.0：账户卡头像按 r7.8 定稿三分支渲染（真实皮肤 → 官方 9 角色兜底 → 空白占位）
        self.avatar = QLabel()
        self.avatar.setFixedSize(80, 80)
        self.avatar.setObjectName("HeroLogo")
        self.avatar.setScaledContents(True)
        self.avatar_hint = QLabel("")
        self.avatar_hint.setObjectName("Muted")
        self.avatar_hint.setWordWrap(True)
        self._avatar_token = 0
        self._avatar_state = "empty"
        self._draw_avatar()
        head.addWidget(self.avatar)
        head_text = QVBoxLayout()
        # r8.5：头像右边那行大字（原来写品牌 Qingyao）改成**用户名**；
        # 品牌名在顶部导航左侧仍在，账户卡里不再重复一遍。
        self.hero_title = QLabel(ui_text.ACCT_NONE)
        self.hero_title.setObjectName("HeroTitle")
        # r8.4：第二行不再写「实例 …」（实例已在右侧「当前启动状态」里），改成登录态
        self.hero_sub = QLabel(ui_text.ACCT_NONE)
        self.hero_sub.setObjectName("Muted")
        # r8.5：用户名（= 当前角色名）直接写在大字标题上，不再单独占一行「角色：…」。
        # 中文名「青瑶」全界面只出现这一次：改到账户卡右下角署名，小号淡字，不再占角色名那一行
        self.cn_sign = QLabel(branding.APP_NAME_CN)
        self.cn_sign.setObjectName("BrandCN")
        head_text.addWidget(self.hero_title)
        head_text.addWidget(self.hero_sub)
        head_text.addWidget(self.avatar_hint)
        head.addLayout(head_text, 1)
        # 退出登录：有账户才点得动；离线账户退出=删除本机记录，正版/外置退出=清令牌
        self.logout_btn = QPushButton(ui_text.BTN_LOGOUT)
        self.logout_btn.setObjectName("Ghost")
        self.logout_btn.clicked.connect(self.on_logout)
        self.logout_btn.setVisible(False)
        head.addWidget(self.logout_btn, 0, Qt.AlignTop)
        hero.addLayout(head)
        sign_row = QHBoxLayout()
        sign_row.addStretch(1)
        sign_row.addWidget(self.cn_sign)
        hero.addLayout(sign_row)

        # r8.7：已保存账户列表 —— 之前只能看到当前这一个，多建的账户既看不见也删不掉
        hero.addWidget(self._build_account_list())

        mode_row = QHBoxLayout()
        self.mode_buttons: dict[str, QPushButton] = {}
        for key, text in (("offline", "离线登录"), ("microsoft", "正版登录"), ("external", "外置登录")):
            btn = QPushButton(text)
            btn.setObjectName("Mode")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _c=False, k=key: self.select_mode(k))
            self.mode_buttons[key] = btn
            mode_row.addWidget(btn)
        mode_row.addStretch(1)
        hero.addLayout(mode_row)

        self.mode_stack = QStackedWidget()
        self.mode_stack.addWidget(self._build_offline_form())
        self.mode_stack.addWidget(self._build_ms_form())
        self.mode_stack.addWidget(self._build_external_form())
        self._fit_mode_stack()
        hero.addWidget(self.mode_stack)
        # 三种登录表单高度不同（外置最长）。按当前表单收放高度，避免短表单底下空一大片白。
        self.mode_stack.currentChanged.connect(lambda _=0: self._fit_mode_stack())
        # UI19.11：账户卡高度贴合内容，不再被拉高留出大片空白（只调布局，不动颜色/圆角/文案）
        hero_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        left.addWidget(hero_card)

        action_card, action = self._card("启动")
        self.launch_btn = QPushButton("启动游戏")
        self.launch_btn.setObjectName("Primary")
        self.launch_btn.clicked.connect(self.on_launch)
        self.stop_btn = QPushButton("停止")
        self.stop_btn.setObjectName("Danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.on_stop)
        row = QHBoxLayout()
        row.addWidget(self.launch_btn, 2)
        row.addWidget(self.stop_btn, 1)
        action.addLayout(row)
        # r8.1 布局（按实机反馈改）：版本信息行直接贴在启动按钮下方，中间不再夹空白；
        # 「选择版本 / 版本设置」从信息行旁边挪到信息行下方，并放大一圈。
        self.foot_version = QLabel(ui_text.FOOT_VERSION_EMPTY)
        self.foot_loader = QLabel(ui_text.FOOT_LOADER_FMT.format(value=ui_text.LOADER_VANILLA))
        self.foot_memory = QLabel(ui_text.FOOT_MEMORY_FMT.format(mb=2048))
        info_row = QHBoxLayout()
        info_row.setSpacing(16)
        for label in (self.foot_version, self.foot_loader, self.foot_memory):
            label.setObjectName("FootInfo")
            info_row.addWidget(label)
        info_row.addStretch(1)
        action.addLayout(info_row)
        # 版本设置：真面板（版本名/版本号/加载器/目录/内存/Java），保存后 -Xmx 真生效
        # 顺序说明：用户 r8.2 实机看过之后要求「还是换回来」——恢复 r8.1 的排法：
        # **选择版本 在左、版本设置 在右**。位置（信息行下方）与尺寸（放大一档）不变。
        settings_row = QHBoxLayout()
        settings_row.setSpacing(10)
        self.version_select_btn = QPushButton("选择版本")
        self.version_select_btn.setObjectName("GhostLarge")
        self.version_select_btn.setMinimumHeight(40)
        self.version_select_btn.setMinimumWidth(128)
        self.version_select_btn.clicked.connect(self.open_version_select)
        self.version_settings_btn = QPushButton("版本设置")
        self.version_settings_btn.setObjectName("GhostLarge")
        self.version_settings_btn.setMinimumHeight(40)
        self.version_settings_btn.setMinimumWidth(128)
        self.version_settings_btn.clicked.connect(self.open_version_settings)
        settings_row.addWidget(self.version_select_btn)
        settings_row.addWidget(self.version_settings_btn)
        settings_row.addStretch(1)
        action.addLayout(settings_row)
        # 兼容旧引用：summary 指向版本那一行，避免其它代码 AttributeError
        self.summary = self.foot_version
        action_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        # 空白全部收到启动卡下面：上两块卡片往上贴，不再在账户卡与启动卡之间留一条空带
        left.addWidget(action_card)
        left.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(12)
        status_card, status = self._card("当前启动状态")
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        self.status_values: dict[str, QLabel] = {}
        rows = (("instance", "当前实例"), ("version", "游戏版本"), ("java", "Java"),
                ("memory", "内存"), ("state", "启动状态"))
        for row_index, (key, label) in enumerate(rows):
            name = QLabel(label)
            name.setObjectName("Muted")
            value = QLabel("—")
            self.status_values[key] = value
            grid.addWidget(name, row_index, 0)
            grid.addWidget(value, row_index, 1)
        grid.setColumnStretch(1, 1)
        status.addLayout(grid)
        right.addWidget(status_card)

        log_card, log_layout = self._card("最近日志")
        self.log_view = QPlainTextEdit()
        # 日志框底色由 QSS 画，不要再用 WA_OpaquePaintEvent：设了它 Qt 会跳过擦背景，
        # 离屏/首帧就会出现一块纯黑。
        # 日志框底色交给全局 QSS（跟着当前主题走，换主题自动变）。
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(180)
        log_layout.addWidget(self.log_view)
        # r8.7：一键分析最近一次崩溃（崩溃报告 > hs_err > latest.log）
        log_actions = QHBoxLayout()
        log_actions.addStretch(1)
        self.crash_btn = QPushButton("分析最近一次崩溃")
        self.crash_btn.setObjectName("Ghost")
        self.crash_btn.clicked.connect(self.analyze_crash)
        log_actions.addWidget(self.crash_btn)
        log_layout.addLayout(log_actions)
        right.addWidget(log_card, 1)
        outer.addLayout(left, 3)
        outer.addLayout(right, 2)

    def _fit_mode_stack(self) -> None:
        """把登录表单容器高度收到当前表单需要的高度（只调布局，不碰颜色/文案）。"""
        current = self.mode_stack.currentWidget()
        if current is None:
            return
        height = current.sizeHint().height()
        layout_ = current.layout()
        if layout_ is not None:
            # QFormLayout.sizeHint() 会漏算 addRow("", QHBoxLayout) 的行和自动换行的 QLabel，
            # 外置表单因此被裁掉最后两行（注册按钮看不见）。这里按真实行高合计兜底。
            total = 0
            for i in range(layout_.count()):
                item = layout_.itemAt(i)
                widget = item.widget()
                if widget is not None:
                    if not widget.isVisible():
                        continue
                    total += max(widget.sizeHint().height(), widget.minimumSizeHint().height())
                elif item.layout() is not None:
                    total += item.layout().sizeHint().height()
            total += layout_.spacing() * max(0, layout_.count() - 1)
            height = max(height, total)
        self.mode_stack.setFixedHeight(max(96, int(height) + 6))
        # 卡片高度要跟着重算，否则多出来的行会被卡片裁掉（r9.16 外置表单就是被裁的）
        card = self.mode_stack.parentWidget()
        while card is not None and card.objectName() != "Card":
            card = card.parentWidget()
        if card is not None:
            card.updateGeometry()
            card.adjustSize()

    def _build_offline_form(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        _grow_form_fields(form)
        self.offline_user = QLineEdit()
        self.offline_user.setPlaceholderText(ui_text.PLACEHOLDER_USERNAME)
        # r8.3：角色名/离线名只收英文、拼音、数字（可加下划线、连字符），3–16 位。
        # 输入框本身卡长度，非法字符就地提示，别等点了保存才在被日志里的一行字拦下。
        self.offline_user.setMaxLength(16)
        self.offline_user.setToolTip(ui_text.ROLE_NAME_RULE)
        self.offline_user.textChanged.connect(self._validate_offline_name)
        self.offline_error = QLabel("")
        self.offline_error.setObjectName("FieldError")
        self.offline_error.setWordWrap(True)
        self.offline_error.setVisible(False)
        self.offline_uuid = QLabel(i18n.tr("UUID：未生成"))
        self.offline_uuid.setObjectName("Muted")
        save = QPushButton("保存离线账户")
        save.clicked.connect(self.on_save_offline)
        form.addRow("用户名", self.offline_user)
        form.addRow("", self.offline_error)
        form.addRow("", self.offline_uuid)
        form.addRow("", save)
        return page

    def _validate_offline_name(self, text: str = "") -> bool:
        """角色名规则：只允许英文/拼音/数字 + 下划线/连字符，3–16 位。

        返回 ``True`` 表示可以用；空串不算错（还没输入，别一进界面就报红）。
        注意 ``str.isalnum()`` 对中文也返回 True，所以这里必须用 ASCII 正则，
        不能用 ``isalnum()`` —— 那会让「修竹泽」这种中文名通过。
        """
        name = str(text if text else self.offline_user.text()).strip()
        if not name:
            self.offline_error.setVisible(False)
            return False
        ok = bool(ui_text.ROLE_NAME_RE.fullmatch(name))
        if ok:
            self.offline_error.setVisible(False)
        elif len(name) < 3:
            self.offline_error.setText("角色名至少 3 位")
            self.offline_error.setVisible(True)
        elif not name.isascii():
            self.offline_error.setText("角色名只能用英文、拼音或数字（中文不支持）")
            self.offline_error.setVisible(True)
        else:
            self.offline_error.setText("只能用英文、拼音、数字和下划线、连字符")
            self.offline_error.setVisible(True)
        return ok

    def _build_ms_form(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        self.ms_status = QLabel(i18n.tr("未登录；点击下方按钮打开微软设备码登录。"))
        self.ms_status.setObjectName("Muted")
        self.ms_status.setWordWrap(True)
        self.ms_login_btn = QPushButton("登录微软账号")
        self.ms_login_btn.clicked.connect(self.on_ms_login)
        box.addWidget(self.ms_status)
        box.addWidget(self.ms_login_btn)
        box.addStretch(1)
        return page

    def _build_external_form(self) -> QWidget:
        """r9.16：外置页只留入口，表单进独立窗口（首页竖直空间不够放三条输入框）。"""
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        ext_cfg = (self.cfg.get("auth", {}) or {}).get("external", {}) or {}
        # 隐藏的兼容字段：老配置里有值，但界面上不再出现
        self.ext_server = QLineEdit(str(ext_cfg.get("server_url") or external_auth.DEFAULT_SERVER))
        self.ext_user = QLineEdit(str(ext_cfg.get("username") or ""))
        self.ext_password = QLineEdit()
        self.ext_password.setEchoMode(QLineEdit.Password)
        self.ext_agent = QLineEdit(str(ext_cfg.get("agent_jar") or ""))
        for hidden in (self.ext_server, self.ext_user, self.ext_password, self.ext_agent):
            hidden.setVisible(False)

        self.ext_status = QLabel(
            f"已登录：{ext_cfg.get('username')}（LittleSkin 皮肤站）" if ext_cfg.get("access_token")
            else "没账号就先注册一个，再点「登录皮肤站账号」填邮箱和密码。")
        self.ext_status.setObjectName("Muted")
        self.ext_status.setWordWrap(True)

        login = QPushButton("登录皮肤站账号")
        login.clicked.connect(self.on_external_login)
        self.ext_register_btn = QPushButton("去 LittleSkin 注册")
        self.ext_register_btn.setObjectName("Ghost")
        self.ext_register_btn.clicked.connect(lambda _c=False: self.open_register_page())
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(login)
        row.addWidget(self.ext_register_btn)
        row.addStretch(1)

        jar = external_auth.bundled_agent_jar()
        self.ext_jar_note = QLabel(
            "登录所需的注入器已随程序自带（authlib-injector 1.2.8），不用你另找文件。"
            if jar else "包内缺少 authlib-injector，皮肤站登录会失败：请重新下载完整压缩包。")
        self.ext_jar_note.setObjectName("Muted")
        self.ext_jar_note.setWordWrap(True)

        box.addWidget(self.ext_status)
        box.addLayout(row)
        box.addWidget(self.ext_jar_note)
        box.addStretch(1)
        return page

    def open_register_page(self) -> None:
        """打开 LittleSkin 注册页（浏览器）。"""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        ok = QDesktopServices.openUrl(QUrl(external_auth.REGISTER_URL))
        self._log(f"已尝试打开注册页：{external_auth.REGISTER_URL}"
                  + ("" if ok else "（系统没接住，手动复制到浏览器）"))

    # ---------------- 头像 ----------------
    def _placeholder_pixmap(self):
        """未登录账户的空白头像占位：灰底 + 低对比头肩轮廓（不是任何具体皮肤脸）。"""
        from PySide6.QtGui import QColor, QPainter, QPen

        from .theme import PALETTE

        size = 80
        pixmap = QPixmap(size, size)
        pixmap.fill(QColor(PALETTE["base_2"]))
        painter = QPainter(pixmap)
        pen = QPen(QColor(PALETTE["line_strong"]))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawEllipse(28, 16, 24, 24)
        painter.drawArc(20, 44, 40, 34, 0, 180 * 16)
        painter.drawRect(0, 0, size - 1, size - 1)
        painter.end()
        return pixmap

    def _draw_avatar(self) -> None:
        """按 services.head_pixmap 的三/四态画头像；有皮肤但没缓存时排队后台取。"""
        pixmap, info = svc.head_pixmap(self.cfg, 80)
        state = str(info.get("state") or "empty")
        self._avatar_state = state
        if state == "empty":
            self.avatar.setPixmap(self._placeholder_pixmap())
            self.avatar_hint.setText(i18n.tr("还没有账户，点下面的按钮创建第一个。"))
            return
        if state == "official":
            if pixmap.isNull():
                self.avatar.setPixmap(self._placeholder_pixmap())
            else:
                self.avatar.setPixmap(pixmap)
            self.avatar_hint.setText(str(info.get("text") or "官方初始头像"))
            return
        if state == "texture_cached":
            self.avatar.setPixmap(pixmap)
            self.avatar_hint.setText("当前账户皮肤头像")
            return
        # texture_pending：还没缓存，先显示官方兜底 + 排队后台下载
        official, official_info = svc.head_pixmap(
            {**self.cfg, "auth": {**(self.cfg.get("auth") or {}), "mode": "offline"}}, 80)
        self.avatar.setPixmap(self._placeholder_pixmap() if official.isNull() else official)
        self.avatar_hint.setText("皮肤头像加载中…（先显示官方初始头像）")
        self._fetch_avatar_async()

    def _fetch_avatar_async(self) -> None:
        """后台线程取真实皮肤并合成头像；同一时刻只排一次。"""
        if getattr(self, "_avatar_loading", False):
            return
        self._avatar_loading = True
        self._avatar_token += 1
        token = self._avatar_token
        cfg = self.cfg

        def work(_progress):
            return svc.fetch_skin_head(cfg, 80)

        def done(result):
            self._avatar_loading = False
            if token != self._avatar_token:
                return
            pixmap, note = result if isinstance(result, tuple) else (None, "未知结果")
            if pixmap is not None and not pixmap.isNull():
                self.avatar.setPixmap(pixmap)
                self.avatar_hint.setText("当前账户皮肤头像")
                self._avatar_state = "texture_cached"
            else:
                self.avatar_hint.setText(f"皮肤头像加载失败：{note}（显示官方初始头像）")
                self._avatar_state = "official"

        def failed(message: str) -> None:
            self._avatar_loading = False
            if token != self._avatar_token:
                return
            self.avatar_hint.setText(f"皮肤头像加载失败：{str(message).splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="avatar")

    def refresh_avatar(self) -> None:
        """账户变化后重画头像（清 token 让在途请求作废）。"""
        self._avatar_token += 1
        self._avatar_loading = False
        self._draw_avatar()

    # ---------------- 版本设置 / 选择版本 ----------------
    def _launch_item(self) -> dict:
        """把「当前启动版本」包装成版本设置面板要的条目（字段由 launch_profile 兜底）。"""
        version = str((self.cfg.get("launch") or {}).get("version") or "")
        loader = str((self.cfg.get("launch") or {}).get("loader") or "")
        game_dir = self._game_dir()
        raw = {"title": version or i18n.tr("默认实例"), "version_id": version or "",
               "loader": loader, "game_dir": game_dir, "kind": "version" if version else "instance"}
        item, _warns = lp.normalize_version_item(raw)
        return item

    def open_version_settings(self) -> None:
        """打开版本设置真面板（KeyError 'path' 已在 normalize_version_item 根治）。"""
        from .version_settings_dialog import VersionSettingsDialog

        item = self._launch_item()
        dialog = VersionSettingsDialog(self.cfg, item, self)
        dialog.exec()
        if getattr(dialog, "saved", False):
            self._log("版本设置已保存（内存/Java/JVM 已按本条目生效）")
            self.refresh_all()

    def open_version_select(self) -> None:
        from .version_select_dialog import VersionSelectDialog

        dialog = VersionSelectDialog(self.cfg, self)
        dialog.exec()
        chosen = str(getattr(dialog, "selected_version", "") or "")
        if chosen:
            self._log(f"启动版本已切换为 {chosen}")
            self.refresh_all()

    # ---------------- 数据 ----------------
    def _game_dir(self) -> str:
        try:
            return cfg_mod.get_active_instance(self.cfg).get("game_dir", "") or ""
        except Exception:  # noqa: BLE001
            return ""

    # ---------------- r8.7 已保存账户列表 ----------------
    def _build_account_list(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        self.account_list_title = QLabel("已保存的账户")
        self.account_list_title.setObjectName("CardTitle")
        layout.addWidget(self.account_list_title)
        self.account_list_body = QWidget()
        self.account_list_layout = QVBoxLayout(self.account_list_body)
        self.account_list_layout.setContentsMargins(0, 0, 0, 0)
        self.account_list_layout.setSpacing(4)
        layout.addWidget(self.account_list_body)
        return card

    def _accounts(self) -> list[dict]:
        rows = []
        for acc in (self.cfg.get("auth", {}) or {}).get("accounts") or []:
            name = str(acc.get("name") or "").strip()
            uuid_text = str(acc.get("uuid") or "").strip()
            if not name and not uuid_text:
                continue  # 退出登录后留下的空占位不列
            rows.append(acc)
        return rows

    def _account_signature(self) -> tuple:
        rows = []
        active_id = str((self.cfg.get("auth", {}) or {}).get("active_account_id") or "")
        for acc in self._accounts():
            rows.append((str(acc.get("id") or ""), str(acc.get("name") or ""),
                         str(acc.get("mode") or ""), str(acc.get("id") or "") == active_id))
        return tuple(rows)

    def refresh_account_list(self, force: bool = False) -> None:
        """重画账户列表：几条账户都列出来，各自能切换 / 删除 / 退出。

        只有账户集合或当前账户变了才重建控件 —— 切页时反复重建会让控件数一直涨。
        """
        signature = self._account_signature()
        if not force and signature == getattr(self, "_accounts_signature", None):
            self.account_list_title.setText(i18n.tpl("已保存的账户（{count}）", count=len(signature)))
            return
        self._accounts_signature = signature
        while self.account_list_layout.count():
            item = self.account_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        accounts = self._accounts()
        self.account_list_title.setText(i18n.tpl("已保存的账户（{count}）", count=len(accounts)))
        active_id = str((self.cfg.get("auth", {}) or {}).get("active_account_id") or "")
        active_name = str((svc.active_account(self.cfg) or {}).get("name") or "")
        if not accounts:
            empty = QLabel("还没有账户。在下面选一种登录方式创建第一个。")
            empty.setObjectName("Muted")
            self.account_list_layout.addWidget(empty)
            return
        for acc in accounts:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            name = str(acc.get("name") or "")
            kind = str(acc.get("mode") or acc.get("auth_type") or "offline")
            is_active = (str(acc.get("id") or "") == active_id) or (name and name == active_name)
            label = QLabel(f"{name}　{ui_text.ACCT_KIND.get(kind, kind)}")
            label.setObjectName("StatusText")
            row_layout.addWidget(label, 1)
            if is_active:
                badge = QLabel("当前")
                badge.setObjectName("Muted")
                row_layout.addWidget(badge)
            else:
                switch = QPushButton("切换")
                switch.setObjectName("Ghost")
                switch.clicked.connect(lambda _c=False, a=dict(acc): self._switch_account(a))
                row_layout.addWidget(switch)
            remove = QPushButton("删除" if kind == "offline" else ui_text.BTN_LOGOUT)
            remove.setObjectName("Ghost")
            remove.clicked.connect(lambda _c=False, a=dict(acc): self._remove_account(a))
            row_layout.addWidget(remove)
            self.account_list_layout.addWidget(row)

    def _switch_account(self, acc: dict) -> None:
        auth = self.cfg.setdefault("auth", {})
        auth["active_account_id"] = str(acc.get("id") or "")
        kind = str(acc.get("mode") or "offline")
        auth["mode"] = kind
        if kind == "offline":
            auth["offline_username"] = str(acc.get("name") or "")
            auth["offline_uuid"] = str(acc.get("uuid") or "")
        cfg_mod.save_config(self.cfg)
        self._log(f"已切到账户：{acc.get('name')}")
        self.refresh_all()

    def _remove_account(self, acc: dict) -> bool:
        """删/退一条账户：离线=从本机删除记录；正版/外置=清令牌、条目清空。"""
        name = str(acc.get("name") or "")
        kind = str(acc.get("mode") or "offline")
        from PySide6.QtWidgets import QMessageBox

        offline = name and kind == "offline"
        text = (ui_text.LOGOUT_OFFLINE_FMT if offline else ui_text.LOGOUT_ONLINE_FMT).format(name=name)
        box = QMessageBox(self)
        box.setWindowTitle(ui_text.LOGOUT_TITLE)
        box.setText(text)
        box.setIcon(QMessageBox.Question)
        yes = box.addButton("删除" if offline else ui_text.BTN_LOGOUT, QMessageBox.AcceptRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return False
        auth = self.cfg.setdefault("auth", {})
        acc_id = str(acc.get("id") or "")
        is_active = acc_id and acc_id == str(auth.get("active_account_id") or "")
        if kind == "offline":
            auth["accounts"] = [a for a in (auth.get("accounts") or [])
                                if str(a.get("id") or "") != acc_id]
            if is_active or str(auth.get("offline_username") or "") == name:
                auth["offline_username"] = ""
                auth["offline_uuid"] = ""
                auth["active_account_id"] = ""
                self.offline_user.clear()
                self.offline_uuid.setText(ui_text.UUID_EMPTY)
            self._log(f"已删除本机离线账户：{name}")
        else:
            for item in auth.get("accounts") or []:
                if str(item.get("id") or "") == acc_id:
                    item.update({"name": "", "uuid": "", "logged_in": False})
            if kind == "microsoft" or "microsoft" in str(acc.get("auth_type") or ""):
                (auth.setdefault("microsoft", {})).update(
                    {"access_token": "", "refresh_token": "", "username": "", "uuid": ""})
            else:
                (auth.setdefault("external", {})).update(
                    {"access_token": "", "client_token": "", "username": "", "uuid": ""})
            auth["active_account_id"] = ""
            self._log(f"已退出账户：{name}")
        cfg_mod.save_config(self.cfg)
        self.refresh_all()
        return True

    # ---------------- r8.7 崩溃分析 ----------------
    def analyze_crash(self) -> None:
        """扫最近一份崩溃报告/日志，把命中的已知原因和建议列出来。"""
        from PySide6.QtWidgets import QMessageBox

        from .. import crash_analysis

        game_dir = ""
        try:
            game_dir = cfg_mod.get_active_instance(self.cfg).get("game_dir", "") or ""
        except Exception:  # noqa: BLE001
            game_dir = ""
        result = crash_analysis.analyze(game_dir)
        text = crash_analysis.summary_text(result)
        self._log(text.splitlines()[0] if text else "")
        box = QMessageBox(self)
        box.setWindowTitle("崩溃分析")
        box.setText(result.get("message") or "没有结果")
        box.setDetailedText(text)
        box.setIcon(QMessageBox.Information)
        box.exec()

    def _memory(self) -> int:
        try:
            return int(self.cfg.get("launch", {}).get("memory_mb", 2048) or 2048)
        except Exception:  # noqa: BLE001
            return 2048

    def refresh_all(self) -> None:
        """切回首页时调用：只刷新只读状态，不改写用户已输入的表单。"""
        self.refresh_account_list()
        inst = cfg_mod.get_active_instance(self.cfg)
        acc = cfg_mod.get_active_account(self.cfg)
        auth = self.cfg.get("auth", {}) or {}
        # r9.16：以"用户选的登录方式"为准。以前优先用当前账户的 mode，
        # 导致有离线账户时点「外置登录」会被立刻拉回离线表单，皮肤站根本登不进去。
        mode = auth.get("mode") or (acc or {}).get("mode") or "offline"
        self.select_mode(mode, sync_only=True)
        # 标题固定是产品名 Qingyao；当前账户/实例放在下面两行，不拼长名字
        self.hero_title.setText(branding.APP_NAME)
        acc_now = svc.active_account(self.cfg) or {}
        kind = str(acc_now.get("mode") or acc_now.get("auth_type") or "")
        sub_text = ui_text.acct_sub(kind, str(acc_now.get("name") or ""))
        self.hero_sub.setText(i18n.tr(sub_text if sub_text != ui_text.ACCT_NONE else ui_text.HERO_NO_ACCOUNT))
        self.logout_btn.setVisible(bool(str(acc_now.get("name") or "").strip()))
        # 大字标题 = 用户名（= 当前角色名）；没有账户时写「未登录」，并把指引放在副行
        role_name = str((svc.active_account(self.cfg) or {}).get("name") or "").strip()
        if role_name:
            self.hero_title.setText(role_name)
            self.hero_title.setToolTip(f"当前账户的用户名 / 角色名：{role_name}")
        else:
            self.hero_title.setText(i18n.tr(ui_text.ACCT_NONE))
            self.hero_title.setToolTip("还没有账户：先在下面选一种登录方式（离线/正版/外置）")
        version = self.cfg.get("launch", {}).get("version") or ""
        loader = self.cfg.get("launch", {}).get("loader") or ""
        self.foot_version.setText(
            i18n.tpl(ui_text.FOOT_VERSION_FMT, value=version) if version
            else i18n.tpl(ui_text.FOOT_VERSION_EMPTY))
        self.foot_loader.setText(
            i18n.tpl(ui_text.FOOT_LOADER_FMT,
                     value=i18n.tr(LOADER_LABELS.get(loader, loader or ui_text.LOADER_VANILLA))))
        settings = lp.resolve_launch_settings(self.cfg, self._launch_item())
        self._launch_settings = settings
        self.foot_memory.setText(i18n.tpl(ui_text.FOOT_MEMORY_FMT, mb=settings["memory_mb"]))
        self.status_values["instance"].setText(
            i18n.tpl("{name}（{id}）", name=inst.get("name", "—"), id=inst.get("id", "default")))
        self.status_values["version"].setText(version or "—")
        self.status_values["java"].setText(self._java_text())
        self.status_values["memory"].setText(
            i18n.tpl("{mb} MB（{src}）", mb=settings["memory_mb"],
                     src=i18n.tr(str(settings["sources"].get("memory_mb", "默认值")))))
        self.status_values["state"].setText(i18n.tr("运行中") if self.proc is not None else i18n.tr("未启动"))
        self.status_values["state"].setObjectName("StatusOk" if self.proc is not None else "Muted")
        self.offline_user.setText(auth.get("offline_username") or "") if not self.offline_user.hasFocus() else None
        ms = auth.get("microsoft", {}) or {}
        self.ms_status.setText(f"已登录：{ms.get('username')}（微软正版）" if ms.get("access_token")
                               else "未登录；点击下方按钮打开微软设备码登录。")
        ext = auth.get("external", {}) or {}
        if not self.ext_server.hasFocus():
            self.ext_server.setText(ext.get("server_url", "") or external_auth.DEFAULT_SERVER)
        if not self.ext_user.hasFocus():
            self.ext_user.setText(ext.get("username", "") or "")
        if not self.ext_agent.hasFocus():
            self.ext_agent.setText(ext.get("agent_jar", "") or "")
        self.ext_status.setText(f"已登录：{ext.get('username')}（LittleSkin 皮肤站）" if ext.get("access_token")
                                else "没账号就先注册一个，再回来填邮箱和密码。")
        self.launch_btn.setEnabled(self.proc is None)
        self.stop_btn.setEnabled(self.proc is not None)
        self._draw_avatar()

    def _java_text(self) -> str:
        path = self.cfg.get("launch", {}).get("java_path") or ""
        if path:
            return path
        try:
            version = str(self.cfg.get("launch", {}).get("version") or "")
            found = java_detect.auto_java_for_version(self._game_dir(), version) or {}
        except Exception:  # noqa: BLE001
            found = {}
        path = str(found.get("path") or "")
        if path:
            return f"{path}（Java {found.get('major')}，自动探测）"
        return i18n.tr("未检测到（可在设置中指定）")

    def select_mode(self, mode: str, sync_only: bool = False) -> None:
        if mode not in ("offline", "microsoft", "external"):
            mode = "offline"
        index = {"offline": 0, "microsoft": 1, "external": 2}[mode]
        for key, btn in self.mode_buttons.items():
            btn.setChecked(key == mode)
        self.mode_stack.setCurrentIndex(index)
        if sync_only:
            return
        self.cfg.setdefault("auth", {})["mode"] = mode
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        self.refresh_all()

    # ---------------- 账户 ----------------
    def on_save_offline(self) -> None:
        name = self.offline_user.text().strip()
        if not ui_text.ROLE_NAME_RE.fullmatch(name):
            # 与输入框里的就地提示同一套规则：英文 / 拼音 / 数字，3–16 位
            self._validate_offline_name(name)
            self.offline_error.setVisible(True)
            self._log(ui_text.ROLE_NAME_RULE)
            return
        auth = self.cfg.setdefault("auth", {})
        auth["mode"] = "offline"
        auth["offline_username"] = name
        auth["offline_uuid"] = auth.get("offline_uuid") or uuid.uuid4().hex
        self.offline_uuid.setText(f"UUID：{auth['offline_uuid']}")
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self._log(f"保存配置失败：{exc}")
            return
        self._log(f"已保存离线账户：{name}")
        self.refresh_all()

    # ---------------- 退出登录 / 删除离线账户 ----------------
    def on_logout(self, ask: bool = True) -> bool:
        """退出当前账户。

        规则（用户 r8.4 定稿）：
        - 离线账户：退出 = **从本机删除**这条离线记录（名字、uuid、账户条目一起清），
          之后需要重新创建；因此默认弹一次确认。
        - 正版 / 外置账户：退出 = 清掉令牌，账户条目保留为「未登录」占位。
        返回 ``True`` 表示真的退出了。
        """
        acc = svc.active_account(self.cfg) or {}
        name = str(acc.get("name") or "").strip()
        kind = str(acc.get("mode") or acc.get("auth_type") or "")
        if not name:
            self._log("当前没有已登录的账户。")
            return False
        offline = kind == "offline" or "offline" in str(acc.get("auth_type") or "")
        if ask:
            from PySide6.QtWidgets import QMessageBox

            text = (ui_text.LOGOUT_OFFLINE_FMT if offline else ui_text.LOGOUT_ONLINE_FMT).format(name=name)
            box = QMessageBox(self)
            box.setWindowTitle(ui_text.LOGOUT_TITLE)
            box.setText(text)
            box.setIcon(QMessageBox.Question)
            yes = box.addButton(ui_text.BTN_LOGOUT, QMessageBox.AcceptRole)
            box.addButton("取消", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return False

        auth = self.cfg.setdefault("auth", {})
        acc_id = str(acc.get("id") or "")
        if offline:
            # 1) 清离线字段 2) 从账户列表里删掉这条 3) 活动账户置空
            auth["offline_username"] = ""
            auth["offline_uuid"] = ""
            accounts = [a for a in (auth.get("accounts") or [])
                        if not (str(a.get("id") or "") == acc_id
                                or (str(a.get("mode") or "") == "offline"
                                    and str(a.get("name") or "").strip() == name))]
            auth["accounts"] = accounts
            auth["active_account_id"] = ""
            self.offline_user.clear()
            self.offline_uuid.setText(ui_text.UUID_EMPTY)
            self.offline_error.setVisible(False)
            self._log(f"已删除本机离线账户：{name}")
        else:
            if kind == "microsoft" or "microsoft" in str(acc.get("auth_type") or ""):
                ms = auth.setdefault("microsoft", {})
                ms.update({"access_token": "", "refresh_token": "", "username": "", "uuid": ""})
                self.ms_status.setText(i18n.tr("未登录；点击下方按钮打开微软设备码登录。"))
            else:
                ext = auth.setdefault("external", {})
                ext.update({"access_token": "", "client_token": "", "profile_uuid": "", "uuid": ""})
                self.ext_status.setText("没账号就先注册一个，再回来填邮箱和密码。")
            # 条目保留但置为「未登录占位」：名字/uuid 一起清掉，
            # 否则 get_active_account 会把 accounts[0] 当成当前账户，界面还显示旧名字。
            for item in (auth.get("accounts") or []):
                if str(item.get("id") or "") == acc_id:
                    item["name"] = ""
                    item["uuid"] = ""
                    item["logged_in"] = False
            auth["active_account_id"] = ""
            self._log(f"已退出登录：{name}")
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self._log(f"保存配置失败：{exc}")
        self.refresh_all()
        return True

    def on_external_login(self) -> None:
        from .external_login import ExternalLoginDialog

        dialog = ExternalLoginDialog(self.cfg, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        payload = dialog.payload()
        server = str(payload.get("server") or "").strip()
        user = str(payload.get("user") or "").strip()
        password = str(payload.get("password") or "")
        if not (server and user and password):
            self._log("外置登录需要服务器地址、用户名与密码。")
            return
        self.ext_server.setText(server)
        self.ext_user.setText(user)
        self.ext_status.setText("登录中…")

        def work(_progress):
            result = external_auth.login_and_store(
                self.cfg, server, user, password, agent_hint=self.ext_agent.text())
            return result

        def done(result):
            ok, message, entry = result if isinstance(result, tuple) else (False, "登录返回异常", {})
            if not ok:
                self.ext_status.setText(str(message))
                self._log(f"外置登录失败：{message}")
                return
            try:
                cfg_mod.save_config(self.cfg)
            except Exception:  # noqa: BLE001
                pass
            self.ext_status.setText(str(message))
            self._log(str(message))
            self.refresh_all()

        def failed(message: str) -> None:
            low = (message or "").lower()
            if "403" in low or "forbidden" in low:
                hint = "账号或密码不对。还没注册过就先点「去 LittleSkin 注册」。"
            elif "timed out" in low or "timeout" in low or "connection" in low:
                hint = "连不上皮肤站：检查网络或代理后再试。"
            elif "404" in low:
                hint = "服务器地址不对：LittleSkin 要填 https://littleskin.cn/api/yggdrasil"
            else:
                hint = "登录失败，详情见日志。"
            self.ext_status.setText(hint)
            self._log(f"外置登录失败：{message.splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="external-login")

    def on_ms_login(self) -> None:
        """UI19.4：一个按钮 → 浏览器登录。技术细节（应用 ID/租户）收进「高级选项」。"""
        from .ms_login import MicrosoftLoginDialog

        dialog = MicrosoftLoginDialog(self.cfg, parent=self, on_success=self._on_ms_profile)
        dialog.exec()

    def _on_ms_profile(self, profile: dict) -> None:
        self.ms_status.setText(f"已登录：{profile.get('name')}（微软正版）")
        self._log(f"微软账户已登录：{profile.get('name')}")
        self.refresh_all()

    def _legacy_on_ms_login(self) -> None:
        """旧的内联设备码流程，保留作回退参考（正常路径不再调用）。"""
        client_id = (self.cfg.get("auth", {}).get("microsoft", {}) or {}).get("client_id", "")
        if not client_id:
            self._log("未配置微软 client_id：请先在设置页填写 Azure 应用 ID。")
            return
        self.ms_status.setText("正在请求设备码…")

        def work(progress):
            from .. import ms_auth

            code = ms_auth.request_device_code(client_id)
            progress(0, 0, f"请在浏览器打开 {code.get('verification_uri')} 并输入代码 {code.get('user_code')}")
            token = ms_auth.poll_device_code_token(
                client_id, code["device_code"], int(code.get("interval", 5)),
                int(code.get("expires_in", 900)),
                status_callback=lambda text: progress(0, 0, str(text)),
            )
            profile = ms_auth.complete_minecraft_profile_from_msa(
                token.get("access_token", ""), token.get("refresh_token", ""))
            return profile

        def on_progress(_cur, _total, text):
            if text:
                self.ms_status.setText(text)

        def done(profile):
            auth = self.cfg.setdefault("auth", {})
            ms = auth.setdefault("microsoft", {})
            ms.update({"access_token": profile.get("access_token", ""),
                       "refresh_token": profile.get("refresh_token", ""),
                       "username": profile.get("name", ""), "uuid": profile.get("id", "")})
            auth["mode"] = "microsoft"
            try:
                cfg_mod.save_config(self.cfg)
            except Exception:  # noqa: BLE001
                pass
            self.ms_status.setText(f"已登录：{profile.get('name')}（微软正版）")
            self._log(f"微软账户已登录：{profile.get('name')}")
            self.refresh_all()

        def failed(message: str) -> None:
            self.ms_status.setText("登录失败，详情见日志。")
            self._log(f"微软登录失败：{message.splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, on_progress=on_progress, label="ms-login")

    # ---------------- 启动 / 停止 ----------------
    def on_launch(self, server: str = "", port: int = 0) -> None:
        """启动游戏。``server`` / ``port`` 非空时追加 ``--server/--port`` 直连进服。"""
        version = (self.cfg.get("launch", {}).get("version") or "")
        if not version:
            self._log("请先在「游戏版本下载」页选择或安装一个版本。")
            return
        game_dir = self._game_dir()
        auth = self.cfg.get("auth", {}) or {}
        acc = cfg_mod.get_active_account(self.cfg)
        username = (acc or {}).get("name") or auth.get("offline_username") or "Player"
        uuid_value = (acc or {}).get("uuid") or auth.get("offline_uuid") or uuid.uuid4().hex
        settings = getattr(self, "_launch_settings", None) or \
            lp.resolve_launch_settings(self.cfg, self._launch_item())
        jvm = str(settings.get("jvm_arguments") or "").split()
        java_path = str(settings.get("java_path") or "")
        if not java_path:
            # 没手动指定时按版本要求自动挑 Java（macOS 上 PATH 里的 java 可能只是个壳/根本没装）
            try:
                auto = java_detect.auto_java_for_version(game_dir, version) or {}
                java_path = str(auto.get("path") or "")
            except Exception:  # noqa: BLE001 - 探测失败就让 mclib 用默认 java
                java_path = ""
        memory_mb = int(settings.get("memory_mb") or self._memory())
        self.status_values["state"].setText("启动中…")
        try:
            options = game_launcher.build_options(
                auth, username, uuid_value, game_dir, java_path, memory_mb, jvm, version)
            command = game_launcher.post_process_command(
                game_launcher.build_command(version, game_dir, options), auth)
            command = game_launcher.normalize_command(command)
            if server:
                # mclib 不一定认 server 选项，这里统一在命令尾部追加，行为可控
                command = list(command) + ["--server", str(server)]
                if port:
                    command += ["--port", str(int(port))]
                self._log(f"直连服务器：{server}:{port or 25565}")
            self.proc = game_launcher.launch_game(command, game_dir, self.log_queue)
        except Exception as exc:  # noqa: BLE001
            self.status_values["state"].setText("启动失败")
            self._log(f"启动失败：{type(exc).__name__}: {exc}")
            self.proc = None
        else:
            self.status_values["state"].setText("运行中")
            self._log(f"已启动 {version}（PID {self.proc.pid}；{memory_mb} MB → -Xmx{memory_mb}m）")
        self.refresh_all()

    def on_stop(self) -> None:
        if self.proc is None:
            return
        try:
            _launcher.stop_process(self.proc)
            self._log("已请求停止游戏进程。")
        except Exception as exc:  # noqa: BLE001
            self._log(f"停止失败：{type(exc).__name__}: {exc}")
        self.proc = None
        self.refresh_all()

    # ---------------- 日志 ----------------
    def _drain_log_queue(self) -> None:
        drained = 0
        while drained < 200:
            try:
                item = self.log_queue.get_nowait()
            except queue.Empty:
                break
            drained += 1
            text = item if isinstance(item, str) else str(item)
            self._log(text)
        if self.proc is not None and self.proc.poll() is not None:
            self._log(f"游戏进程已退出（返回码 {self.proc.returncode}）")
            self.proc = None
            self.refresh_all()

    def _log(self, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{stamp}] {text}")
        self.log_message.emit(text)

    def close_cleanly(self) -> None:
        self._timer.stop()
