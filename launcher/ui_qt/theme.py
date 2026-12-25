"""UI19.8 Qt 主题：两色体系（一套灰阶底色 + 一支强调色）。

用户口径（原话）：“背景颜色就调一种颜色或两个搭配，太乱了，不好看”，
随后纠正：“不要以竹子为色，比如直接白或者是淡灰”。

所以这里只保留：

* **一种底色**：一套灰阶明度阶梯（``base → base_1 → base_2 → base_3 → base_4``），
  主窗口、导航栏、页面、卡片、抽屉、弹窗全用这一支灰，层次靠明度差，不引入第二种颜色。
* **一支强调色**：只用于主按钮、选中态、当前导航项、进度条、链接、输入框聚焦边；
  默认方案下它就是中性深墨灰 ``#2B2F33``，不是绿色。
* 其余状态（警告、失败、删除）不再用红橙紫蓝，改用灰阶 + 字重 + 文案区分。

六套预置方案 ``bright``（默认，白底）/ ``mist``（淡灰）/ ``dark``（深色）/ ``blue``（灰蓝）/ ``sakura``（樱花粉）/ ``lavender``（淡紫），
每套内部同样只有“一底色 + 一强调色”，由 ``appearance.theme`` 选择，不做渐变、不做彩色皮肤。
旧键 ``ui.qt_theme`` 仍可读（见 ``config.migrate_appearance``）。
"""
from __future__ import annotations

import sys

#: 界面字体族：Windows 用微软雅黑，macOS 优先苹方（PingFang SC），其它系统用 Noto/思源。
#: 只影响字体栈，不改变任何尺寸与配色。
_FONT_STACK = (
    '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC"'
    if sys.platform == "darwin"
    else '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"'
)

def _mk(**colors) -> dict:
    """一套方案 = 一种底色（明度阶梯） + 一支强调色；不再引入第二种色相。"""
    palette = dict(colors)
    # 兼容旧键名（其它模块通过 PALETTE["rice"]/["card"]/["bamboo"] 取色）
    palette.update({
        "rice": colors["base"],
        "card": colors["base_1"],
        "pale": colors["base_2"],
        "ink_2": colors["base"],
        "ink_3": colors["base_1"],
        "bamboo": colors["accent"],
        "bamboo_d": colors["accent_hover"],
        "bamboo_l": colors["accent_dim"],
        "warn": colors["text_dim"],
        "danger": colors["text_dim"],
        #: 报错文字专用（角色名不合规等）。四套主题统一一支暗红，不参与主题换色。
        "error": "#A33A2E",
    })
    return palette


#: 预置方案（默认“明亮”：白底 + 淡灰 + 中性深墨灰强调，无彩色）。
#: 每套内部同样只有“一底色 + 一强调色”，没有渐变、没有彩色块。
THEMES = {
    # 明亮（默认）：白页面 + 淡灰分区 + 中性墨灰强调
    "bright": _mk(
        base="#FFFFFF", base_1="#FFFFFF", base_2="#F5F5F5", base_3="#EDEDED",
        base_4="#E4E4E4", line="#E6E6E6", line_strong="#D2D2D2", ink="#F5F5F5",
        text="#1B1B1B", text_dim="#3D3D3D", muted="#6B7280",
        accent="#2B2F33", accent_hover="#1F2226", accent_dim="#E7E9EB", on_accent="#FFFFFF",
    ),
    # 淡灰：整体再暗一档，仍然是同一个灰体系
    "mist": _mk(
        base="#F0F0F0", base_1="#FAFAFA", base_2="#E9E9E9", base_3="#E1E1E1",
        base_4="#D9D9D9", line="#DFDFDF", line_strong="#CBCBCB", ink="#E9E9E9",
        text="#1B1B1B", text_dim="#3D3D3D", muted="#6B7280",
        accent="#2B2F33", accent_hover="#1F2226", accent_dim="#DDE0E3", on_accent="#FFFFFF",
    ),
    # 深色：深灰底 + 浅灰文字，强调色是中性灰白（没有绿色）
    "dark": _mk(
        base="#171717", base_1="#1E1E1E", base_2="#242424", base_3="#2B2B2B",
        base_4="#333333", line="#2C2C2C", line_strong="#3A3A3A", ink="#131313",
        text="#E8E8E8", text_dim="#C6C6C6", muted="#9A9A9A",
        accent="#E8EAEC", accent_hover="#FFFFFF", accent_dim="#313131", on_accent="#151515",
    ),
    # 低饱和蓝：白底不变，只把强调色换成灰蓝（唯一一处有色）
    "blue": _mk(
        base="#FFFFFF", base_1="#FFFFFF", base_2="#F4F4F4", base_3="#ECECEC",
        base_4="#E3E3E3", line="#E3E3E3", line_strong="#D0D0D0", ink="#F5F5F5",
        text="#1B1B1B", text_dim="#3D3D3D", muted="#6B7280",
        accent="#5B7C99", accent_hover="#4C6A85", accent_dim="#E7EDF3", on_accent="#FFFFFF",
    ),
    # r9.4 樱花粉：白底 + 淡粉分区，强调色是低饱和樱粉（用户点名的「粉色」）
    "sakura": _mk(
        base="#FFFFFF", base_1="#FFFFFF", base_2="#FBF3F5", base_3="#F6E9ED",
        base_4="#EFDDE3", line="#F0E2E6", line_strong="#E2C9D1", ink="#FBF3F5",
        text="#241A1D", text_dim="#4A373D", muted="#8A767C",
        accent="#C9788C", accent_hover="#B4657A", accent_dim="#F9E7EC", on_accent="#FFFFFF",
    ),
    # r9.4 淡紫：白底 + 淡紫分区，强调色是低饱和紫（用户点名的「淡紫色」）
    "lavender": _mk(
        base="#FFFFFF", base_1="#FFFFFF", base_2="#F7F4FC", base_3="#EFEAF8",
        base_4="#E4DCF2", line="#EDE7F7", line_strong="#D6CBE8", ink="#F7F4FC",
        text="#1E1A26", text_dim="#3F3850", muted="#7B7391",
        accent="#8B7BC8", accent_hover="#7765B6", accent_dim="#F0EBFB", on_accent="#FFFFFF",
    ),
}
THEME_ORDER = ("bright", "mist", "dark", "blue", "sakura", "lavender")
THEME_LABELS = {
    "bright": "明亮（默认）",
    "mist": "淡灰",
    "dark": "深色",
    "blue": "灰蓝",
    "sakura": "樱花粉",
    "lavender": "淡紫",
}
DEFAULT_THEME = "bright"
#: 兼容旧代码：默认主题的色板
PALETTE = THEMES[DEFAULT_THEME]
#: r9.4：有背景图时要追加这套「让页面透出去」的规则，否则 QSS 的
#: ``QWidget#Page { background: base }`` 会把背景图整块盖住（用户看到的永远是白底）。
BACKDROP_QSS = """
QMainWindow, QWidget#Root, QStackedWidget, QWidget#Page,
QScrollArea, QScrollArea > QWidget > QWidget,
QScrollArea > QWidget > QWidget > QWidget { background: transparent; }
"""

QSS = """
/* r9.4：滑块跟主题强调色走，不再吃系统默认蓝 */
QSlider::groove:horizontal { height: 4px; background: %(base_4)s; border-radius: 2px; }
QSlider::sub-page:horizontal { height: 4px; background: %(accent)s; border-radius: 2px; }
QSlider::handle:horizontal { width: 12px; height: 12px; margin: -5px 0; border-radius: 6px;
    background: %(accent)s; border: 1px solid %(accent_hover)s; }
QSlider::handle:horizontal:hover { background: %(accent_hover)s; }

* { font-family: %(font_stack)s, sans-serif;
    font-size: 13px; color: %(text)s; }
QMainWindow, QWidget#Page { background: %(base)s; }

/* 顶部导航：和页面同一支灰，只低一档明度 */
QFrame#NavBar { background: %(ink)s; border-bottom: 1px solid %(line)s; }
QLabel#Brand { color: %(text)s; font-size: 15px; font-weight: 600; padding: 0; }
/* r8.6：下载页分组 chips（正式/预览/远古/愚人节），选中=强调色描边，不铺色块 */
QPushButton#Chip {
    color: %(muted)s; background: %(base_2)s; border: 1px solid %(line)s;
    border-radius: 12px; padding: 4px 12px; font-size: 12px;
}
QPushButton#Chip:hover { color: %(text)s; border-color: %(line_strong)s; }
QPushButton#Chip:checked { color: %(accent)s; border-color: %(accent)s; background: %(base_1)s; font-weight: 600; }
QPushButton#Chip:disabled { color: %(muted)s; background: %(base_3)s; border-color: %(line)s; }
QLabel#BrandCN { color: %(muted)s; font-size: 11px; padding: 0 10px 0 4px; }
/* r8.3：账户卡第三行是角色名称，要比说明文字醒目一档（不是品牌小字） */
QLabel#RoleName { color: %(text)s; font-size: 13px; font-weight: 600; padding: 2px 0; }
/* r8.3：角色名/用户名不合规时的就地提示（全界面唯一的红色，只用于报错，不做装饰） */
QLabel#FieldError { color: %(error)s; font-size: 11px; padding: 0 0 0 2px; }
QPushButton#NavButton {
    color: %(muted)s; background: %(ink)s; border: none; padding: 10px 16px;
    border-bottom: 3px solid %(ink)s; font-size: 13px;
}
QPushButton#NavButton:hover { background: %(base_1)s; color: %(text)s; }
QPushButton#NavButton:checked {
    color: %(text)s; background: %(base_1)s; border-bottom: 3px solid %(accent)s;
}

/* 卡片：同一底色 + 一级明度差 + 一条灰描边（不做阴影、不做渐变） */
QFrame#Card, QFrame#CardBox { background: %(base_1)s; border: 1px solid %(line)s; border-radius: 10px; }
QFrame#StatusBar { background: %(base_1)s; border-top: 1px solid %(line)s; }
/* r9.9：音乐页——歌曲列表 / 表头 / 空态 / 底部播放条（照音乐软件的样子排） */
QListWidget#NetList {
    background: %(base_1)s; border: 1px solid %(line)s; border-radius: 8px;
    outline: none; padding: 2px 0;
}
QListWidget#NetList::item { height: 26px; padding-left: 4px; border: none; }
QListWidget#NetList::item:alternate { background: %(base_2)s; }
QListWidget#NetList::item:hover { background: %(base_3)s; }
QListWidget#NetList::item:selected { background: %(accent)s; color: %(base_1)s; }
/* r9.9：歌曲表（QTableWidget）—— 表头、交替行、选中行 */
QTableWidget#NetList {
    background: %(base_1)s; border: 1px solid %(line)s; border-radius: 8px;
    alternate-background-color: %(base_2)s; gridline-color: %(base_1)s;
}
QTableWidget#NetList::item { padding: 3px 6px; border: none; }
QTableWidget#NetList::item:selected { background: %(accent)s; color: %(base_1)s; }
QHeaderView::section {
    background: %(base_3)s; color: %(muted)s; border: none;
    border-bottom: 1px solid %(line)s; padding: 4px 6px; font-size: 12px;
}
QLabel#NetHead { color: %(muted)s; font-size: 12px; padding: 2px 6px; }
QLabel#NetEmpty {
    color: %(muted)s; background: %(base_2)s; border: 1px dashed %(line_strong)s;
    border-radius: 8px; font-size: 12px;
}
QFrame#PlayerBar { background: %(base_2)s; border: 1px solid %(line)s; border-radius: 10px; }
QLabel#NowPlaying { color: %(text)s; font-weight: 600; padding-left: 2px; }

QFrame#DownloadDrawer { background: %(base_1)s; border-top: 1px solid %(line)s; }

QLabel#CardTitle { font-size: 13px; font-weight: 600; color: %(text)s; }
/* r8.0：导航栏右上角「当前界面：Qt」标识 */
QLabel#UiBadge {
    color: %(muted)s; background: %(base_2)s; border: 1px solid %(line)s;
    border-radius: 10px; padding: 3px 10px; font-size: 12px;
}
QLabel#HeroTitle { font-size: 20px; font-weight: 600; color: %(text)s; }
QLabel#Muted, QLabel#StatusText { color: %(muted)s; }
QLabel#StatusOk { color: %(accent)s; font-weight: 600; }
/* 警告/失败不再用红橙：灰阶 + 字重，靠文案说清楚 */
QLabel#StatusWarn { color: %(text_dim)s; font-weight: 600; }
QLabel#StatusDanger { color: %(text_dim)s; font-weight: 600; }

/* 按钮 */
QPushButton {
    background: %(base_2)s; color: %(text)s; border: 1px solid %(line)s;
    border-radius: 8px; padding: 7px 14px;
}
QPushButton:hover { background: %(base_3)s; border-color: %(line_strong)s; }
QPushButton:pressed { background: %(base_4)s; }
QPushButton:disabled { color: %(muted)s; background: %(base_1)s; border-color: %(line)s; }
QPushButton#Primary {
    background: %(accent)s; color: %(on_accent)s; border: 1px solid %(accent)s; font-weight: 600;
}
QPushButton#Primary:hover { background: %(accent_hover)s; border-color: %(accent_hover)s; }
QPushButton#Primary:disabled { background: %(base_2)s; color: %(muted)s; border-color: %(line)s; }
QPushButton#ThemeOption {
    background: %(base_1)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 10px;
    text-align: left; padding: 0;
}
QPushButton#ThemeOption:hover { border-color: %(line_strong)s; background: %(base_2)s; }
QPushButton#ThemeOption:checked { border: 2px solid %(accent)s; background: %(accent_dim)s; }
/* 危险操作改用灰阶描边（不再有红色块） */
QPushButton#Danger {
    background: %(base_1)s; color: %(text_dim)s; border: 1px solid %(line_strong)s;
}
QPushButton#Danger:hover { background: %(base_3)s; color: %(text)s; }
QPushButton#Ghost {
    background: %(base_1)s; color: %(text_dim)s; border: 1px solid %(line)s;
}
QPushButton#Ghost:hover { background: %(base_2)s; color: %(text)s; }
/* r8.1：首页「选择版本 / 版本设置」放大一档，放在启动按钮正下方 */
QPushButton#GhostLarge {
    background: %(base_1)s; color: %(text)s; border: 1px solid %(line_strong)s;
    border-radius: 8px; font-size: 14px; padding: 10px 20px;
}
QPushButton#GhostLarge:hover { background: %(base_2)s; color: %(accent)s; border-color: %(accent)s; }
QLabel#FootInfo { color: %(text_dim)s; font-size: 13px; }
QPushButton#Mode { background: %(base_2)s; color: %(text_dim)s; }
QPushButton#Mode:checked {
    background: %(accent_dim)s; color: %(accent)s; border-color: %(accent)s; font-weight: 600;
}
QPushButton#DockButton {
    background: %(base_3)s; color: %(text)s; border: 1px solid %(line_strong)s;
    border-radius: 18px; padding: 7px 12px; font-weight: 600;
}
QPushButton#DockButton:hover { background: %(base_4)s; }

/* 输入：比卡片再高一级明度，聚焦时才出现强调色 */
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {
    background: %(base_2)s; color: %(text)s; border: 1px solid %(line)s;
    border-radius: 6px; padding: 6px 8px;
    selection-background-color: %(accent_dim)s; selection-color: %(text)s;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border-color: %(accent)s;
}
QComboBox QAbstractItemView {
    background: %(base_2)s; color: %(text)s; border: 1px solid %(line_strong)s;
    selection-background-color: %(accent_dim)s; selection-color: %(text)s;
}

/* 列表 / 表格：不透明底色，alternate 只差一级明度 */
QListWidget, QTableWidget, QTableView, QTreeWidget {
    background: %(base_1)s; color: %(text)s; border: 1px solid %(line)s; border-radius: 8px;
    alternate-background-color: %(base_2)s;
}
QListWidget::item, QTreeWidget::item { padding: 7px 10px; border-radius: 6px; }
/* r8.1 修：表格单元格必须显式给底色和字色。缺这条时默认 delegate 用未设色的
   palette 画 item 背景，实机就是「一行一行全黑、字几乎看不见」（r8.0 就带这个坑）。 */
QTableView::item, QTableWidget::item { background: %(base_1)s; color: %(text)s; }
QListWidget::item:hover { background: %(base_2)s; }
QListWidget::item:selected, QTreeWidget::item:selected,
QTableWidget::item:selected, QTableView::item:selected {
    background: %(accent_dim)s; color: %(text)s;
}
QHeaderView::section { background: %(base_2)s; color: %(muted)s; border: none; padding: 6px; }
QTableCornerButton::section { background: %(base_2)s; border: none; }

/* 滚动条：全程灰阶，滑块悬停才给强调色 */
QScrollBar:vertical { background: %(base)s; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(line_strong)s; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: %(accent)s; }
QScrollBar:horizontal { background: %(base)s; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: %(line_strong)s; border-radius: 5px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: %(base)s; }

QProgressBar {
    background: %(base_2)s; color: %(text_dim)s; border: 1px solid %(line)s;
    border-radius: 6px; height: 10px; text-align: center;
}
QProgressBar::chunk { background: %(accent)s; border-radius: 5px; }

QToolTip { background: %(base_3)s; color: %(text)s; border: 1px solid %(line_strong)s; padding: 4px 6px; }
QCheckBox, QRadioButton { color: %(text_dim)s; }
QGroupBox { border: 1px solid %(line)s; border-radius: 8px; margin-top: 10px; }
QGroupBox::title { color: %(muted)s; subcontrol-origin: margin; left: 10px; }
QMenu { background: %(base_2)s; border: 1px solid %(line_strong)s; }
QMenu::item:selected { background: %(accent_dim)s; color: %(text)s; }
"""


def palette(name: str | None = None) -> dict:
    """取主题色板；未知名字回落到深色。"""
    return THEMES.get(str(name or DEFAULT_THEME), THEMES[DEFAULT_THEME])


def stylesheet(name: str | None = None) -> str:
    """返回已填充配色的 QSS 字符串（字体栈按平台注入）。"""
    values = dict(palette(name))
    values["font_stack"] = _FONT_STACK
    return QSS % values


#: 允许出现的“有色”只有灰蓝这一支（其余全部是灰阶/黑白）
ACCENT_HEXES = {"#5B7C99", "#4C6A85", "#E7EDF3"}
#: 明确禁止再出现的绿色系（竹绿整套已删除，防止残留）
BANNED_HEXES = {
    "#7FB88A", "#6DA47A", "#6D9E77", "#5E9A6B", "#518556", "#51845C",
    "#4E855A", "#4f8a5b", "#356b43", "#a9cfb1", "#2C3A30", "#DCEBDF", "#DFEBE1",
    "#4f8a5b", "#a9cfb1", "#2c3a30",
}

#: r9.4：有背景图时的「玻璃卡片」——卡片底用半透明 rgba，背景图和音乐起伏能从
#: 卡片后面透出来（用户说的「就像模组那种一样」），文字仍压在 205/255 的不透明层上。
GLASS_QSS = """
/* r9.8：卡片底色加实（185→238、导航 225→245）—— 半透明太狠时背景图的花纹会
   从字下面透出来，字看成一团重影（用户拍屏反馈）。现在只留一点点透，字清楚。 */
QFrame#Card, QFrame#CardBox { background: rgba({r},{g},{b},238); border: 1px solid rgba({lr},{lg},{lb},170); }
QFrame#NavBar { background: rgba({nr},{ng},{nb},245); }
"""
