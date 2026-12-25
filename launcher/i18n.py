"""r9.3 界面中英切换。

思路：界面上的中文文案本身就是 key。切到英文时按 ``EN`` 表替换，切回中文时
按反查表还原。这样不用重写每个控件的构造代码，也不会把用户数据（路径、版本号、
模组名）误翻——只翻表里显式收录的词。

用法：
- 取值：``i18n.language(cfg)`` → ``"zh"`` / ``"en"``
- 单个字符串：``i18n.tr("保存")``
- 整棵控件树：``i18n.apply_tree(widget)``（会处理 QLabel/QPushButton/QCheckBox/
  QRadioButton/QComboBox 选项/QLineEdit 占位符/窗口标题）

未收录的文案原样显示（中文），绝不猜译。
"""
from __future__ import annotations

import locale

from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QLabel, QLineEdit, QWidget,
)

LANGS = (("zh", "中文"), ("en", "English"))
DEFAULT_LANG = "zh"

#: 中文 → 英文。只收界面固定文案；带 {占位符} 的动态串不在此列（原样中文）。
EN: dict[str, str] = {
    # ---- 顶栏 / 底栏 ----
    "首页 / 启动": "Home",
    "游戏版本下载": "Downloads",
    "外观": "Appearance",
    "设置": "Settings",
    "当前界面：Qt": "UI: Qt",
    "下载中心": "Downloads",
    "仅使用 Python 标准库 / PySide6 · 不含官方游戏文件":
        "Python stdlib / PySide6 only · no official game files",

    # ---- 通用按钮 ----
    "保存": "Save",
    "保存设置": "Save settings",
    "关闭": "Close",
    "取消": "Cancel",
    "确定": "OK",
    "删除": "Delete",
    "刷新": "Refresh",
    "重试": "Retry",
    "展开": "Expand",
    "收起": "Collapse",
    "复制": "Copy",
    "浏览…": "Browse…",
    "选择文件夹…": "Choose folder…",
    "选择图片…": "Choose image…",
    "选择音频…": "Choose audio…",
    "清除": "Clear",
    "恢复默认": "Reset",
    "安装": "Install",
    "开始安装": "Start install",
    "选择加载器": "Choose loader",
    "刷新版本清单": "Refresh version list",
    "检查更新": "Check update",
    "下载并更新": "Download & update",
    "备份当前实例": "Back up instance",
    "自动安装 Java": "Auto-install Java",
    "手动选择 java…": "Pick java manually…",
    "重新探测": "Re-detect",
    "上一页": "Prev",
    "下一页": "Next",
    "管理已装模组": "Manage installed mods",
    "导入本地文件…": "Import local file…",
    "导入": "Import",
    "启用 / 禁用": "Enable / disable",
    "打开模组文件夹": "Open mods folder",
    "打开目录": "Open folder",
    "删除这个版本…": "Delete this version…",
    "选择版本": "Choose version",
    "版本设置": "Version settings",
    "启动游戏": "Launch",
    "停止": "Stop",
    "切换": "Switch",
    "保存离线账户": "Save offline account",
    "登录微软账号": "Sign in with Microsoft",
    "登录外置账户": "Sign in (external)",
    "退出登录": "Sign out",
    "分析最近一次崩溃": "Analyze last crash",
    "重新检测": "Re-check",

    # ---- 页面标题 / 分区 ----
    "下载": "Downloads",
    "原版游戏": "Vanilla",
    "模组": "Mods",
    "整合包": "Modpacks",
    "地图": "Worlds",
    "数据包": "Data packs",
    "资源包": "Resource packs",
    "光影包": "Shaders",
    "── 社区资源 ──": "── Community ──",
    "游戏版本": "Game version",
    "最新版本": "Latest version",
    "版本下载源：": "Version source:",
    "当前安装": "Current install",
    "配色方案": "Color scheme",
    "背景图": "Background",
    "卡片底色": "Card tint",
    "背景音乐": "Background music",
    "音量：": "Volume:",
    "背景遮罩强度：": "Background dim:",
    "游戏目录：": "Game folder:",
    "版本名": "Name",
    "版本号": "Version",
    "加载器": "Loader",
    "概览": "Overview",
    "启动设置": "Launch settings",
    "Java 与内存": "Java & memory",
    "渲染模式": "Render mode",
    "关于": "About",
    "网络代理（可选）": "Proxy (optional)",
    "启动器更新": "Launcher update",
    "角色名": "Role name",
    "用户名": "Username",
    "密码": "Password",
    "服务器": "Server",
    "已保存的账户": "Saved accounts",
    "状态": "Status",
    "大小": "Size",
    "── 社区资源 ──": "── Community ──",
    "游戏版本": "Game version",
    "原版游戏": "Vanilla",
    "整合包": "Modpacks",
    "地图": "Worlds",
    "数据包": "Data packs",
    "资源包": "Resource packs",
    "光影包": "Shaders",
    "模组文件": "Mod file",
    "资源": "Resource",
    "下载量": "Downloads",
    "类型": "Type",
    "加载器选择": "Loader",
    "兼容": "Compatible",
    "发布时间": "Published",
    "操作": "Action",

    # ---- 状态 / 提示 ----
    "暂无安装任务": "No install task",
    "排队中": "Queued",
    "下载中": "Downloading",
    "下载中…": "Downloading…",
    "正在安装…": "Installing…",
    "安装中": "Installing",
    "安装完成": "Install finished",
    "安装失败": "Install failed",
    "已取消": "Cancelled",
    "已取消（已下载的文件保留）": "Cancelled (downloaded files kept)",
    "已完成": "Done",
    "未启动": "Not running",
    "运行中": "Running",
    "排队": "Queued",
    "失败": "Failed",
    "完成": "Done",
    "已启用": "Enabled",
    "已禁用": "Disabled",
    "版本清单：未加载": "Version list: not loaded",
    "本地缓存": "local cache",
    "官方源": "official",
    "BMCLAPI 镜像": "BMCLAPI mirror",
    "全部版本": "All versions",
    "全部加载器": "All loaders",
    "全部类型": "All types",
    "点任意条目即可查看可装版本。": "Click any entry to see installable versions.",
    "双击一行可以启用 / 禁用。": "Double-click a row to enable / disable.",
    "已装模组": "Installed mods",
    "导入本地资源": "Import local resources",
    "外观": "Appearance",
    "设置": "Settings",
}


#: 第二批：页面正文（r9.3 一起收；没收到的句子仍是中文）
_EN_BODY = {
    # 外观页
    "每套只有两种颜色：一个底色 + 一个强调色。点一下立刻换。":
        "Each scheme has just two colors: a base and an accent. Click to switch.",
    "选一张本地图片铺在窗口底部；压暗一点能让文字更清楚。":
        "Pick a local image to sit behind the window; dimming keeps text readable.",
    "只在灰阶里选，不引入彩色；跟背景图一起决定卡片的通透程度。":
        "Greyscale only; works with the background to set card transparency.",
    "选一首本地音频，启动时自动播放。播放器与随音乐起伏的背景下一版上线，这一版先记住文件与音量。":
        "Pick a local track to play on startup. The player and audio-reactive background land next version; this build only remembers the file and volume.",
    "启动时播放背景音乐": "Play background music on startup",
    "未选择音频文件": "No audio file chosen",
    "未选择音频文件。": "No audio file chosen.",
    "未设置背景图": "No background image",
    "当前未设置背景图。": "No background image set.",
    "背景遮罩强度": "Background dim",
    "配色点了就换；背景图、压暗强度、卡片底色和音乐写进配置，下次打开还在。":
        "Color scheme applies instantly; background, dim, card tint and music are saved.",
    "明亮（默认）": "Bright (default)",
    "淡灰": "Soft grey",
    "深色": "Dark",
    "灰蓝": "Slate blue",
    "白页面 + 淡灰分区 + 中性墨灰强调，完全没有彩色。":
        "White page, soft grey blocks, neutral ink accent — no color at all.",
    "淡灰底，比“明亮”暗一档，长时间看更不刺眼。":
        "A softer grey base, one step darker than Bright.",
    "深灰底 + 浅灰文字，强调色是灰白，夜里用。":
        "Dark base with light text — for night use.",
    "白底不变，只把强调色换成低饱和灰蓝（唯一一处有色）。":
        "Same white base, only the accent turns slate blue.",

    # 首页
    "当前启动状态": "Launch status",
    "当前实例": "Instance",
    "游戏版本": "Game version",
    "内存": "Memory",
    "启动状态": "State",
    "最近日志": "Recent log",
    "未登录": "Not signed in",
    "已保存的账户": "Saved accounts",
    "离线登录": "Offline",
    "正版登录": "Microsoft",
    "外置登录": "External",
    "启动": "Launch",
    "选择版本": "Choose version",
    "还没有账户：先在下面选一种登录方式": "No account yet — pick a sign-in method below",
    "还没有账户。在下面选一种登录方式创建第一个。":
        "No account yet. Create one with a method below.",
    "先在下面选一种登录方式": "Pick a sign-in method below",
    "还没有账户，点下面的按钮创建第一个。": "No account yet — create one with the buttons below.",
    "启动游戏": "Launch game",
    "分析最近一次崩溃": "Analyze last crash",

    # 下载 / 版本页
    "官方清单 · 版本与加载器": "Official list · versions & loaders",
    "版本列表已收起": "Version list collapsed",
    "版本清单获取失败": "Failed to load version list",
    "正在加载版本清单…": "Loading version list…",
    "准备安装…": "Preparing…",
    "阶段：空闲": "Stage: idle",
    "搜索名称 / 关键词，回车搜索…": "Search name / keyword, press Enter…",
    "第 0 条 / 共 0 条": "0 / 0",
    "来源": "Source",
    "官方源": "official",
    "BMCLAPI 镜像": "BMCLAPI",
    "刷新版本清单": "Refresh list",

    # 设置页
    "设置": "Settings",
    "改动会写进 config.json，保存后立即生效。":
        "Changes are written to config.json and apply on save.",
    "界面语言": "Language",
    "语言": "Language",
    "跟随系统（auto）": "Follow system (auto)",
    "切换后立即重绘整个界面，并写进 config.json 的 ui.language。":
        "Switches the whole UI instantly and saves to config.json (ui.language).",

    # 模组管理
    "── 社区资源 ──": "── Community ──",
    "游戏版本": "Game version",
    "原版游戏": "Vanilla",
    "整合包": "Modpacks",
    "地图": "Worlds",
    "数据包": "Data packs",
    "资源包": "Resource packs",
    "光影包": "Shaders",
    "模组文件": "Mod file",
    "启用 / 禁用": "Enable / disable",
    "打开模组文件夹": "Open mods folder",
    "双击一行可以启用 / 禁用。": "Double-click a row to enable / disable.",
}
EN.update(_EN_BODY)

#: 第三批：首页动态值（refresh 里拼的）
_EN_HOME = {
    "UUID：未生成": "UUID: not generated",
    "未登录；点击下方按钮打开微软设备码登录。": "Not signed in — use the button below for Microsoft device-code login.",
    "未登录；需服务器地址、用户名与密码。": "Not signed in — needs server, username and password.",
    "运行中": "Running",
    "未启动": "Stopped",
    "未检测到（可在设置中指定）": "Not detected (set it in Settings)",
    "默认实例": "Default instance",
    "已保存的账户": "Saved accounts",
    "全局设置": "global",
    "默认值": "default",
    "原版（Vanilla）": "Vanilla",
    "默认实例（default）": "Default instance (default)",
    "（全局设置）": " (global)",
    "（默认）": " (default)",
}
EN.update(_EN_HOME)

#: 英文 → 中文（反向还原用；同义英文取第一条）
ZH: dict[str, str] = {}
for _zh, _en in EN.items():
    ZH.setdefault(_en, _zh)


def _system_lang() -> str:
    try:
        name = locale.getlocale()[0] or ""
    except Exception:  # noqa: BLE001
        name = ""
    return "en" if str(name).lower().startswith("en") else "zh"


def language(cfg: dict | None = None) -> str:
    """当前界面语言：``zh`` / ``en``；配置为 auto 时跟系统。"""
    if not cfg:
        return _CURRENT
    value = str(((cfg.get("ui") or {}).get("language")) or DEFAULT_LANG).lower()
    if value in ("zh", "en"):
        return value
    return _system_lang()


_CURRENT = "zh"
_AUTO = False


def set_language(lang: str) -> None:
    global _CURRENT, _AUTO
    value = str(lang or "auto").lower()
    if value in ("zh", "en"):
        _CURRENT, _AUTO = value, False
    else:
        _CURRENT, _AUTO = _system_lang(), True


def tr(text: str) -> str:
    """按当前语言翻译一条文案；没有收录就原样返回。"""
    if _CURRENT != "en":
        return text
    return EN.get(text, text)


#: 带数字的固定句式（动态拼接用）。中文原文 → 英文模板
TEMPLATES = {
    "下载中心 · 暂无任务": "Downloads · no task",
    "下载中心 · {total} 个任务（{running} 个进行中）":
        "Downloads · {total} task(s), {running} running",
    "版本清单：{count} 条（来源：{source}）": "Version list: {count} entries ({source})",
    "第 {page} 页 / 共 {pages} 页": "Page {page} / {pages}",
    "阶段：{stage}": "Stage: {stage}",
    "版本清单：未加载": "Version list: not loaded",
    "版本清单：{count} 条（来源：官方源缓存）": "Version list: {count} entries (official cache)",
    "{label}清单：未加载": "{label} list: not loaded",
    "{label}清单：已载入 {loaded} 条 / 共 {total} 条（来源：Modrinth）":
        "{label}: {loaded} loaded / {total} total (Modrinth)",
    "{label}清单：{count} 条（来源：Modrinth）": "{label}: {count} entries (Modrinth)",
    "当前：{name}。点别的方案就立刻换。": "Current: {name}. Click another to switch.",
    "已保存的账户（{count}）": "Saved accounts ({count})",
    "版本：{value}": "Version: {value}",
    "版本：未选择": "Version: not selected",
    "加载器：{value}": "Loader: {value}",
    "内存：{mb} MB": "Memory: {mb} MB",
    "{name}（{id}）": "{name} ({id})",
    "{mb} MB（{src}）": "{mb} MB ({src})",
}


def tpl(key: str, **kwargs) -> str:
    """固定句式翻译：先取模板（英文时用 TEMPLATES），再填参数。"""
    text = TEMPLATES.get(key, key) if _CURRENT == "en" else key
    try:
        return text.format(**kwargs)
    except Exception:  # noqa: BLE001
        return text


def tr_back(text: str) -> str:
    return ZH.get(text, text)


def _translate_widget(widget: QWidget) -> None:
    if isinstance(widget, QLabel):
        text = widget.text()
        if text:
            new = tr(text) if _CURRENT == "en" else tr_back(text)
            if new != text:
                widget.setText(new)
        return
    if isinstance(widget, QAbstractButton):
        text = widget.text()
        if text:
            new = tr(text) if _CURRENT == "en" else tr_back(text)
            if new != text:
                widget.setText(new)
        return
    if isinstance(widget, QComboBox):
        # 选项文字按表替换，数据（userData）不动
        if _CURRENT == "en":
            for i in range(widget.count()):
                text = widget.itemText(i)
                new = EN.get(text)
                if new:
                    widget.setItemText(i, new)
        else:
            for i in range(widget.count()):
                text = widget.itemText(i)
                new = ZH.get(text)
                if new:
                    widget.setItemText(i, new)
        return
    if isinstance(widget, QLineEdit):
        holder = widget.placeholderText()
        if holder:
            new = tr(holder) if _CURRENT == "en" else tr_back(holder)
            if new != holder:
                widget.setPlaceholderText(new)


def apply_tree(root: QWidget) -> None:
    """把整棵控件树的文案按当前语言刷一遍（可反复调用，双向生效）。"""
    if root is None:
        return
    _translate_widget(root)
    for child in root.findChildren(QWidget):
        _translate_widget(child)
    title = root.windowTitle()
    if title:
        new = tr(title) if _CURRENT == "en" else tr_back(title)
        if new != title:
            root.setWindowTitle(new)


def coverage() -> dict:
    """给交付说明用的覆盖统计（收录条数）。"""
    return {"entries": len(EN), "langs": [k for k, _ in LANGS]}
