"""联机页：局域网一键进服、樱花穿透（SakuraFrp）、第三方联机平台入口。

三条路各管一段，界面里写清楚「哪条现在就能用、哪条要你先准备东西」：
1. 同一 WiFi 里有人开「对局域网开放」→ 点扫描就能看见房间 → 选一个直接进服。
2. 异地的朋友 → 用樱花穿透（需要你的 frpc 和访问密钥），穿透起来后把节点地址给朋友。
3. 陶瓦联机 / 樱花联机 / OpenFrp 这类平台 → 给入口按钮，房间码填进来就能直连。
"""

from __future__ import annotations

import sys
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .. import media_keys, netplay


class MultiplayerPage(QWidget):
    """联机页主控件。"""

    #: 要用某个地址启动游戏（host, port）
    join_requested = Signal(str, int)
    #: 写进日志
    log_message = Signal(str)

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.rooms: list[netplay.LanRoom] = []
        self._scanning = False
        self.frp = netplay.FrpProcess(on_line=self._on_frp_line)
        self._build_ui()

    # ---------------- 布局 ----------------
    def _card(self, title: str, desc: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("CardTitle")
        layout.addWidget(head)
        if desc:
            note = QLabel(desc)
            note.setObjectName("Muted")
            note.setWordWrap(True)
            layout.addWidget(note)
        return card, layout

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 8)
        outer.setSpacing(8)

        title = QLabel("联机")
        title.setObjectName("PageTitle")
        outer.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        holder.setObjectName("Page")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 8, 8)
        column.setSpacing(12)

        column.addWidget(self._build_lan_card())
        column.addWidget(self._build_frp_card())
        column.addWidget(self._build_platform_card())
        column.addStretch(1)

        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

    # ---------------- 局域网 ----------------
    def _build_lan_card(self) -> QFrame:
        card, layout = self._card(
            "同一 WiFi 一键进服",
            "朋友在游戏里「对局域网开放」之后，点扫描就能看见他的世界，选中点「加入」直接进，"
            "不用手动记 IP。扫描只在本机监听游戏广播，不上传任何东西。",
        )
        row = QHBoxLayout()
        self.scan_btn = QPushButton("扫描局域网房间")
        self.scan_btn.setObjectName("Ghost")
        row.addWidget(self.scan_btn)
        self.lan_status = QLabel("还没扫过。")
        self.lan_status.setObjectName("Muted")
        self.lan_status.setWordWrap(True)
        row.addWidget(self.lan_status, 1)
        layout.addLayout(row)

        self.room_list = QListWidget()
        self.room_list.setMinimumHeight(120)
        self.room_list.setMaximumHeight(160)
        layout.addWidget(self.room_list)

        join_row = QHBoxLayout()
        self.join_btn = QPushButton("加入选中的房间")
        self.join_btn.setObjectName("Ghost")
        join_row.addWidget(self.join_btn)
        join_row.addStretch(1)
        layout.addLayout(join_row)

        manual = QGridLayout()
        manual.setHorizontalSpacing(10)
        manual.setVerticalSpacing(6)
        manual.addWidget(QLabel("手动地址"), 0, 0)
        self.addr_edit = QLineEdit()
        self.addr_edit.setPlaceholderText("例如 192.168.1.8:25565 或 mc.example.com")
        manual.addWidget(self.addr_edit, 0, 1)
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText("端口 25565")
        self.port_edit.setFixedWidth(120)
        manual.addWidget(self.port_edit, 0, 2)
        self.connect_btn = QPushButton("直连启动")
        self.connect_btn.setObjectName("Ghost")
        manual.addWidget(self.connect_btn, 0, 3)
        manual.setColumnStretch(1, 1)
        layout.addLayout(manual)

        mine = QHBoxLayout()
        mine.setSpacing(8)
        self.my_addr = QLabel("")
        self.my_addr.setObjectName("Muted")
        self.my_addr.setWordWrap(True)
        mine.addWidget(self.my_addr, 1)
        self.copy_btn = QPushButton("复制我的地址")
        self.copy_btn.setObjectName("Ghost")
        mine.addWidget(self.copy_btn)
        layout.addLayout(mine)

        self.scan_btn.clicked.connect(self.scan_lan)
        self.join_btn.clicked.connect(self.join_selected)
        self.connect_btn.clicked.connect(self.connect_manual)
        self.room_list.itemDoubleClicked.connect(lambda _i: self.join_selected())
        self.copy_btn.clicked.connect(self.copy_my_address)
        self._refresh_my_address()
        return card

    def _refresh_my_address(self) -> None:
        """把「我开房，别人该填什么」直接写出来。"""
        ip = netplay.local_ip()
        if ip:
            self._my_address = f"{ip}:{netplay.DEFAULT_GAME_PORT}"
            self.my_addr.setText(
                f"我开房时，朋友在这台机器上填：{self._my_address}"
                "（你得先在游戏里「对局域网开放」，或在版本里开一个服务端）")
        else:
            self._my_address = ""
            self.my_addr.setText("没拿到本机的局域网地址（可能没连 WiFi/网线）。")

    def copy_my_address(self) -> None:
        if not getattr(self, "_my_address", ""):
            self._refresh_my_address()
        if not self._my_address:
            self.lan_status.setText("没拿到本机地址，复制不了。")
            return
        try:
            from PySide6.QtWidgets import QApplication

            QApplication.clipboard().setText(self._my_address)
            self.lan_status.setText(f"已复制 {self._my_address}，发给朋友让他填进「手动地址」。")
        except Exception as exc:  # noqa: BLE001
            self.lan_status.setText(f"复制失败：{type(exc).__name__}")

    def scan_lan(self) -> None:
        if self._scanning:
            return
        self._scanning = True
        self.scan_btn.setEnabled(False)
        self.lan_status.setText("正在扫（等 3 秒）…")

        def work() -> None:
            rooms = netplay.scan_lan(3.0)
            # 回到主线程再改界面
            from PySide6.QtCore import QMetaObject, Q_ARG, Qt as _Qt

            QMetaObject.invokeMethod(
                self, "_apply_rooms", _Qt.QueuedConnection, Q_ARG(list, rooms))

        threading.Thread(target=work, daemon=True).start()

    def _apply_rooms(self, rooms: list) -> None:  # 由 invokeMethod 调用
        self._scanning = False
        self.scan_btn.setEnabled(True)
        self.rooms = list(rooms or [])
        self.room_list.clear()
        for room in self.rooms:
            item = QListWidgetItem(room.title())
            item.setData(Qt.UserRole, (room.host, room.port))
            self.room_list.addItem(item)
        if self.rooms:
            self.room_list.setCurrentRow(0)
            self.lan_status.setText(f"扫到 {len(self.rooms)} 个房间，选一个点「加入」。")
        else:
            self.lan_status.setText(
                "没扫到房间。确认对方已经「对局域网开放」、你和他在同一个 WiFi；"
                "也可以用下面的手动地址直连。")

    def join_selected(self) -> None:
        item = self.room_list.currentItem()
        if item is None:
            self.lan_status.setText("先扫一下、选中一个房间。")
            return
        host, port = item.data(Qt.UserRole)
        self.launch(host, int(port))

    def connect_manual(self) -> None:
        text = self.addr_edit.text().strip()
        port_text = self.port_edit.text().strip()
        try:
            host, port = netplay.split_address(text)
            if port_text:
                port = int(port_text)
        except (ValueError, TypeError) as exc:
            self.lan_status.setText(f"地址填得不对：{exc}")
            return
        self.launch(host, port)

    def launch(self, host: str, port: int) -> None:
        """交给主窗口启动游戏（带 --server / --port）。"""
        if not host:
            return
        self.log_message.emit(f"[联机] 准备连 {host}:{port}")
        self.join_requested.emit(host, int(port))

    # ---------------- 樱花穿透 ----------------
    def _build_frp_card(self) -> QFrame:
        card, layout = self._card(
            "樱花穿透（SakuraFrp）· 异地联机",
            "同一 WiFi 用不上的时候走这条：樱花面板里建一条 TCP 隧道指向本机 25565，"
            "拿到「访问密钥 + 隧道 ID」填进来，点启动就会跑 frpc；成功后把面板给的"
            "「节点地址:远程端口」发给朋友，他在手动地址里填就能进。",
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.addWidget(QLabel("frpc 路径"), 0, 0)
        self.frp_exe = QLineEdit()
        self.frp_exe.setPlaceholderText("留空则自动在 PATH 和当前目录找 frpc" if sys.platform == "darwin" else "留空则自动在 PATH 和当前目录找 frpc.exe")
        grid.addWidget(self.frp_exe, 0, 1)
        detect = QPushButton("自动找")
        detect.setObjectName("Ghost")
        detect.clicked.connect(self.detect_frpc)
        grid.addWidget(detect, 0, 2)

        grid.addWidget(QLabel("访问密钥"), 1, 0)
        self.frp_token = QLineEdit()
        self.frp_token.setPlaceholderText("樱花面板 → 访问密钥")
        self.frp_token.setEchoMode(QLineEdit.Password)
        grid.addWidget(self.frp_token, 1, 1)

        grid.addWidget(QLabel("隧道 ID"), 2, 0)
        self.frp_tunnel = QLineEdit()
        self.frp_tunnel.setPlaceholderText("面板里隧道右边那串数字")
        grid.addWidget(self.frp_tunnel, 2, 1)

        grid.addWidget(QLabel("额外参数"), 3, 0)
        self.frp_extra = QLineEdit()
        self.frp_extra.setPlaceholderText("可选，例如 -u 用户名；以面板给的启动命令为准")
        grid.addWidget(self.frp_extra, 3, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        row = QHBoxLayout()
        self.frp_start = QPushButton("启动穿透")
        self.frp_start.setObjectName("Ghost")
        row.addWidget(self.frp_start)
        self.frp_stop = QPushButton("停止")
        self.frp_stop.setObjectName("Ghost")
        self.frp_stop.setEnabled(False)
        row.addWidget(self.frp_stop)
        self.frp_status = QLabel("")
        self.frp_status.setObjectName("Muted")
        self.frp_status.setWordWrap(True)
        row.addWidget(self.frp_status, 1)
        layout.addLayout(row)

        self.frp_log = QLabel("")
        self.frp_log.setObjectName("Muted")
        self.frp_log.setWordWrap(True)
        layout.addWidget(self.frp_log)

        self.frp_start.clicked.connect(self.start_frp)
        self.frp_stop.clicked.connect(self.stop_frp)
        return card

    def detect_frpc(self) -> None:
        path = netplay.find_frpc()
        if path:
            self.frp_exe.setText(path)
            self.frp_status.setText(f"找到了：{path}")
        else:
            ok, reason = netplay.frpc_available()
            self.frp_status.setText(reason if not ok else ("没找到 frpc，手动填一下路径。" if sys.platform == "darwin" else "没找到 frpc.exe，手动填一下路径。"))

    def start_frp(self) -> None:
        profile = netplay.FrpProfile(
            exe=self.frp_exe.text().strip(),
            token=self.frp_token.text(),
            tunnel_id=self.frp_tunnel.text(),
            extra_args=self.frp_extra.text(),
        )
        try:
            cmd = self.frp.start(profile)
        except (ValueError, RuntimeError, OSError) as exc:
            self.frp_status.setText(f"起不来：{exc}")
            return
        shown = cmd[0] + " " + " ".join(cmd[1:2]) + " ******"
        self.frp_status.setText(f"已启动：{shown}（监听日志在下面）")
        self.frp_start.setEnabled(False)
        self.frp_stop.setEnabled(True)
        self.log_message.emit("[联机] 樱花穿透已启动")

    def stop_frp(self) -> None:
        self.frp.stop()
        self.frp_start.setEnabled(True)
        self.frp_stop.setEnabled(False)
        self.frp_status.setText("已停止穿透。")
        self.log_message.emit("[联机] 樱花穿透已停止")

    def _on_frp_line(self, line: str) -> None:
        text = f"frpc：{line}"
        self.frp_log.setText(text)
        self.log_message.emit(f"[穿透] {line}")

    # ---------------- 第三方平台 ----------------
    def _build_platform_card(self) -> QFrame:
        card, layout = self._card(
            "陶瓦联机 / 其他平台",
            "这类平台没有对外的接口，这里做的是「入口 + 地址直连」："
            "点按钮用浏览器打开平台开房，把平台给的房间地址填进下面的框，"
            "一键就能带着地址启动游戏。",
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        for platform in netplay.PLATFORMS:
            btn = QPushButton(f"打开{platform.name}")
            btn.setObjectName("Ghost")
            btn.setToolTip(platform.note)
            btn.clicked.connect(lambda _c=False, p=platform: self.open_platform(p))
            row.addWidget(btn)
        row.addStretch(1)
        layout.addLayout(row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.addWidget(QLabel("房间地址"), 0, 0)
        self.platform_addr = QLineEdit()
        self.platform_addr.setPlaceholderText("平台给的地址，例如 node.example.com:12345")
        grid.addWidget(self.platform_addr, 0, 1)
        go = QPushButton("用这个地址启动")
        go.setObjectName("Ghost")
        go.clicked.connect(self.connect_platform)
        grid.addWidget(go, 0, 2)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)

        self.platform_note = QLabel("")
        self.platform_note.setObjectName("Muted")
        self.platform_note.setWordWrap(True)
        layout.addWidget(self.platform_note)
        return card

    def open_platform(self, platform: netplay.Platform) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        QDesktopServices.openUrl(QUrl(platform.url))
        self.platform_note.setText(f"{platform.name}：{platform.note}")
        self.log_message.emit(f"[联机] 打开 {platform.name} 入口")

    def connect_platform(self) -> None:
        text = self.platform_addr.text().strip()
        try:
            host, port = netplay.split_address(text)
        except (ValueError, TypeError) as exc:
            self.platform_note.setText(f"地址填得不对：{exc}")
            return
        self.launch(host, port)

    # ---------------- 其它 ----------------
    def set_music_note(self, text: str) -> None:  # 主窗口统一回调，页面无音乐元素时忽略
        return None

    def refresh(self) -> None:
        return None

    def shutdown(self) -> None:
        """关窗口时把穿透进程收掉，别留后台。"""
        try:
            self.frp.stop()
        except Exception:  # noqa: BLE001
            pass
