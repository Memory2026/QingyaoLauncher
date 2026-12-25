"""界面文案锁定表（UI19.11）。

用户口径（原话）：“那些按钮就按照图片一样字也不要改”。

所以所有界面字符串从这里取，一处改动即全界面生效；测试逐条断言界面文本与本表**完全相等**，
防止后续被“优化措辞”“重排”。

注意：全角括号、全角冒号、斜杠前后的空格、破折号都按截图逐字保留，不要顺手改。
"""
from __future__ import annotations

import re

from . import branding

# 顶部品牌
BRAND = branding.APP_NAME  # Qingyao

# 导航（顺序即显示顺序）
NAV = (
    ("home", "首页 / 启动"),
    ("versions", "游戏版本下载"),
    ("personalize", "外观"),
    ("settings", "设置"),
)

# 左侧账户卡
HERO_SUB = "实例 默认实例（default）"
#: 账户卡第三行 = **角色名称**（不是品牌名）。没创建角色时显示下面这句。
ROLE_NONE = "未创建角色"
ROLE_FMT = "角色：{name}"
CN_SIGN = branding.APP_NAME_CN  # 青瑶
MODE_OFFLINE = "离线登录"
MODE_MICROSOFT = "正版登录"
MODE_EXTERNAL = "外置登录"
LABEL_USERNAME = "用户名"
PLACEHOLDER_USERNAME = "修竹泽"
#: 角色名规则（英文 / 拼音 / 数字，可用下划线、连字符；3–16 位）
ROLE_NAME_RULE = "角色名只能用英文、拼音或数字（可加下划线、连字符），3–16 位"
ROLE_NAME_HINT = "英文 / 拼音 / 数字，3–16 位"
#: 角色名的唯一校验口径（界面、Tk 兜底、启动前检查都必须用这一个，别各写一套）。
#: 首字符必须是字母或数字，长度 3–16；ASCII only —— ``str.isalnum()`` 放中文过，不能用。
ROLE_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{2,15}"
ROLE_NAME_RE = re.compile(ROLE_NAME_PATTERN)

#: 账户种类（账户卡副行用：离线 / 正版 / 外置）
ACCT_KIND = {"offline": "离线账户", "microsoft": "正版账户", "external": "外置账户"}
ACCT_NONE = "未登录"
#: 账户卡副行（没有账户时）：给一句指引，避免大字和副行都是「未登录」
HERO_NO_ACCOUNT = "先在下面选一种登录方式"
ACCT_ON_SUFFIX = "已登录"
BTN_LOGOUT = "退出登录"
LOGOUT_TITLE = "退出登录"
LOGOUT_OFFLINE_FMT = "离线账户「{name}」退出后会从本机删除，需要重新创建才能再用。\n\n确定退出吗？"
LOGOUT_ONLINE_FMT = "退出「{name}」后需要重新登录才能启动游戏。\n\n确定退出吗？"
UUID_EMPTY = "UUID：未生成"
BTN_SAVE_OFFLINE = "保存离线账户"

# 右上「当前启动状态」
CARD_STATUS = "当前启动状态"
STATUS_ROWS = (
    ("instance", "当前实例"),
    ("version", "游戏版本"),
    ("java", "Java"),
    ("memory", "内存"),
    ("state", "启动状态"),
)
STATUS_INSTANCE = "默认实例（default）"
STATUS_VERSION_EMPTY = "—"
STATUS_JAVA_EMPTY = "未检测到（可在设置中指定）"
STATUS_MEMORY_FMT = "内存：{mb} MB"
STATUS_MEMORY_VALUE_FMT = "{mb} MB"
STATUS_STATE_IDLE = "未启动"
STATUS_STATE_RUNNING = "运行中"

# 右中「最近日志」
CARD_LOG = "最近日志"

# 左下「启动」卡
CARD_LAUNCH = "启动"
BTN_LAUNCH = "启动游戏"
BTN_STOP = "停止"
FOOT_VERSION_FMT = "版本：{value}"
FOOT_VERSION_EMPTY = "版本：未选择"
FOOT_LOADER_FMT = "加载器：{value}"
FOOT_LOADER_EMPTY = "加载器：未选择"
FOOT_MEMORY_FMT = "内存：{mb} MB"
LOADER_VANILLA = "原版（Vanilla）"

# 账户卡头部（r5）：主标题为角色名；无账户时用模式感知占位，不再回退品牌名 Qingyao。
ACCT_EMPTY_OFFLINE = "未创建角色"
ACCT_EMPTY_EXTERNAL = "未登录外置账户"
ACCT_EMPTY_MICROSOFT = "未登录微软账户"
# 角色名下方第一行：账户类型 + UUID（账户卡不再展示实例名/default）。
ACCT_INFO_OFFLINE = "离线账户"
ACCT_INFO_EXTERNAL = "外置登录 · LittleSkin"
ACCT_INFO_MICROSOFT = "微软正版账户"
ACCT_UUID_SHORT_FMT = "UUID {short}"
ACCT_UUID_NONE = "UUID：未生成"
# 无账户时第二行的低调引导；已登录时第二行用于皮肤状态。
ACCT_HINT_OFFLINE_EMPTY = "创建离线账户后可启动游戏"
ACCT_HINT_EXTERNAL_EMPTY = "登录外置账户后显示角色与皮肤"
ACCT_HINT_MICROSOFT_EMPTY = "登录微软账户后显示角色与皮肤"
SKIN_LOADED = "皮肤已加载"
SKIN_DEFAULT = "默认皮肤（Steve/Alex）"
SKIN_DEFAULT_KIND = "默认皮肤（{kind}）"

# 列表选择计数统一文案（版本/资源/地图等列表共用同一口径，避免只修一处）。
SELECTION_COUNT_FMT = "已选 {n} 项"

# 底部状态条
DOCK_BUTTON = "下载中心"
MANIFEST_EMPTY = "版本清单：未加载"
FOOTER_NOTE = "仅使用 Python 标准库 / PySide6 · 不含官方游戏文件"

# 外观页（Tk 回退版四套方案；截图原文逐字锁定）
APPEARANCE_TITLE = "外观"
APPEARANCE_INTRO = "配色只有两色：一个底色 + 一个强调色。下面几套都遵守这条，点一下立刻切换。"
THEME_CARD_TITLE = "配色方案"
THEME_STATUS_FMT = "当前：{name}。切换会立刻重绘，并写进 config.json 的 appearance.theme。"
APPEARANCE_BG_MUSIC_TITLE = "背景图与背景音乐"
APPEARANCE_BG_MUSIC_NOTE = "背景图、背景遮罩浓度、本地背景音乐还在旧界面（python main.py --ui tk）；下一批迁移到 Qt，并且会按“预混合到不透明底图”的方式实现，不做逐帧透明叠加。"

# 外观页/设置页标题（这两页不在锁定清单里，但保持一致口径）
APPEARANCE_TITLE = "外观"
SETTINGS_TITLE = "设置"


def hero_sub(instance_name: str = "默认实例", instance_id: str = "default") -> str:
    """旧版副行（实例名）。r8.4 起账户卡副行改成账户状态，留给旧断言/兼容调用。"""
    return f"实例 {instance_name}（{instance_id}）"


def acct_sub(kind: str = "", name: str = "") -> str:
    """账户卡副行：登录态一句话（离线账户 · 已登录 / 未登录）。实例名移到右侧状态卡。"""
    kind_text = ACCT_KIND.get(str(kind or ""), "")
    if not kind_text or not str(name or "").strip():
        return ACCT_NONE
    return f"{kind_text} · {ACCT_ON_SUFFIX}"


def status_instance(instance_name: str = "默认实例", instance_id: str = "default") -> str:
    return f"{instance_name}（{instance_id}）"


def foot_version(value: str = "") -> str:
    return FOOT_VERSION_FMT.format(value=value) if value else FOOT_VERSION_EMPTY


def foot_loader(value: str = "") -> str:
    return FOOT_LOADER_FMT.format(value=value or LOADER_VANILLA)


def selection_count_text(n: int) -> str:
    """列表选择计数统一文案：``已选 N 项``（空间不足时可由调用方省略号 + tooltip）。"""
    try:
        count = max(0, int(n or 0))
    except (TypeError, ValueError):
        count = 0
    return SELECTION_COUNT_FMT.format(n=count)


def short_uuid(uuid: str) -> str:
    """UUID 短码：去掉连字符后取前 8 位；空值返回空串。"""
    raw = str(uuid or "").replace("-", "").strip()
    return raw[:8] if raw else ""
