"""r8.0「外观」页（Qt）：配色方案 / 背景图 / 卡片底色 / 背景音乐设置。

口径（见 ``docs/r8.0_迁移契约.md``）：

* **配色方案**：沿用四套 ``bright / mist / dark / blue`` 卡片选择，写
  ``appearance.theme``，发 ``theme_selected`` 信号（主控接线后立刻重绘）。
* **背景图**：选择图片 / 清除 / 遮罩强度 0–100%，写 ``appearance.background`` 与
  ``appearance.background_dim``（这两个是 r8.0 新增键，旧版 Tk 界面读不到）；
  文件必须存在、可读且能被 PIL 打开，否则页内明确提示，不把坏路径写进配置。
* **卡片底色**：只给灰阶选项（跟随主题 / 浅灰一档 / 浅灰两档），写
  ``appearance.card_tint``（新增键），不引入彩色。
* **背景音乐**：选择音频 / 开关 / 音量，写既有键 ``music.enabled / music.files /
  music.volume``。本版 Qt 界面**只保存设置、不在 Qt 内发声**；播放仍由 Tk 版负责。
  （``launcher.music_player.MusicPlayer`` 依赖 Tk 根的 ``after`` 轮询，在 Qt 主线程
  实例化不安全，所以这里不直接复用播放器。）

所有改动点保存后统一 ``cfg_mod.save_config(cfg)``，并在页内给出中文反馈。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSlider,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import config as cfg_mod
from .. import i18n
from .. import audio_sources, builtin_music
from .. import media_keys, third_party_music
from .. import meting, music_folder, music_library
from . import theme
from .glow_button import GlowButton

DESCRIPTIONS = {
    "bright": "白页面 + 淡灰分区 + 中性墨灰强调，完全没有彩色。",
    "mist": "淡灰底，比“明亮”暗一档，长时间看更不刺眼。",
    "dark": "深灰底 + 浅灰文字，强调色是灰白，夜里用。",
    "blue": "白底不变，只把强调色换成低饱和灰蓝（唯一一处有色）。",
}

CARD_TINTS = (
    ("follow", "跟随主题（默认）"),
    ("grey1", "浅灰一档"),
    ("grey2", "浅灰两档"),
)

IMAGE_FILTER = "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;所有文件 (*)"
MUSIC_FILTER = "音频文件 (*.mp3 *.ogg *.wav *.flac *.m4a *.opus);;所有文件 (*)"


class ThemeOption(QPushButton):
    """一张配色卡：两个色块（底色/强调色）+ 名字 + 一句说明。"""

    def __init__(self, key: str, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        if hasattr(self, "setObjectName"):
            self.setObjectName("ThemeOption")
        self.setCheckable(True)
        self.setMinimumHeight(96)
        self.setText("")  # 内容全用子控件画，避免按钮自带内边距挤字

        palette = theme.palette(key)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        swatches = QHBoxLayout()
        swatches.setSpacing(6)
        base_chip = QFrame()
        base_chip.setFixedSize(56, 26)
        # r9.4.1：白底块在白卡上会「隐身」（实机拍照尤其看不出），给一道深一点的包边
        base_chip.setStyleSheet(
            f"background: {palette['base_1']}; border: 1px solid {palette['ink']}; border-radius: 6px;"
        )
        accent_chip = QFrame()
        accent_chip.setFixedSize(28, 26)
        accent_chip.setStyleSheet(
            f"background: {palette['accent']}; border: 1px solid {palette['ink']}; border-radius: 6px;"
        )
        swatches.addWidget(base_chip)
        swatches.addWidget(accent_chip)
        swatches.addStretch(1)
        layout.addLayout(swatches)

        name = QLabel(theme.THEME_LABELS.get(key, key))
        name.setObjectName("CardTitle")
        name.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(name)

        desc = QLabel(DESCRIPTIONS.get(key, ""))
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        desc.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(desc)


class AppearancePage(QWidget):
    """外观页：配色立刻重绘；背景 / 灰阶 / 音乐设置落配置并反馈。"""

    #: 背景图路径变化时 emit；空串表示清除。
    background_changed = Signal(str)
    opacity_changed = Signal(int)
    pulse_changed = Signal(int)
    #: 配色方案变化时 emit（主控已接线）。
    theme_selected = Signal(str)
    #: 音乐电平（0~1）—— 主控拿去驱动背景起伏
    audio_level = Signal(float)
    tint_changed = Signal(str)  # 卡片底色档位：follow / grey1 / grey2（主控据此重刷 QSS）
    #: r9.7 网络音源：后台线程搜完 / 拿到直链后回主线程（跨线程 emit 会被 Qt 排队执行）
    _net_search_done = Signal(list, str, int)
    _net_playlist_done = Signal(list, str, int)
    _net_url_ready = Signal(str, str)

    def __init__(self, cfg: dict, runner=None, parent=None,
                 pick_file=None, pick_audio=None, section: str = "all") -> None:
        super().__init__(parent)
        #: r9.7：'all' 老外观页（外观+音乐）/ 'look' 只留外观 / 'music' 独立音乐页
        self.section = section if section in ("all", "look", "music") else "all"
        self.has_look = self.section in ("all", "look")
        self.has_music = self.section in ("all", "music")
        self.cfg = cfg if isinstance(cfg, dict) else {}
        self.runner = runner
        self._pick_file = pick_file
        self._pick_audio = pick_audio
        self.cards: dict[str, ThemeOption] = {}
        #: r9.5 本地音乐库（文件夹里的歌单）
        self.playlist = music_library.Playlist()
        #: r9.6 系统声音监听：跟着汽水/华为音乐一起动（只有带音乐卡的页才建，避免两页抢设备）
        try:
            if not self.has_music:
                raise RuntimeError("skip")
            from ..audio import SystemAudioMonitor

            self.system_monitor = SystemAudioMonitor(self)
            self.system_monitor.level_changed.connect(self._on_monitor_level)
            self.system_monitor.message.connect(self.set_music_note)
        except Exception:  # noqa: BLE001
            self.system_monitor = None
        self._net_search_done.connect(self._apply_search)
        self._net_playlist_done.connect(self._apply_playlist)
        self._net_url_ready.connect(self._apply_online_url)
        self._build_ui()
        try:
            music_folder.ensure()      # r9.12：建好 music/ 与「放歌说明.txt」
        except Exception:  # noqa: BLE001
            pass
        self.refresh()

    # ---------------- 界面（只在 __init__ 里建一次） ----------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 12)
        outer.setSpacing(10)

        title = QLabel("音乐" if self.section == "music" else "外观")
        title.setObjectName("HeroTitle")
        outer.addWidget(title)

        self.scope_note = QLabel("点一下立刻生效：配色马上重绘，背景图与音量写进配置。"
                                 if self.has_look else
                                 "来源、音源、音量都在这一页，改完立刻写进配置。")
        self.scope_note.setObjectName("Muted")
        self.scope_note.setWordWrap(True)
        outer.addWidget(self.scope_note)

        # r9.3：四张卡放进滚动区 —— 窗口锁死 1180×720 后，这里必须能滚，
        # 否则「背景音乐」那张卡会被窗口底边切掉（用户截图里就是这样）。
        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        holder.setObjectName("Page")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(10)
        if self.has_look:
            column.addWidget(self._build_theme_card())
            column.addWidget(self._build_background_card())
            column.addWidget(self._build_tint_card())
        if self.has_music:
            column.addWidget(self._build_music_card())
            self.music_settings_card = self._build_music_settings_card()
            self.music_settings_card.setVisible(False)   # r9.14：默认收进「高级设置」
            holder_adv = getattr(self, "_adv_holder", None)
            if holder_adv is not None:
                holder_adv.addWidget(self.music_settings_card)   # 展开就在按钮下面，一眼看见
            else:
                column.addWidget(self.music_settings_card)
        column.addStretch(1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

        # r9.9：播放条固定在页面底边（滚列表时也一直在），像音乐软件那样
        if getattr(self, "player_bar", None) is not None:
            outer.addWidget(self.player_bar)

        self.feedback = QLabel("")
        self.feedback.setObjectName("Muted")
        self.feedback.setWordWrap(True)
        outer.addWidget(self.feedback)

    def _card(self, title: str, help_text: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        layout.addWidget(heading)
        if help_text:
            hint = QLabel(help_text)
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            layout.addWidget(hint)
        return card, layout

    def _build_theme_card(self) -> QFrame:
        card, layout = self._card(
            "配色方案",
            "每套只有两种颜色：一个底色 + 一个强调色。点一下立刻换。",
        )
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, key in enumerate(theme.THEME_ORDER):
            option = ThemeOption(key)
            option.clicked.connect(lambda _checked=False, k=key: self.select_theme(k))
            self.cards[key] = option
            grid.addWidget(option, index // 2, index % 2)
        layout.addLayout(grid)
        self.theme_status = QLabel("")
        self.theme_status.setObjectName("Muted")
        self.theme_status.setWordWrap(True)
        layout.addWidget(self.theme_status)
        return card

    def _build_background_card(self) -> QFrame:
        card, layout = self._card(
            "背景图",
            "选一张本地图片铺在窗口底部；压暗一点能让文字更清楚。",
        )
        row = QHBoxLayout()
        self.bg_edit = QLineEdit()
        self.bg_edit.setReadOnly(True)
        self.bg_edit.setPlaceholderText("未设置背景图")
        row.addWidget(self.bg_edit, 1)
        self.bg_pick = QPushButton("选择图片…")
        self.bg_pick.setObjectName("Ghost")
        row.addWidget(self.bg_pick)
        self.bg_clear = QPushButton("清除")
        self.bg_clear.setObjectName("Ghost")
        row.addWidget(self.bg_clear)
        layout.addLayout(row)

        dim_row = QGridLayout()
        dim_row.setHorizontalSpacing(10)
        dim_label = QLabel("背景遮罩强度")
        dim_label.setMinimumWidth(96)
        dim_row.addWidget(dim_label, 0, 0)
        self.dim_slider = QSlider(Qt.Horizontal)
        self.dim_slider.setRange(0, 100)
        self.dim_slider.setMinimumHeight(24)
        dim_row.addWidget(self.dim_slider, 0, 1)
        self.dim_value = QLabel("0%")
        self.dim_value.setMinimumWidth(44)
        self.dim_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dim_row.addWidget(self.dim_value, 0, 2)
        dim_row.setColumnStretch(1, 1)
        layout.addLayout(dim_row)

        # r9.4：背景透明度（半透明背景）
        opacity_row = QGridLayout()
        opacity_row.setHorizontalSpacing(10)
        opacity_label = QLabel("背景透明度")
        opacity_label.setMinimumWidth(96)
        opacity_row.addWidget(opacity_label, 0, 0)
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.setMinimumHeight(24)
        opacity_row.addWidget(self.opacity_slider, 0, 1)
        self.opacity_value = QLabel("100%")
        self.opacity_value.setMinimumWidth(44)
        self.opacity_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        opacity_row.addWidget(self.opacity_value, 0, 2)
        opacity_row.setColumnStretch(1, 1)
        layout.addLayout(opacity_row)

        # r9.4：随音乐起伏
        pulse_row = QGridLayout()
        pulse_row.setHorizontalSpacing(10)
        pulse_label = QLabel("随音乐起伏")
        pulse_label.setMinimumWidth(96)
        pulse_row.addWidget(pulse_label, 0, 0)
        self.pulse_slider = QSlider(Qt.Horizontal)
        self.pulse_slider.setRange(0, 100)
        self.pulse_slider.setValue(60)
        self.pulse_slider.setMinimumHeight(24)
        pulse_row.addWidget(self.pulse_slider, 0, 1)
        self.pulse_value = QLabel("60%")
        self.pulse_value.setMinimumWidth(44)
        self.pulse_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        pulse_row.addWidget(self.pulse_value, 0, 2)
        pulse_row.setColumnStretch(1, 1)
        layout.addLayout(pulse_row)

        self.bg_status = QLabel("")
        self.bg_status.setObjectName("Muted")
        self.bg_status.setWordWrap(True)
        layout.addWidget(self.bg_status)

        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self.pulse_slider.valueChanged.connect(self._on_pulse_changed)
        self.bg_pick.clicked.connect(self._on_pick_background)
        self.bg_clear.clicked.connect(self._on_clear_background)
        self.dim_slider.valueChanged.connect(self._on_dim_changed)
        return card

    def _build_tint_card(self) -> QFrame:
        card, layout = self._card(
            "卡片底色",
            "只在灰阶里选，不引入彩色；跟背景图一起决定卡片的通透程度。",
        )
        row = QHBoxLayout()
        self.tint_combo = QComboBox()
        for key, label in CARD_TINTS:
            self.tint_combo.addItem(label, key)
        row.addWidget(self.tint_combo)
        row.addStretch(1)
        layout.addLayout(row)
        self.tint_status = QLabel("")
        self.tint_status.setObjectName("Muted")
        layout.addWidget(self.tint_status)
        self.tint_combo.currentIndexChanged.connect(self._on_tint_changed)
        return card

    def _build_music_card(self) -> QFrame:
        """r9.6：一排按钮管全部；默认跟随系统声音，不用选文件。"""
        card, layout = self._card(
            "音乐",
            "挑一首 → 点一下就放，声音走系统默认输出设备（跟别的音乐软件一样）。",
        )

        src_row = QHBoxLayout()
        src_row.setSpacing(10)
        src_row.addWidget(QLabel("来源"))
        self.source_combo = QComboBox()
        self.source_combo.addItem("在线歌单（网易云榜单）", "net")
        self.source_combo.addItem("本地音乐库（music 文件夹）", "local")
        src_row.addWidget(self.source_combo)
        self.source_note = QLabel("")
        self.source_note.setObjectName("Muted")
        self.source_note.setWordWrap(True)
        src_row.addWidget(self.source_note, 1)
        layout.addLayout(src_row)

        self.music_note = QLabel("")
        self.music_note.setObjectName("Muted")
        self.music_note.setWordWrap(True)
        layout.addWidget(self.music_note)

        # ---- 高级设置（默认收起）：跟随系统声音 / 输出设备 / 音频自检都收在这里 ----
        self.adv_toggle = GlowButton("高级设置 ▸")
        self.adv_toggle.setObjectName("Ghost")
        self.adv_toggle.setCheckable(True)
        self.adv_toggle.setMaximumWidth(140)
        self.adv_toggle.clicked.connect(lambda _c=False: self._toggle_advanced())
        layout.addWidget(self.adv_toggle)
        self._adv_holder = QVBoxLayout()      # 高级内容（输出设备/律动/自检）挂这儿
        self._adv_holder.setContentsMargins(0, 0, 0, 0)
        self._adv_holder.setSpacing(6)
        layout.addLayout(self._adv_holder)

        self.follow_box = QWidget()
        follow_layout = QHBoxLayout(self.follow_box)
        follow_layout.setContentsMargins(0, 0, 0, 0)
        follow_layout.setSpacing(8)
        follow_layout.addWidget(QLabel("跟随用录音设备"))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(220)
        follow_layout.addWidget(self.device_combo)
        self.refresh_btn = GlowButton("刷新设备")
        self.refresh_btn.setObjectName("Ghost")
        follow_layout.addWidget(self.refresh_btn)
        self.follow_btn = GlowButton("开始跟随")
        self.follow_btn.setObjectName("Ghost")
        follow_layout.addWidget(self.follow_btn)
        follow_layout.addStretch(1)
        self._follow_open = False           # 折叠状态：默认收起
        self.follow_box.setVisible(False)   # 默认收起
        layout.addWidget(self.follow_box)

        self.follow_hint = QLabel("↑ 这一栏是「录音」设备（麦克风 / 立体声混音），只用来让画面跟着外部音乐动，"
                                  "跟本程序放歌出不出声没关系。放歌用的音箱/耳机在下面「音乐设置 → 输出设备」里选，"
                                  "麦克风选进那里是放不出声的。")
        self.follow_hint.setObjectName("Muted")
        self.follow_hint.setWordWrap(True)
        self.follow_hint.setVisible(False)   # 默认收起
        layout.addWidget(self.follow_hint)

        # ---- 本地音乐库的设置（切到本地才显示） ----
        self.local_box = QWidget()
        local_layout = QVBoxLayout(self.local_box)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(8)

        lib_row = QHBoxLayout()
        lib_row.setSpacing(8)
        self.lib_edit = QLineEdit()
        self.lib_edit.setReadOnly(True)
        self.lib_edit.setPlaceholderText("默认就是程序旁边的 music 文件夹（歌丢进去就行）")
        lib_row.addWidget(self.lib_edit, 1)
        self.lib_pick = QPushButton("选音乐文件夹…")
        self.lib_pick.setObjectName("Ghost")
        lib_row.addWidget(self.lib_pick)
        self.lib_open = QPushButton("打开音乐文件夹")
        self.lib_open.setObjectName("Ghost")
        self.lib_open.setToolTip("打开放歌的文件夹：把 mp3 / flac 丢进去，回来点「刷新曲库」就有")
        self.lib_open.clicked.connect(lambda _c=False: self.open_music_folder())
        lib_row.addWidget(self.lib_open)
        self.lib_open.setVisible(False)   # 网络/跟随模式下用不到，切到本地才显示
        self.lib_shuffle = QPushButton("随机")
        self.lib_shuffle.setObjectName("Ghost")
        self.lib_shuffle.setCheckable(True)
        lib_row.addWidget(self.lib_shuffle)
        local_layout.addLayout(lib_row)

        file_row = QHBoxLayout()
        file_row.setSpacing(8)
        self.music_edit = QLineEdit()
        self.music_edit.setReadOnly(True)
        self.music_edit.setPlaceholderText("或者单独选一首")
        file_row.addWidget(self.music_edit, 1)
        self.music_pick = QPushButton("选音频…")
        self.music_pick.setObjectName("Ghost")
        file_row.addWidget(self.music_pick)
        self.music_clear = QPushButton("清除")
        self.music_clear.setObjectName("Ghost")
        file_row.addWidget(self.music_clear)
        local_layout.addLayout(file_row)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(10)
        vol_label = QLabel("播放器音量")
        vol_label.setMinimumWidth(96)
        vol_row.addWidget(vol_label)
        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setMinimumHeight(24)
        vol_row.addWidget(self.volume_slider, 1)
        self.volume_value = QLabel("40%")
        self.volume_value.setMinimumWidth(44)
        self.volume_value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        vol_row.addWidget(self.volume_value)
        local_layout.addLayout(vol_row)

        layout.addWidget(self.local_box)

        # ---- 网络音源：分类区 → 搜索 → 歌曲列表 → 播放条（照音乐软件的版式排） ----
        self.net_box = QWidget()
        net_layout = QVBoxLayout(self.net_box)
        net_layout.setContentsMargins(0, 0, 0, 0)
        net_layout.setSpacing(6)

        # 分类区：一排分类卡，选中哪个就拉哪个（右上角「音源设置」展开地址与直链）
        self.net_class_label = QLabel("分类")
        self.net_class_label.setObjectName("Muted")
        net_layout.addWidget(self.net_class_label)
        class_row = QHBoxLayout()
        class_row.setSpacing(8)
        self.net_chips = {}
        # r9.10：包里自带的原创试听曲，排第一 —— 没配 API 也有歌能点
        self.net_chip_builtin = GlowButton(f"内置曲库 {builtin_music.count()} 首")
        self.net_chip_builtin.setObjectName("Chip")
        self.net_chip_builtin.setCheckable(True)
        self.net_chip_builtin.clicked.connect(lambda _c=False: self.show_builtin_library())
        class_row.addWidget(self.net_chip_builtin)
        for label, chart_id in audio_sources.CHARTS:
            chip = GlowButton(label)
            chip.setObjectName("Chip")
            chip.setCheckable(True)
            chip.setChecked(label == audio_sources.CHARTS[0][0])
            chip.clicked.connect(lambda _c=False, cid=chart_id: self.pick_chart(cid))
            self.net_chips[chart_id] = chip
            class_row.addWidget(chip)
        self.net_chip_local = GlowButton("本地曲库")
        self.net_chip_local.setObjectName("Chip")
        self.net_chip_local.setCheckable(True)
        self.net_chip_local.clicked.connect(lambda _c=False: self.goto_local_library())
        class_row.addWidget(self.net_chip_local)
        self.net_chip_link = GlowButton("直链播放")
        self.net_chip_link.setObjectName("Chip")
        self.net_chip_link.clicked.connect(lambda: self.net_link.setFocus())
        class_row.addWidget(self.net_chip_link)
        class_row.addStretch(1)
        self.net_adv_toggle = GlowButton("音源设置 ▾")
        self.net_adv_toggle.setObjectName("Ghost")
        self.net_adv_toggle.setCheckable(True)
        self.net_adv_toggle.clicked.connect(self._toggle_net_adv)
        class_row.addWidget(self.net_adv_toggle)
        self.net_chart_btn = GlowButton("刷新")
        self.net_chart_btn.setObjectName("Ghost")
        class_row.addWidget(self.net_chart_btn)
        net_layout.addLayout(class_row)

        # 折叠区：音源 API 地址 + 直链 + 说明（默认收起，主界面留给列表）
        self.net_adv = QWidget()
        adv_layout = QVBoxLayout(self.net_adv)
        adv_layout.setContentsMargins(0, 0, 0, 0)
        adv_layout.setSpacing(8)

        api_row = QHBoxLayout()
        api_row.setSpacing(8)
        self.net_api = QLineEdit()
        self.net_api.setPlaceholderText("音源 API 地址，例如 http://127.0.0.1:3000（NeteaseCloudMusicApi）")
        api_row.addWidget(self.net_api, 1)
        self.net_api_save = GlowButton("保存地址")
        self.net_api_save.setObjectName("Ghost")
        api_row.addWidget(self.net_api_save)
        adv_layout.addLayout(api_row)

        pull_row = QHBoxLayout()
        pull_row.setSpacing(8)
        self.net_playlist_edit = QLineEdit()
        self.net_playlist_edit.setPlaceholderText(
            "粘歌单链接或 ID，例如 https://music.163.com/playlist?id=3778678")
        self.net_playlist_edit.returnPressed.connect(lambda: self.pull_playlist())
        pull_row.addWidget(self.net_playlist_edit, 1)
        self.net_playlist_btn = GlowButton("拉这个歌单")
        self.net_playlist_btn.setObjectName("Ghost")
        self.net_playlist_btn.clicked.connect(lambda _c=False: self.pull_playlist())
        pull_row.addWidget(self.net_playlist_btn)
        adv_layout.addLayout(pull_row)

        link_row = QHBoxLayout()
        link_row.setSpacing(8)
        self.net_link = QLineEdit()
        self.net_link.setPlaceholderText("也可直接粘一个音频直链（mp3 / ogg 的 http 地址）")
        link_row.addWidget(self.net_link, 1)
        self.net_play_btn = GlowButton("播放直链")
        self.net_play_btn.setObjectName("Ghost")
        link_row.addWidget(self.net_play_btn)
        adv_layout.addLayout(link_row)

        self.net_note_adv = QLabel(
            "音源 API 要你自己起一个（NeteaseCloudMusicApi 那类），这里只负责搜索和播放；"
            "接口是社区维护的非官方服务，随时可能失效，拿不到直链时会写清原因。")
        self.net_note_adv.setObjectName("Muted")
        self.net_note_adv.setWordWrap(True)
        adv_layout.addWidget(self.net_note_adv)

        self.net_adv.setVisible(False)
        net_layout.addWidget(self.net_adv)

        # 隐藏的真实数据源：分类由上面的 chip 控制，这里只留一个承载当前歌单 id 的下拉
        self.net_chart_combo = QComboBox()
        for label, chart_id in audio_sources.CHARTS:
            self.net_chart_combo.addItem(label, chart_id)
        self.net_chart_combo.setVisible(False)

        self.net_search_box = QWidget()
        search_row = QHBoxLayout(self.net_search_box)
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(8)
        self.net_search_edit = QLineEdit()
        self.net_search_edit.setPlaceholderText("搜歌名 / 歌手，回车或点搜索")
        search_row.addWidget(self.net_search_edit, 1)
        self.net_search_btn = GlowButton("搜索")
        self.net_search_btn.setObjectName("Ghost")
        search_row.addWidget(self.net_search_btn)
        net_layout.addWidget(self.net_search_box)

        # 歌曲表（序号 / 歌名 / 歌手 / 时长）—— 照音乐软件的列表排
        self.net_list = QTableWidget(0, 4)
        self.net_list.setObjectName("NetList")
        self.net_list.setHorizontalHeaderLabels(["序号", "歌名", "歌手", "时长"])
        self.net_list.verticalHeader().setVisible(False)
        self.net_list.verticalHeader().setDefaultSectionSize(27)  # 行高收紧，一屏多显示几首
        self.net_list.setSelectionBehavior(QTableWidget.SelectRows)
        self.net_list.setSelectionMode(QTableWidget.SingleSelection)
        self.net_list.setEditTriggers(QTableWidget.NoEditTriggers)
        self.net_list.setShowGrid(False)
        self.net_list.setAlternatingRowColors(True)
        self.net_list.setWordWrap(False)
        self.net_list.setMinimumHeight(150)
        self.net_list.setMaximumHeight(260)
        self.net_list.setToolTip("点一首就放（方向键选、回车也放）")
        from PySide6.QtWidgets import QHeaderView

        header = self.net_list.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.resizeSection(2, 130)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.resizeSection(3, 60)
        header.setMinimumSectionSize(28)
        net_layout.addWidget(self.net_list)
        self.net_head = None

        # 空态：列表里没歌时给一句明确的下一步，不要留一大片白
        self.net_empty = QLabel("这里还空着 —— 先点右上角「音源设置」填好 API 地址并保存，歌单就自动出来；\n"
                                "也可以直接搜歌，或者在「音源设置」里粘一条直链。")
        self.net_empty.setObjectName("NetEmpty")
        self.net_empty.setAlignment(Qt.AlignCenter)
        self.net_empty.setWordWrap(True)
        self.net_empty.setMinimumHeight(120)
        net_layout.addWidget(self.net_empty, 1)
        self.net_list.setVisible(False)
        self.net_empty.setVisible(True)

        # 状态行贴着播放条上方（"正在放：xx" / 报错原因都在这）
        self.net_note = QLabel("")
        self.net_note.setObjectName("Muted")
        self.net_note.setWordWrap(True)
        self.net_note.setVisible(False)
        net_layout.addWidget(self.net_note)
        layout.addWidget(self.net_box)

        # ---- 播放条（像音乐软件那样固定在下面一排） ----
        player_bar = QFrame()
        player_bar.setObjectName("PlayerBar")
        bar_layout = QHBoxLayout(player_bar)
        bar_layout.setContentsMargins(10, 8, 10, 8)
        bar_layout.setSpacing(10)
        self.now_playing = QLabel("♪ 还没在放")
        self.now_playing.setObjectName("NowPlaying")
        bar_layout.addWidget(self.now_playing, 1)
        self.prev_btn = GlowButton("上一首")
        self.prev_btn.setObjectName("Ghost")
        bar_layout.addWidget(self.prev_btn)
        self.play_btn = GlowButton("播放 / 暂停")
        self.play_btn.setObjectName("Ghost")
        self.play_btn.setMinimumWidth(108)
        bar_layout.addWidget(self.play_btn)
        self.next_btn = GlowButton("下一首")
        self.next_btn.setObjectName("Ghost")
        bar_layout.addWidget(self.next_btn)
        self.vol_down_btn = GlowButton("音量 −")
        self.vol_down_btn.setObjectName("Ghost")
        bar_layout.addWidget(self.vol_down_btn)
        self.vol_up_btn = GlowButton("音量 +")
        self.vol_up_btn.setObjectName("Ghost")
        bar_layout.addWidget(self.vol_up_btn)
        self.mute_btn = GlowButton("静音")
        self.mute_btn.setObjectName("Ghost")
        bar_layout.addWidget(self.mute_btn)
        self.player_bar = player_bar  # 由 _build_ui 挂到滚动区外面，固定在底边

        # 接线
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self.prev_btn.clicked.connect(self.previous_track)
        self.play_btn.clicked.connect(self._on_play_clicked)
        self.next_btn.clicked.connect(self.next_track)
        self.vol_down_btn.clicked.connect(lambda: self._on_media_key("volume_down"))
        self.vol_up_btn.clicked.connect(lambda: self._on_media_key("volume_up"))
        self.mute_btn.clicked.connect(lambda: self._on_media_key("mute"))
        self.net_api_save.clicked.connect(self._on_net_api_saved)
        self.net_search_btn.clicked.connect(self.search_online)
        self.net_search_edit.returnPressed.connect(self.search_online)
        # r9.8：单击行就直接放（双击也保留，手快的人两种都行）
        self.net_list.cellClicked.connect(lambda r, _c: self.play_row(r))
        self.net_list.cellDoubleClicked.connect(lambda r, _c: self.play_row(r))
        self.net_chart_btn.clicked.connect(self.load_chart)
        self.net_chart_combo.currentIndexChanged.connect(lambda _i: self.load_chart())
        self.net_play_btn.clicked.connect(self.play_direct_link)
        self.refresh_btn.clicked.connect(self.refresh_devices)
        self.follow_btn.clicked.connect(self._on_follow_clicked)
        self.lib_pick.clicked.connect(self._on_pick_library)
        self.lib_shuffle.toggled.connect(self._on_shuffle_toggled)
        self.music_pick.clicked.connect(self._on_pick_audio)
        self.music_clear.clicked.connect(self._on_clear_audio)
        # 「打开界面就自动放」的勾选框在音乐设置卡里建（r9.7），连接也那在那儿
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        return card

    def _on_monitor_level(self, level: float) -> None:
        self.set_audio_level(level)
        self.audio_level.emit(level)

    def _build_music_settings_card(self) -> QFrame:
        """音乐设置卡（r9.7 独立音乐页）：启动行为、默认来源说明、一键恢复默认。"""
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        head = QLabel("音频输出")
        head.setObjectName("CardTitle")
        layout.addWidget(head)

        self.music_enabled = QCheckBox("打开界面就开始放（记住上次的来源和歌）")
        self.music_enabled.toggled.connect(self._on_music_enabled)
        layout.addWidget(self.music_enabled)

        self.music_settings_note = QLabel("")
        self.music_settings_note.setObjectName("Muted")
        self.music_settings_note.setWordWrap(True)
        layout.addWidget(self.music_settings_note)

        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        out_row.addWidget(QLabel("输出设备"))
        self.out_dev_combo = QComboBox()
        self.out_dev_combo.setMinimumWidth(260)
        out_row.addWidget(self.out_dev_combo, 1)
        self.out_dev_refresh = GlowButton("刷新")
        self.out_dev_refresh.setObjectName("Ghost")
        self.out_dev_refresh.clicked.connect(lambda _c=False: self.refresh_output_devices())
        out_row.addWidget(self.out_dev_refresh)
        self.out_dev_apply = GlowButton("用这个设备")
        self.out_dev_apply.setObjectName("Ghost")
        self.out_dev_apply.clicked.connect(lambda _c=False: self._on_apply_output_device())
        out_row.addWidget(self.out_dev_apply)
        layout.addLayout(out_row)

        self.reactive_box = QCheckBox("背景和按钮跟着音乐律动（个别机器要关掉才能出声）")
        self.reactive_box.toggled.connect(self._on_reactive_toggled)
        layout.addWidget(self.reactive_box)

        self.selftest_btn = GlowButton("音频自检（放一声「嘟」）")
        self.selftest_btn.setObjectName("Ghost")
        self.selftest_btn.clicked.connect(lambda _c=False: self._on_selftest())
        layout.addWidget(self.selftest_btn)
        self.selftest_note = QLabel("")
        self.selftest_note.setObjectName("Muted")
        self.selftest_note.setWordWrap(True)
        self.selftest_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.selftest_note)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.music_reset_btn = GlowButton("恢复默认音乐设置")
        self.music_reset_btn.setObjectName("Ghost")
        self.music_reset_btn.clicked.connect(self.reset_music_settings)
        row.addWidget(self.music_reset_btn)
        row.addStretch(1)
        layout.addLayout(row)
        return card

    def _sync_music_settings(self) -> None:
        """设置卡上的说明：当前来源 / 音源地址 / 音乐库，用白话说清现在是什么状态。"""
        note = getattr(self, "music_settings_note", None)
        if note is None:
            return
        music = self._music()
        source = {"follow": "跟随系统声音", "net": "网络音源", "local": "本地音乐库"}.get(
            self.current_source(), "跟随系统声音")
        parts = [f"当前来源：{source}"]
        base = str(music.get("api_base") or "")
        if base:
            parts.append(f"音源地址：{base}")
        lib = str(music.get("library") or "")
        if lib:
            parts.append(f"音乐库：{lib}")
        parts.append(f"音量：{int(music.get('volume') or 40)}%")
        note.setText("；".join(parts) + "。")

    def _toggle_advanced(self) -> None:
        """展开/收起「高级设置」：跟随系统声音、输出设备、音频自检、恢复默认。"""
        show = bool(getattr(self, "adv_toggle", None) is not None and self.adv_toggle.isChecked())
        self._follow_open = show
        card = getattr(self, "music_settings_card", None)
        if card is not None:
            card.setVisible(show)
        # 录音设备（麦克风）这一套已经不放到界面上了：来源里没有「跟随系统声音」，
        # 留着只会让页面变乱，所以永远隐藏。
        if hasattr(self, "follow_hint"):
            self.follow_hint.setVisible(False)
        self.follow_box.setVisible(False)
        if hasattr(self, "adv_toggle"):
            self.adv_toggle.setText("高级设置 ▾" if show else "高级设置 ▸")
        if show:
            self.refresh_output_devices()

    def refresh_output_devices(self) -> None:
        """列出系统输出设备，让用户自己选（默认设备常常不是真正在响的那个）。"""
        engine = getattr(self, "music_engine", None)
        combo = getattr(self, "out_dev_combo", None)
        if combo is None:
            return
        combo.blockSignals(True)
        combo.clear()
        rows = engine.outputs() if engine is not None and hasattr(engine, "outputs") else []
        if not rows:
            combo.addItem("（没找到输出设备）", "")
            combo.setEnabled(False)
        else:
            combo.setEnabled(True)
            for name, is_default, is_virtual in rows:
                label = ("★ " if is_default else "") + name
                if is_virtual:
                    label += "（虚拟声卡·本机听不到）"
                combo.addItem(label, name)
            # 默认落在能真出声的那个设备上，别默认选虚拟声卡
            want = ""
            if hasattr(engine, "default_physical"):
                want = engine.default_physical()
            if want:
                idx = combo.findData(want)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
        combo.blockSignals(False)
        if rows and getattr(self, "selftest_note", None) is not None:
            self.selftest_note.setText(f"找到 {len(rows)} 个输出设备；打★的是能出声的系统默认设备。"
                                       "带「虚拟声卡」字样的是 ToDesk/向日葵这类远程软件的虚拟设备，"
                                       "选它声音会被转走、本机听不到，不要选。")

    def _on_apply_output_device(self) -> None:
        engine = getattr(self, "music_engine", None)
        combo = getattr(self, "out_dev_combo", None)
        if engine is None or combo is None:
            return
        name = str(combo.currentData() or "")
        if not name:
            self.set_music_note("先选一个设备。")
            return
        if hasattr(engine, "looks_like_virtual") and engine.looks_like_virtual(name):
            self.set_music_note(f"「{name}」是虚拟声卡（远程/转发软件建的），声音会被它吃掉，"
                                "本机扬声器听不到。请选带★或其他真实的扬声器/耳机。")
            return
        ok = engine.set_output_device(name)
        self.set_music_note(f"已切到输出设备：{name}。再点一次播放试试。" if ok
                            else f"切不过去：找不到叫「{name}」的设备。")

    def _on_reactive_toggled(self, on: bool) -> None:
        engine = getattr(self, "music_engine", None)
        if engine is not None and hasattr(engine, "set_reactive"):
            engine.set_reactive(bool(on))
        self._music()["reactive"] = bool(on)
        self.set_music_note("律动已开：背景和按钮跟着响度动。" if on
                            else "律动已关：不再旁路音频帧，个别机器这样才出得了声。")

    def _on_selftest(self) -> None:
        engine = getattr(self, "music_engine", None)
        note = getattr(self, "selftest_note", None)
        if engine is None or not hasattr(engine, "selftest"):
            if note is not None:
                note.setText("这个环境没有可用的音乐引擎，自检跑不了。")
            return
        ok, text = engine.selftest()
        if note is not None:
            note.setText(text)
        self.set_music_note("自检结果已弹出，照着上面的内容看就知道卡在哪一步。")
        try:  # 弹一个能看清、能复制的窗口，别挤在卡片里
            from PySide6.QtWidgets import QMessageBox
            box = QMessageBox(self)
            box.setWindowTitle("音频自检")
            box.setIcon(QMessageBox.Icon.Information if ok else QMessageBox.Icon.Warning)
            box.setText(text)
            box.setStandardButtons(QMessageBox.StandardButton.Ok)
            box.setModal(False)
            box.show()
            self._selftest_box = box      # 保引用，别被 GC
        except Exception:  # noqa: BLE001
            pass

    def reset_music_settings(self) -> None:
        """把音乐相关设置恢复成默认（不动外观、不删用户的歌）。"""
        music = self._music()
        music["source"] = "net"
        music["volume"] = 40
        music["enabled"] = False
        music["api_base"] = ""
        cfg_mod.save_config(self.cfg)
        for name, value in (("net_api", ""), ("net_link", ""), ("net_search_edit", "")):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setText("")
        self._net_list_from_chart = False
        if getattr(self, "net_list", None) is not None:
            self.net_list.setRowCount(0)
        self.refresh()
        self.set_music_note("音乐设置已恢复默认：跟随系统声音、音量 40%、不自动开始。")

    # ---------------- r9.6 音乐来源 / 跟随系统声音 ----------------
    def current_source(self) -> str:
        return str((self._music().get("source") or "net"))

    def glows(self) -> list:
        """所有按键都带一点边框光（r9.7：用户要「全按键 + 只一点点边框」）。"""
        names = ("prev_btn", "play_btn", "next_btn", "vol_down_btn", "vol_up_btn",
                 "mute_btn", "refresh_btn", "follow_btn", "net_search_btn", "net_play_btn",
                 "net_api_save", "net_chart_btn", "net_chip_local", "net_chip_link",
                 "net_adv_toggle")
        buttons = [getattr(self, n) for n in names if getattr(self, n, None) is not None]
        chips = list(getattr(self, "net_chips", {}).values())
        return buttons + chips

    def _on_source_changed(self, _index: int = 0) -> None:
        source = str(self.source_combo.currentData() or "net")
        self._music()["source"] = source
        cfg_mod.save_config(self.cfg)
        self._apply_source_ui()
        if source == "follow":
            self._start_follow()
        else:
            self.stop_follow()

    # ---------------- r9.12：从第三方音乐软件读「正在放什么」 ----------------
    def _ensure_third_party(self):
        if getattr(self, "third_party", None) is None:
            self.third_party = third_party_music.NowPlaying()
        return self.third_party

    def _start_third_party_poll(self) -> None:
        probe = self._ensure_third_party()
        if not getattr(probe, "available", False):
            return                      # 读不到就老实不转，界面上另有说明
        timer = getattr(self, "_tp_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(2500)
            timer.timeout.connect(self._poll_third_party)
            self._tp_timer = timer
        if not timer.isActive():
            timer.start()
        self._poll_third_party()

    def _stop_third_party_poll(self) -> None:
        timer = getattr(self, "_tp_timer", None)
        if timer is not None:
            timer.stop()

    def _poll_third_party(self) -> None:
        probe = getattr(self, "third_party", None)
        if probe is None or not getattr(probe, "available", False):
            self._stop_third_party_poll()
            return
        try:
            info = probe.current()
        except Exception:  # noqa: BLE001
            info = {}
        text = third_party_music.describe(info) if info else ""
        if text:
            self._tp_last = text
            self._set_now_playing(text)
            return
        if getattr(self, "_tp_last", ""):
            self._tp_last = ""
            self._set_now_playing("")

    def _apply_source_ui(self) -> None:
        if hasattr(self, "_sync_music_settings"):
            try:
                self._sync_music_settings()
            except Exception:  # noqa: BLE001
                pass
        source = self.current_source()
        follow = source == "follow"
        self.follow_box.setVisible(follow and getattr(self, "_follow_open", False))
        if source != "follow":
            self._stop_third_party_poll()
        self.local_box.setVisible(source == "local")
        if getattr(self, "lib_open", None) is not None:
            self.lib_open.setVisible(source == "local")
        try:
            self._apply_net_ui()
        except Exception:  # noqa: BLE001
            pass
        if follow:
            ok, note = self._follow_available()
            self.source_note.setText("汽水 / 华为音乐在放什么，背景和按钮边框就跟着动。" if ok
                                     else "这台机器还没找到可跟随的设备（下面写了怎么开）。")
            self._start_third_party_poll()
        elif source == "net":
            self.source_note.setText("打开就有歌：默认拉网易云热歌榜，也能粘自己的歌单。")
            base = str(self._net_cfg().get("api_base") or "")
            self.set_music_note(f"音源地址：{base}（你自己的接口优先）" if base
                                else "正在用公共歌单实例（不用装任何服务）；也可以在「音源设置」里填自己的地址。")
        else:
            self.source_note.setText("放自己电脑里的歌：music 文件夹里的都会列出来。")
            self.set_music_note("本地音乐库：把歌丢进 music 文件夹后点「刷新曲库」。")

    def _follow_available(self) -> tuple[bool, str]:
        monitor = getattr(self, "system_monitor", None)
        if monitor is None:
            return False, "这个环境没有系统声音监听能力。"
        return bool(getattr(monitor, "available", False)), str(getattr(monitor, "reason", ""))

    def refresh_devices(self) -> None:
        names = []
        monitor = getattr(self, "system_monitor", None)
        if monitor is not None:
            try:
                names = monitor.device_names()
            except Exception:  # noqa: BLE001
                names = []
        self.device_combo.clear()
        if names:
            for name in names:
                self.device_combo.addItem(name)
        else:
            self.device_combo.addItem("（没找到录音/混音设备）")
        self.set_music_note("设备列表已刷新。想让画面跟着汽水动，选「立体声混音」这类设备。"
                            if names else (self._follow_available()[1] or "没找到可跟随的设备。"))

    def _on_follow_clicked(self) -> None:
        monitor = getattr(self, "system_monitor", None)
        if monitor is None:
            self.set_music_note("这个环境没有系统声音监听能力。")
            return
        if monitor.is_running():
            monitor.stop()
            self.follow_btn.setText("开始跟随")
            self.set_music_note("已停止跟随系统声音。")
            return
        name = self.device_combo.currentText() if self.device_combo.count() else ""
        if name.startswith("（"):
            name = ""
        if monitor.start(name):
            self.follow_btn.setText("停止跟随")

    def _start_follow(self) -> None:
        monitor = getattr(self, "system_monitor", None)
        if monitor is None or monitor.is_running():
            return
        name = self.device_combo.currentText() if self.device_combo.count() else ""
        if name.startswith("（"):
            name = ""
        if monitor.start(name):
            self.follow_btn.setText("停止跟随")

    def stop_follow(self) -> None:
        monitor = getattr(self, "system_monitor", None)
        if monitor is not None and monitor.is_running():
            monitor.stop()
        try:
            self.follow_btn.setText("开始跟随")
        except Exception:  # noqa: BLE001
            pass

    def _on_pick_library(self) -> None:
        """选一个文件夹当音乐库，扫完就能连着放。"""
        start = self.lib_edit.text() or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "选一个放歌的文件夹", start)
        if not folder:
            return
        songs = music_library.scan_folder(folder)
        self.lib_edit.setText(folder)
        if not songs:
            self.set_music_note(f"这个文件夹里没找到音频文件（mp3 / wav / flac / ogg / m4a / opus）。")
            self.playlist.set_items([], keep_current=False)
            return
        self.playlist.set_items(songs)
        # 第一首同时写进配置，这样「启动时播放」知道放什么
        self._music()["files"] = [self.playlist.current]
        self._music()["file"] = self.playlist.current
        self._music()["library"] = folder
        cfg_mod.save_config(self.cfg)
        self.music_edit.setText(self.playlist.current)
        self.set_music_note(f"音乐库：{len(songs)} 首，{self.playlist.describe()}。点播放就开始。")
        try:
            self.show_local_library()   # r9.11：扫完直接摆进歌曲表，别只弹一行字
        except Exception:  # noqa: BLE001
            pass

    def _on_shuffle_toggled(self, on: bool) -> None:
        self.playlist.mode = music_library.SHUFFLE if on else music_library.ORDER
        self.set_music_note(f"播放模式：{music_library.MODE_LABELS[self.playlist.mode]}")

    def _play_track(self, path: str) -> None:
        engine = getattr(self, "music_engine", None)
        if not path:
            return
        self.music_edit.setText(path)
        if engine is not None:
            engine.set_volume(int(self._music().get("volume") or 40))
            if engine.set_file(path):
                engine.play()
                self.play_btn.setText("暂停")
        self._music()["files"] = [path]
        self._music()["file"] = path
        cfg_mod.save_config(self.cfg)
        self.set_music_note(f"正在放：{music_library.title_of(path)}（{self.playlist.describe()}）")

    def next_track(self) -> None:
        if self.current_source() == "follow":
            self._on_media_key("next")
            return
        path = self.playlist.next()
        if not path:
            self.set_music_note("音乐库是空的，先选一个放歌的文件夹。")
            return
        self._play_track(path)

    def previous_track(self) -> None:
        if self.current_source() == "follow":
            self._on_media_key("previous")
            return
        path = self.playlist.previous()
        if not path:
            self.set_music_note("音乐库是空的，先选一个放歌的文件夹。")
            return
        self._play_track(path)

    def _on_track_finished(self) -> None:
        """一首自然放完：按播放模式接下一首（顺序模式到头就停）。"""
        path = self.playlist.on_finished()
        if path:
            self._play_track(path)
        else:
            self.play_btn.setText("播放")
            self.set_music_note("这一轮放完了。")

    def _on_media_key(self, action: str) -> None:
        if not media_keys.send(action):
            self.set_music_note(
                media_keys.available()[1] + "（想在本机直接放，可以把来源切成「本地音乐库」）")
            return
        self.set_music_note(f"已发送系统媒体键：{media_keys.KEY_LABELS.get(action, action)}。")

    def _refresh_look(self, appearance: dict) -> None:
        """外观卡（配色 / 背景图 / 遮罩 / 卡片底色 / 起伏强度）的当前状态。"""
        current = self.current_theme()
        for key, card in self.cards.items():
            card.setChecked(key == current)
        try:
            accent = theme.palette(current).get("accent", "#C9788C")
            for button in self.glows():
                button.set_glow_color(accent)
        except Exception:  # noqa: BLE001
            pass
        self.theme_status.setText(
            i18n.tpl("当前：{name}。点别的方案就立刻换。",
                     name=i18n.tr(theme.THEME_LABELS.get(current, current)))
        )

        bg_path = self.current_background_path()
        self.bg_edit.setText(bg_path)
        dim = int(appearance.get("background_dim") or 0)
        dim = max(0, min(100, dim))
        self.dim_slider.blockSignals(True)
        self.dim_slider.setValue(dim)
        self.dim_slider.blockSignals(False)
        self.dim_value.setText(f"{dim}%")
        if bg_path:
            self.bg_status.setText(f"当前背景图：{bg_path}。")
        else:
            self.bg_status.setText("当前未设置背景图。")

        tint = str(appearance.get("card_tint") or "follow")
        tint_index = self.tint_combo.findData(tint)
        self.tint_combo.blockSignals(True)
        self.tint_combo.setCurrentIndex(tint_index if tint_index >= 0 else 0)
        self.tint_combo.blockSignals(False)
        self.tint_status.setText("")

        opacity = int(appearance.get("background_opacity", 100) or 0)
        opacity = max(0, min(100, opacity))
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(opacity)
        self.opacity_slider.blockSignals(False)
        self.opacity_value.setText(f"{opacity}%")
        pulse = int(appearance.get("pulse_strength", 60) or 0)
        pulse = max(0, min(100, pulse))
        self.pulse_slider.blockSignals(True)
        self.pulse_slider.setValue(pulse)
        self.pulse_slider.blockSignals(False)
        self.pulse_value.setText(f"{pulse}%")

    def _refresh_music(self, music: dict) -> None:
        """音乐卡的当前状态（只有带音乐卡的页才有这些控件）。"""
        files = music.get("files") or []
        audio_path = str(files[0]) if isinstance(files, list) and files else ""
        self.music_edit.setText(audio_path)
        enabled = bool(music.get("enabled", False))
        self.music_enabled.blockSignals(True)
        self.music_enabled.setChecked(enabled)
        self.music_enabled.blockSignals(False)
        source = str(music.get("source") or "follow")
        index = self.source_combo.findData(source)
        self.source_combo.blockSignals(True)
        self.source_combo.setCurrentIndex(index if index >= 0 else 0)
        self.source_combo.blockSignals(False)
        if not getattr(self, "_devices_loaded", False):
            self.refresh_devices()
            self._devices_loaded = True
        self._apply_source_ui()
        files = music.get("files") or []
        lib_dir = str(music.get("library") or "")
        if lib_dir:
            self.lib_edit.setText(lib_dir)
            songs = music_library.scan_folder(lib_dir)
            if songs:
                self.playlist.set_items(songs)
        elif isinstance(files, list) and len(files) > 1:
            self.playlist.set_items([str(p) for p in files])
        volume = int(music.get("volume") or 40)
        volume = max(0, min(100, volume))
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(volume)
        self.volume_slider.blockSignals(False)
        self.volume_value.setText(f"{volume}%")
        self.music_edit.setText(audio_path or "")
        if not getattr(self, "_note_set_by_user", False):
            if self.current_source() == "follow":
                ok, note = self._follow_available()
                self.set_music_note(note if ok else note)
            elif self.current_source() == "net":
                self.set_music_note("在线歌单已就绪：点列表里任意一首就放。")
            elif audio_path:
                self.set_music_note(f"当前音频：{audio_path}")
            else:
                self.set_music_note("本地音乐库：把歌丢进 music 文件夹后点「刷新曲库」。")

    def set_audio_level(self, level: float) -> None:
        """把音乐电平打到按钮边框上（r9.6：不再有单独那颗呼吸灯）。"""
        for button in self.glows():
            try:
                button.set_level(level)
            except Exception:  # noqa: BLE001
                pass


    # ---------------- r9.7 网络音源（模组那种） ----------------
    def _net_cfg(self) -> dict:
        return self._music()

    def _on_net_api_saved(self) -> None:
        text = self.net_api.text().strip()
        try:
            base = audio_sources.normalize_api_base(text) if text else ""
        except audio_sources.SourceError as exc:
            self._net_note_set(f"地址不对：{exc}")
            return
        self._net_cfg()["api_base"] = base
        cfg_mod.save_config(self.cfg)
        if base:
            self._net_note_set(f"已保存音源地址：{base}。正在拉歌单…")
            self.net_list.setRowCount(0)
            self.load_chart(auto=True)
        else:
            self._net_note_set("已清空音源地址。")

    def _net_api_client(self):
        """填了自己的 API 就用它；没填就用公共 Meting 实例（开箱能拉歌单）。"""
        base = str(self._net_cfg().get("api_base") or "").strip()
        if not base:
            return meting.MetingClient()
        return audio_sources.NeteaseApi(base)

    def pull_playlist(self) -> None:
        """把一个歌单（链接或 ID）整个拉进歌曲表 —— 这是「歌单直接拉进来」的入口。"""
        ref = self.net_playlist_edit.text().strip()
        try:
            client = self._net_api_client()
        except audio_sources.SourceError as exc:
            self._net_note_set(str(exc))
            return
        if not ref:
            self._net_note_set("先把歌单链接或歌单 ID 贴进来。")
            return
        try:
            playlist_id = meting.parse_playlist_ref(ref)
        except audio_sources.SourceError as exc:
            self._net_note_set(str(exc))
            return
        self._net_list_from_chart = False
        self._net_fallback_builtin = False
        self._net_gen = getattr(self, "_net_gen", 0) + 1
        gen = self._net_gen
        self.net_playlist_btn.setEnabled(False)
        self._net_note_set(f"正在拉歌单 {playlist_id}…")
        self._highlight_chip(None)

        def work() -> None:
            rows: list = []
            error = ""
            try:
                if hasattr(client, "playlist"):
                    rows = client.playlist(playlist_id, limit=300)
                else:
                    rows = client.chart_tracks(int(playlist_id), limit=300)
            except audio_sources.SourceError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001
                error = f"拉歌单失败：{type(exc).__name__}: {exc}"
            self._net_playlist_done.emit(rows, error, gen)

        import threading

        threading.Thread(target=work, daemon=True).start()

    def _apply_playlist(self, rows: list, error: str, gen: int) -> None:
        self.net_playlist_btn.setEnabled(True)
        self._net_list_from_chart = True      # 文案显示成「歌单 N 首」
        self._apply_search(rows, error, gen)

    def search_online(self) -> None:
        keyword = self.net_search_edit.text().strip()
        try:
            client = self._net_api_client()
        except audio_sources.SourceError as exc:
            self._net_note_set(str(exc))
            return
        if not keyword:
            self._net_note_set("先输入歌名或歌手。")
            return
        self._net_note_set(f"正在搜「{keyword}」…")
        self._net_list_from_chart = False
        self.net_search_btn.setEnabled(False)
        self._net_gen = getattr(self, "_net_gen", 0) + 1
        gen = self._net_gen

        def work() -> None:
            rows: list = []
            error = ""
            try:
                rows = client.search(keyword)
            except audio_sources.SourceError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001
                error = f"搜索失败：{type(exc).__name__}: {exc}"
            self._net_search_done.emit(rows, error, gen)

        import threading

        threading.Thread(target=work, daemon=True).start()

    def _apply_search(self, rows: list, error: str, gen: int = 0) -> None:  # 从后台线程回到主线程
        # 只认最后一次请求的回包：自动歌单和搜索可能同时在飞，后到的不能把先到的结果冲掉
        if gen and gen != getattr(self, "_net_gen", 0):
            return
        self.net_search_btn.setEnabled(True)
        self.net_chart_btn.setEnabled(True)
        self._net_chart_busy = False
        self.net_list.setRowCount(0)
        if error:
            if getattr(self, "_net_fallback_builtin", False) and builtin_music.available():
                self._net_fallback_builtin = False   # 公共实例挂了 → 先给内置曲库，别给空白
                self.show_builtin_library()
                self._net_note_set(f"公共歌单接口连不上（{error}）；先放了包内自带的试听曲。")
                return
            self._net_show_list(False)
            self._net_note_set(error)
            return
        if not rows:
            self._net_show_list(False)
            self._net_note_set("没取到歌。换个关键词，或者确认音源接口支持这个歌单 / 这首歌。")
            return
        self.net_list.setRowCount(len(rows))
        for index, row in enumerate(rows):
            secs = int(row.get("seconds") or 0)
            clock = f"{secs // 60}:{secs % 60:02d}" if secs else "--:--"
            cells = (str(index + 1), str(row.get("name") or "未命名"),
                     str(row.get("artist") or "未知歌手"), clock)
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 0:
                    item.setData(Qt.UserRole, row)
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                elif col == 3:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.net_list.setItem(index, col, item)
        self._net_show_list(True)
        self.net_list.selectRow(0)
        what = "歌单" if getattr(self, "_net_list_from_chart", False) else "搜索结果"
        self._net_note_set(f"{what} {len(rows)} 首：点一首就放。")

    def _highlight_chip(self, target) -> None:
        """分类 chip 互斥高亮：内置曲库 / 榜单 / 本地曲库 三选一。"""
        chips = [getattr(self, "net_chip_builtin", None),
                 getattr(self, "net_chip_local", None),
                 *getattr(self, "net_chips", {}).values()]
        for chip in chips:
            if chip is None:
                continue
            chip.blockSignals(True)
            chip.setChecked(chip is target)
            chip.blockSignals(False)

    def open_music_folder(self) -> None:
        """打开「放歌的文件夹」—— 模组那种：丢进去就出现在歌表里。"""
        path = music_folder.ensure()
        ok = music_folder.open_in_explorer(path)
        self.lib_edit.setText(path)
        count = len(music_folder.scan())
        if ok:
            self.set_music_note(f"已打开 {path} —— 把 mp3 / flac 丢进去，回来点「本地曲库」就出现在表里。"
                                f"（现在这个目录里有 {count} 首）")
        else:
            self.set_music_note(f"文件夹在 {path}，系统没让我打开它，你手动进这个路径就行。")

    def goto_local_library(self) -> None:
        """点「本地曲库」：切来源到本地、把扫到的歌填进同一张表。"""
        index = self.source_combo.findData("local")
        if index >= 0 and self.source_combo.currentIndex() != index:
            self.source_combo.setCurrentIndex(index)   # 会触发 _apply_net_ui → show_local_library
        else:
            self.show_local_library()

    def show_local_library(self) -> None:
        """把本地音乐库（扫出来的文件）摆进歌曲表 —— 跟内置曲库/榜单共用一张表。"""
        lib_dir = str(self._music().get("library") or "")
        if lib_dir:
            items = music_library.scan_folder(lib_dir)   # 用户自己选过的目录优先
        else:
            # r9.12：没选过就扫固定的 music 文件夹（模组那种，丢进去就有）
            lib_dir = music_folder.ensure()
            items = music_folder.scan()
        if items:
            self.playlist.set_items(items, keep_current=False)
        else:
            items = []
        self._highlight_chip(getattr(self, "net_chip_local", None))
        self._net_chart_busy = False
        self._net_list_from_chart = False
        self._net_gen = getattr(self, "_net_gen", 0) + 1
        if not items:
            self._net_show_list(False)
            self._net_empty_set(f"本地曲库还空着。\n把 mp3 / flac 丢进这个文件夹就行：{lib_dir}\n"
                                f"（点「打开音乐文件夹」直接跳过去；也可以「选音乐文件夹…」换成别的目录）")
            self._net_note_set("")
            return
        folder = os.path.basename(os.path.normpath(lib_dir)) if lib_dir else ""
        rows = []
        for path in items[:400]:
            sub = os.path.basename(os.path.dirname(str(path))) or folder or "本地曲库"
            rows.append({"name": music_library.title_of(path), "artist": sub,
                         "seconds": 0, "local": str(path)})
        self._apply_search(rows, "", 0)
        self._net_note_set(f"本地曲库 {len(rows)} 首：点一首就放。")

    def show_builtin_library(self) -> None:
        """把表格换成包里自带的试听曲（不动网络请求）。"""
        rows = builtin_music.tracks()
        self._highlight_chip(getattr(self, "net_chip_builtin", None))
        self._net_chart_busy = False
        self._net_list_from_chart = False
        self._net_gen = getattr(self, "_net_gen", 0) + 1   # 作废还在飞的网络回包
        if not rows:
            self._net_show_list(False)
            self._net_note_set("包内没找到内置曲目（assets/builtin_music 缺文件）。")
            return
        self._apply_search(rows, "", 0)
        self._net_note_set(f"包内自带 {len(rows)} 首原创试听曲：点一首就放。")

    def pick_chart(self, chart_id) -> None:
        """点分类卡：切到那个歌单并立刻拉一屏。"""
        index = self.net_chart_combo.findData(chart_id)
        if index >= 0:
            self.net_chart_combo.blockSignals(True)
            self.net_chart_combo.setCurrentIndex(index)
            self.net_chart_combo.blockSignals(False)
        self._highlight_chip(self.net_chips.get(chart_id))
        if self.current_source() != "net":      # 从本地曲库点榜单 → 回到网络音源
            idx = self.source_combo.findData("net")
            if idx >= 0:
                self.source_combo.setCurrentIndex(idx)
        self.load_chart()

    def _net_empty_set(self, text: str) -> None:
        """空态提示的文案（不同来源给不同引导）。"""
        empty = getattr(self, "net_empty", None)
        if empty is not None:
            empty.setText(str(text or ""))

    def _net_show_list(self, has_rows: bool) -> None:
        """有歌就显示列表，没歌就显示空态提示（不留一大片白）。"""
        lst = getattr(self, "net_list", None)
        empty = getattr(self, "net_empty", None)
        if lst is None or empty is None:
            return
        lst.setVisible(has_rows)
        empty.setVisible(not has_rows)

    def load_chart(self, auto: bool = False) -> None:
        """r9.8：拉当前榜单的歌，切进网络音源就自动出这一屏。"""
        chart_id = self.net_chart_combo.currentData()
        try:
            client = self._net_api_client()
        except audio_sources.SourceError as exc:
            if not auto:  # 自动那次不刷提示，用户没点就别吵他
                self._net_note_set(str(exc))
            return
        if getattr(self, "_net_chart_busy", False):
            return
        self._net_chart_busy = True
        self._net_list_from_chart = True
        self._net_fallback_builtin = not bool(str(self._net_cfg().get("api_base") or "").strip())
        self.net_chart_btn.setEnabled(False)
        self._net_gen = getattr(self, "_net_gen", 0) + 1
        gen = self._net_gen
        if not auto:
            self._net_note_set(f"正在拉「{self.net_chart_combo.currentText()}」…")

        def work() -> None:
            rows: list = []
            error = ""
            try:
                rows = client.chart_tracks(chart_id)
            except audio_sources.SourceError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001
                error = f"拉歌单失败：{type(exc).__name__}: {exc}"
            self._net_search_done.emit(rows, error, gen)

        import threading

        threading.Thread(target=work, daemon=True).start()

    def play_row(self, index: int) -> None:
        """点表格里的第 index 行就放那首。"""
        self.play_online_selected(index)

    def play_online_selected(self, index: int | None = None) -> None:
        if index is None:
            index = self.net_list.currentRow()
        if index is None or index < 0 or index >= self.net_list.rowCount():
            self._net_note_set("先挑一首：点一下列表里的歌。")
            return
        head = self.net_list.item(index, 0)
        row = (head.data(Qt.UserRole) if head is not None else None) or {}
        if row.get("local"):   # r9.10：内置曲库 / 本机文件，直接交给播放器
            self._play_stream(str(row["local"]), label=self._net_label())
            return
        if row.get("url"):     # r9.12：Meting 已经把直链带回来了，不用再问一次
            self._play_stream(str(row["url"]), label=self._net_label())
            return
        try:
            client = self._net_api_client()
        except audio_sources.SourceError as exc:
            self._net_note_set(str(exc))
            return
        self._net_note_set(f"正在取「{row.get('name')}」的直链…")

        def work() -> None:
            url = ""
            error = ""
            try:
                url = client.song_url(row.get("id"))
            except audio_sources.SourceError as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001
                error = f"取直链失败：{type(exc).__name__}: {exc}"
            self._net_url_ready.emit(url, error)

        import threading

        threading.Thread(target=work, daemon=True).start()

    def _apply_online_url(self, url: str, error: str) -> None:  # 由 invokeMethod 调用
        if error or not url:
            self._net_note_set(error or "没拿到直链。")
            return
        self.net_link.setText(url)
        self._play_stream(url, label=self._net_label())

    def play_direct_link(self) -> None:
        url = self.net_link.text().strip()
        if not url:
            self._net_note_set("先把音频直链粘进来。")
            return
        if not (audio_sources.is_stream_url(url) or os.path.isfile(url)):
            self._net_note_set("这不像一个 http(s) 直链，也不像本机文件路径。")
            return
        self._play_stream(url, label="直链")

    def _net_label(self) -> str:
        index = self.net_list.currentRow()
        row = {}
        if index is not None and index >= 0:
            head = self.net_list.item(index, 0)
            row = (head.data(Qt.UserRole) if head is not None else None) or {}
        name = str(row.get("name") or "网络歌曲")
        artist = str(row.get("artist") or "")
        return f"{name} — {artist}" if artist else name

    def _play_stream(self, url: str, label: str = "") -> None:
        engine = getattr(self, "music_engine", None)
        if engine is None:
            self._net_note_set("这个环境没有音乐引擎，没法播放网络流。")
            return
        engine.set_volume(int(self._music().get("volume") or 40))
        if not engine.set_file(url):
            self._net_note_set(engine.reason or "播放器打不开这个地址。")
            return
        engine.play()
        self._music()["files"] = [url]
        self._music()["file"] = url
        cfg_mod.save_config(self.cfg)
        self._set_now_playing(label or url)
        self._net_note_set(f"正在放：{label or url}")

    def _net_note_set(self, text: str) -> None:
        """状态行：有话说才占位置（空的时候收起，别把播放条挤到屏幕外）。"""
        note = getattr(self, "net_note", None)
        if note is None:
            return
        message = str(text or "")
        note.setText(message)
        note.setVisible(bool(message))

    def _toggle_net_adv(self) -> None:
        shown = bool(getattr(self, "net_adv_toggle", None) and self.net_adv_toggle.isChecked())
        self.net_adv.setVisible(shown)
        self.net_adv_toggle.setText("音源设置 ▴" if shown else "音源设置 ▾")

    def _set_now_playing(self, text: str) -> None:
        label = getattr(self, "now_playing", None)
        if label is not None:
            short = str(text or "").strip()
            if len(short) > 46:
                short = short[:44] + "…"
            label.setText(f"♪ {short}" if short else "♪ 还没在放")

    def _apply_net_ui(self) -> None:
        source = self.current_source()
        self.net_box.setVisible(source in ("net", "local"))
        if source == "local":
            # 本地模式：只留分类行 + 歌曲表 + 播放条，搜索与音源设置整块收起
            for widget, shown in ((getattr(self, "net_search_box", None), False),
                                  (getattr(self, "net_adv_toggle", None), False),
                                  (getattr(self, "net_adv", None), False),
                                  (getattr(self, "net_chip_link", None), False)):
                if widget is not None:
                    widget.setVisible(shown)
            for chip in getattr(self, "net_chips", {}).values():
                chip.setVisible(False)
            self.show_local_library()
            return
        for widget in (getattr(self, "net_search_box", None),
                       getattr(self, "net_adv_toggle", None),
                       getattr(self, "net_chip_link", None)):
            if widget is not None:
                widget.setVisible(True)
        for chip in getattr(self, "net_chips", {}).values():
            chip.setVisible(True)
        base = str(self._net_cfg().get("api_base") or "")
        if base and not self.net_api.text():
            self.net_api.setText(base)
        # r9.8：有音源地址就直接出一屏歌，不用先搜
        if base and not self.net_list.rowCount() and not getattr(self, "_net_chart_busy", False):
            self.load_chart(auto=True)
        elif not base and not self.net_list.rowCount():
            # r9.12：没配地址也先试着从公共实例拉一屏（失败由 _apply_search 退回内置曲库）
            self.load_chart(auto=True)

    # ---------------- 状态读取 ----------------
    def _appearance(self) -> dict:
        return self.cfg.setdefault("appearance", {})

    def _music(self) -> dict:
        return self.cfg.setdefault("music", {})

    def current_theme(self) -> str:
        name = str(self._appearance().get("theme") or theme.DEFAULT_THEME)
        return name if name in theme.THEMES else theme.DEFAULT_THEME

    def current_background_path(self) -> str:
        """当前背景图路径；未设置或已清除时返回空串。"""
        return str(self._appearance().get("background") or "")

    def background_dim(self) -> int:
        """当前背景遮罩强度 0–100（主控重绘背景时读取）。"""
        dim = int(self._appearance().get("background_dim") or 0)
        return max(0, min(100, dim))

    # ---------------- 配置读写 ----------------
    def _persist(self, ok_message: str) -> bool:
        """落盘并反馈；失败时保留内存改动但明确提示。"""
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self.feedback.setText(f"保存失败：{exc}")
            self.feedback.setObjectName("StatusWarn")
            return False
        self.feedback.setText(ok_message)
        self.feedback.setObjectName("StatusOk")
        return True

    def select_theme(self, key: str) -> bool:
        if key not in theme.THEMES:
            return False
        self._appearance()["theme"] = key
        self._persist(f"已换成「{theme.THEME_LABELS.get(key, key)}」，下次打开还是这套。")
        self.refresh()
        self.theme_selected.emit(key)
        return True

    @staticmethod
    def _validate_image(path: str) -> tuple[bool, str]:
        if not path or not os.path.isfile(path):
            return False, "文件不存在，没有写进配置。"
        if not os.access(path, os.R_OK):
            return False, "文件不可读，没有写进配置。"
        try:
            from PIL import Image
            with Image.open(path) as im:
                im.verify()
        except Exception as exc:  # noqa: BLE001
            return False, f"图片打不开（{type(exc).__name__}: {exc}），没有写进配置。"
        return True, ""

    def _on_pick_background(self) -> None:
        if self._pick_file is not None:
            chosen = self._pick_file()
        else:
            chosen = QFileDialog.getOpenFileName(self, "选择背景图", "", IMAGE_FILTER)[0]
        if not chosen:
            return
        chosen = os.path.abspath(str(chosen).strip())
        ok, reason = self._validate_image(chosen)
        if not ok:
            self.bg_status.setText(reason)
            self.feedback.setText("背景图未保存：" + reason)
            self.feedback.setObjectName("StatusWarn")
            return
        self._appearance()["background"] = chosen
        self._persist(f"背景图已保存：appearance.background = {chosen}。")
        self.refresh()
        self.background_changed.emit(chosen)

    def _on_clear_background(self) -> None:
        self._appearance()["background"] = ""
        self._persist("背景图已清除：appearance.background = \"\"。")
        self.refresh()
        self.background_changed.emit("")

    def _on_dim_changed(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.dim_value.setText(f"{value}%")
        self._appearance()["background_dim"] = value
        self._persist(f"遮罩强度已保存：appearance.background_dim = {value}%。")
        # 有背景图时遮罩变化也要通知主控重绘，避免停留旧遮罩。
        if self.current_background_path():
            self.background_changed.emit(self.current_background_path())

    def _on_opacity_changed(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.opacity_value.setText(f"{value}%")
        self._appearance()["background_opacity"] = value
        self._persist(f"背景透明度已保存：appearance.background_opacity = {value}%。")
        self.opacity_changed.emit(value)

    def _on_pulse_changed(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.pulse_value.setText(f"{value}%")
        self._appearance()["pulse_strength"] = value
        self._persist(f"起伏强度已保存：appearance.pulse_strength = {value}%。")
        self.pulse_changed.emit(value)

    # ---------------- r9.4 音乐播放器 ----------------
    def attach_music(self, engine) -> None:
        """主控把音乐引擎交进来；没有引擎（环境不支持）也能显示原因。"""
        self.music_engine = engine
        if not getattr(self, "has_music", False):
            return
        play = getattr(self, "play_btn", None)
        if engine is None:
            self.set_music_note("这个环境没有音乐引擎，只能记住设置。")
            if play is not None:
                play.setEnabled(False)
            return
        if not getattr(engine, "available", False):
            self.set_music_note(getattr(engine, "reason", "") or "音频输出不可用。")
            if play is not None:
                play.setEnabled(False)
            return
        try:
            if hasattr(self, "refresh_output_devices"):
                self.refresh_output_devices()
            # r9.14：不强制挑设备，直接跟音乐软件一样走系统默认输出
            box = getattr(self, "reactive_box", None)
            if box is not None:
                wanted = bool(self._music().get("reactive", True))
                box.blockSignals(True)
                box.setChecked(wanted)
                box.blockSignals(False)
                if hasattr(engine, "set_reactive"):
                    engine.set_reactive(wanted)
        except Exception:  # noqa: BLE001
            pass
        try:
            engine.state_changed.connect(self._on_music_state)
            engine.message.connect(self.set_music_note)
            engine.finished.connect(self._on_track_finished)
        except Exception:  # noqa: BLE001
            pass
        self.set_music_note(self._audio_hint())

    def _audio_hint(self) -> str:
        engine = getattr(self, "music_engine", None)
        if engine is None:
            return "这个环境没有音乐引擎。"
        if not getattr(engine, "available", False):
            return getattr(engine, "reason", "") or "音频输出不可用。"
        tail = "背景会随音乐起伏" if getattr(engine, "reactive", False) else "波形还没就绪（点播放后生效）"
        return f"{getattr(engine, 'reason', '') or '音频输出就绪'} · {tail}".strip(" ·")

    def set_music_note(self, text: str) -> None:
        note = getattr(self, "music_note", None)
        if note is None:  # 只有外观卡的页没有音乐提示行
            return
        note.setText(str(text or ""))

    def _on_music_state(self, state: str) -> None:
        if getattr(self, "play_btn", None) is None:  # 只有外观的页面没有播放按钮
            return
        self.play_btn.setText("暂停" if state == "playing" else "播放 / 暂停")
        self.set_music_note(self._audio_hint())

    def _on_play_clicked(self) -> None:
        """跟随系统时发系统媒体键；本地模式才用内置播放器。"""
        if self.current_source() == "follow":
            self._on_media_key("play_pause")
            return
        engine = getattr(self, "music_engine", None)
        if engine is None:
            self.set_music_note("这个环境没有音乐引擎。")
            return
        path = self._current_audio_path()
        if not path:
            hint = ("先在歌单里点一首，或者粘一条直链。" if self.current_source() == "net"
                    else "本地音乐库还没选歌：先选一个文件夹或单独选一首。")
            self.set_music_note(hint)
            return
        if engine.path != path:
            if not engine.set_file(path):
                return
        engine.set_volume(int(self._music().get("volume") or 40))
        engine.toggle()

    def _on_stop_clicked(self) -> None:
        engine = getattr(self, "music_engine", None)
        if engine is not None:
            engine.stop()
            self.play_btn.setText("播放")

    def _current_audio_path(self) -> str:
        files = self._music().get("files") or []
        return str(files[0]) if isinstance(files, list) and files else ""

    def _on_tint_changed(self, _index: int) -> None:
        key = str(self.tint_combo.currentData() or "follow")
        self._appearance()["card_tint"] = key
        label = dict(CARD_TINTS).get(key, key)
        self._persist(f"卡片底色已保存：appearance.card_tint = {key}（{label}）。")
        self.tint_changed.emit(key)

    @staticmethod
    def _validate_audio(path: str) -> tuple[bool, str]:
        if not path or not os.path.isfile(path):
            return False, "文件不存在，没有写进配置。"
        if not os.access(path, os.R_OK):
            return False, "文件不可读，没有写进配置。"
        return True, ""

    def _on_pick_audio(self) -> None:
        if self._pick_audio is not None:
            chosen = self._pick_audio()
        else:
            chosen = QFileDialog.getOpenFileName(self, "选择背景音乐", "", MUSIC_FILTER)[0]
        if not chosen:
            return
        chosen = os.path.abspath(str(chosen).strip())
        ok, reason = self._validate_audio(chosen)
        if not ok:
            self.music_status.setText(reason)
            self.feedback.setText("背景音乐未保存：" + reason)
            self.feedback.setObjectName("StatusWarn")
            return
        music = self._music()
        music["files"] = [chosen]
        music["enabled"] = True
        music["file"] = chosen
        self._persist(f"背景音乐已保存：music.files = [ {chosen} ]，music.enabled = True。")
        engine = getattr(self, "music_engine", None)
        if engine is not None and getattr(engine, "available", False):
            engine.set_file(chosen)
            engine.set_volume(int(music.get("volume") or 40))
        self.refresh()

    def _on_clear_audio(self) -> None:
        music = self._music()
        music["files"] = []
        music["enabled"] = False
        self._persist("背景音乐已清除：music.files = []，music.enabled = False。")
        self.refresh()

    def _on_music_enabled(self, checked: bool) -> None:
        self._music()["enabled"] = bool(checked)
        self._persist(f"背景音乐开关已保存：music.enabled = {bool(checked)}。")

    def _on_volume_changed(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        self.volume_value.setText(f"{value}%")
        self._music()["volume"] = value
        self._persist(f"音量已保存：music.volume = {value}。")

    # ---------------- 刷新（只刷数据，不重建控件） ----------------
    def refresh(self) -> None:
        appearance = self._appearance()
        music = self._music()

        if self.has_look:
            self._refresh_look(appearance)
        if self.has_music:
            self._refresh_music(music)
            self._sync_music_settings()

        self.scope_note.setText(
            ("配色点了就换；背景图、透明度、遮罩、起伏强度都写进配置，下次打开还在。"
             if not self.has_music else
             "来源、音源、音量都写进配置，下次打开还在。")
        )


class MusicPage(AppearancePage):
    """r9.7：独立「音乐」页（导航里单独一项），只有音乐相关的卡，没有配色/背景。"""

    def __init__(self, cfg: dict, runner=None, parent=None,
                 pick_file=None, pick_audio=None) -> None:
        super().__init__(cfg, runner=runner, parent=parent, pick_file=pick_file,
                         pick_audio=pick_audio, section="music")
