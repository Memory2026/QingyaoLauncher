"""r7.9「点模组 → 选版本 → 下载」的纯逻辑层（不依赖 tkinter，可被测试直接驱动）。

为什么要单独一层
----------------
r7.8 的安装向导把「选目标」做成一个 Combobox + 四段说明，还把整条安装根路径横铺在
资源页顶部。用户实机截图反馈两件事：① 按钮压在文字上、提示被裁切；② 路径说明抢走
了本该给版本列表的空间。r7.9 把交互改成 PCL 式「版本列表 + 选中行 + 下载按钮」，
并且把「列表能看见几行」「按钮会不会压住列表」「文字会不会被裁」这些判据写成
**可断言的数字**，而不是靠肉眼看截图。

本模块只做计算：
- 行模型与候选生成（``pick_rows``）
- 单选状态机（``Selection``，含键盘上下移动）
- 布局度量（``visible_rows`` / ``min_window_height`` / ``row_height``）
- 几何校验（``rects_overlap`` / ``fits_inside`` / ``layout_problems``）
- 文本省略（``elide``，保证「要么完整显示，要么有省略号」，绝不硬裁）
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ---------------------------------------------------------------- 布局常量
#: 一行版本在「未选中」时的高度（图标 36 + 上下留白 + 第二行状态）
ROW_H = 62
#: 选中后多出一行「安装到：…」，行会变高；布局按最坏情况（选中行）算可见行数。
ROW_H_SELECTED = 78
#: 弹窗头部（标题 + 一句说明）与底部（下载按钮条）的固定高度
HEADER_H = 92
FOOTER_H = 88
#: 主体四周内边距
PAD = 26
#: 验收要求：一屏至少完整看到 5 行版本
MIN_VISIBLE_ROWS = 5
#: 目标舒适值：一屏能看到 5~8 行
COMFORT_VISIBLE_ROWS = 8
#: 滚动条独占的宽度（含与列表之间的留白），保证滚动条不压列表/按钮
SCROLLBAR_W = 18
LIST_RIGHT_GUTTER = 10
#: 滚动条那一列的总占用 = 留白 + 滚动条 + 右边距（布局与几何测试共用同一个数）
SCROLLBAR_COL_W = SCROLLBAR_W + LIST_RIGHT_GUTTER + 4
#: 默认与最小窗口尺寸
DEFAULT_WIN_W = 1020
DEFAULT_WIN_H = 840   # (840-206)//78 = 8 行，正好覆盖「5~8 行」的舒适区
MIN_WIN_W = 860
#: 行内路径文本的最大字符数（超出用省略号，避免把行撑宽 / 被父容器裁掉）
PATH_MAX_CHARS = 76


@dataclass
class PickRow:
    """版本列表里的一行。"""

    version_id: str = ""
    title: str = ""
    loader: str = ""
    installed: bool = False
    game_dir: str = ""
    install_root: str = ""
    entry: dict = field(default_factory=dict)
    kind: str = "version"          # version / instance
    instance_name: str = ""

    @property
    def label(self) -> str:
        return self.title or self.version_id or "未命名版本"

    @property
    def status_text(self) -> str:
        return "已安装" if self.installed else "未安装"

    @property
    def subtitle(self) -> str:
        loader = self.loader or "原版"
        return f"{loader} · {self.status_text}"


# ---------------------------------------------------------------- 布局度量
def row_height(selected: bool = False) -> int:
    return ROW_H_SELECTED if selected else ROW_H


def chrome_height() -> int:
    """头部 + 底部 + 内边距的固定占用（不含列表）。"""
    return HEADER_H + FOOTER_H + PAD


def list_viewport_height(win_h: int) -> int:
    """窗口总高 → 列表可视区高度（扣掉头部、底部按钮条与内边距）。"""
    return max(0, int(win_h) - chrome_height())


def visible_rows(win_h: int, selected: bool = True) -> int:
    """给定窗口高度能**完整**显示几行。默认按「有一行被选中」的最坏情况算。"""
    h = row_height(selected)
    return list_viewport_height(win_h) // max(1, h)


def min_window_height(rows: int = MIN_VISIBLE_ROWS) -> int:
    """保证 ``rows`` 行完整可见所需的最小窗口高度（按选中行高计算）。"""
    return chrome_height() + max(0, int(rows)) * ROW_H_SELECTED


def max_visible_rows_cap(win_h: int) -> int:
    """窗口再高也不把列表撑成「超长条」，用于稳定观感的封顶值。"""
    return max(MIN_VISIBLE_ROWS, visible_rows(win_h, selected=True))


# ---------------------------------------------------------------- 文本省略
def elide(text: str, limit: int = PATH_MAX_CHARS, tail: str = "…") -> str:
    """超过 ``limit`` 个字符就截断并加省略号——绝不交给父容器硬裁。"""
    s = str(text or "")
    if limit <= 0:
        return ""
    if len(s) <= limit:
        return s
    keep = max(1, limit - len(tail))
    return s[:keep] + tail


def install_dir_text(row: PickRow, kind: str = "mods", save_name: str = "",
                     limit: int = PATH_MAX_CHARS) -> str:
    """选中行下方那行小字：只说人话「安装到：…」，不说「版本定义根」这种内部术语。"""
    base = str(row.game_dir or "").replace("/", "\\")
    if not base:
        return "安装到：（该版本还没有可用目录）"
    sub = {
        "mods": "mods",
        "resourcepacks": "resourcepacks",
        "shaderpacks": "shaderpacks",
        "skins": "skins",
        "saves": "saves",
        "datapacks": f"saves\\{save_name or '<存档>'}\\datapacks",
        "modpacks": "",
    }.get(kind, "")
    path = base if not sub else base.rstrip("\\") + "\\" + sub
    return elide(f"安装到：{path}", limit)


def describe_target_text(row: PickRow | None, kind: str = "mods") -> str:
    """底部状态条文案：未选/已选两态，都不带内部术语。"""
    if row is None:
        return "先选择一个目标版本，再点「下载」。"
    return f"已选 {row.label}（{row.loader or '原版'}）· {row.status_text}"


# ---------------------------------------------------------------- 单选状态机
class Selection:
    """单选列表的状态：``-1`` 表示未选。支持键盘上下移动与越界收敛。"""

    __slots__ = ("count", "index")

    def __init__(self, count: int = 0, index: int = -1) -> None:
        self.count = max(0, int(count))
        self.index = -1 if self.count == 0 else min(max(-1, int(index)), self.count - 1)

    # -- 查询 --
    @property
    def has_selection(self) -> bool:
        return 0 <= self.index < self.count

    def is_selected(self, i: int) -> bool:
        return self.has_selection and i == self.index

    # -- 变更 --
    def select(self, i: int) -> int:
        if self.count == 0:
            self.index = -1
            return self.index
        if 0 <= int(i) < self.count:
            self.index = int(i)
        return self.index

    def clear(self) -> int:
        self.index = -1
        return self.index

    def move(self, delta: int) -> int:
        """键盘上下：未选时按下选中第一行、按上选中最后一行；到头不循环。"""
        if self.count == 0:
            self.index = -1
            return self.index
        if not self.has_selection:
            self.index = 0 if int(delta) >= 0 else self.count - 1
            return self.index
        self.index = min(max(0, self.index + int(delta)), self.count - 1)
        return self.index


# ---------------------------------------------------------------- 下载按钮状态
def can_download(selection: "Selection", *, busy: bool = False, done: bool = False,
                 blocked_reason: str = "") -> bool:
    """【下载】是否可点：必须已选中、不在下载中、未完成、且没有被外部原因挡住。"""
    if busy or done:
        return False
    if blocked_reason:
        return False
    return bool(selection.has_selection)


def button_text(selection: "Selection", *, busy: bool = False, done: bool = False,
                failed: bool = False, blocked_reason: str = "") -> str:
    """按钮文案（状态机唯一出口，界面与测试共用，避免两处口径漂移）。"""
    if done:
        return "已安装"
    if busy:
        return "下载中…"
    if failed:
        return "重试下载"
    if blocked_reason:
        return f"下载（{blocked_reason}）"
    if selection.has_selection:
        return "下载"
    return "下载（先选版本）"


# ---------------------------------------------------------------- 候选生成
def pick_rows(cfg: dict, entries: list[dict] | None = None, *,
              install_targets=None, config_mod=None,
              only_installed: bool = False) -> list[PickRow]:
    """版本条目 → 列表行。

    ``entries`` 为版本扫描结果（``local_versions.scan_folder`` 的条目）；缺省时用
    ``config_mod`` 里已记录的实例补齐。依赖以参数注入，方便测试用假对象驱动。
    """
    rows: list[PickRow] = []
    seen: set[str] = set()
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        if item.get("kind") not in (None, "version"):
            continue
        vid = str(item.get("name") or item.get("id") or "").strip()
        if not vid or vid in seen:
            continue
        seen.add(vid)
        preview = {}
        if install_targets is not None and config_mod is not None:
            try:
                preview = install_targets.target_for_version(cfg, item, create=False) or {}
            except Exception:  # noqa: BLE001 - 解析失败不影响列表展示
                preview = {}
        installed = bool(preview.get("installed"))
        if "installed" not in preview:
            root = str(preview.get("install_root") or "")
            installed = bool(root and vid and _has_version_json(root, vid))
        row = PickRow(
            version_id=vid,
            title=str(item.get("title") or vid),
            loader=str(item.get("loader") or ""),
            installed=installed,
            game_dir=str(preview.get("game_dir") or ""),
            install_root=str(preview.get("install_root") or ""),
            entry=item,
            kind="version",
        )
        if only_installed and not row.installed:
            continue
        rows.append(row)
    return rows


def _has_version_json(root: str, vid: str) -> bool:
    import os

    return os.path.isfile(os.path.join(root, "versions", vid, f"{vid}.json"))


# ---------------------------------------------------------------- 几何校验
def rects_overlap(a, b, *, touch_ok: bool = True) -> bool:
    """两个矩形是否真实交叠（``touch_ok=True`` 时仅贴边不算交叠）。"""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if touch_ok:
        return (ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah)
    return (ax <= bx + bw and bx <= ax + aw and ay <= by + bh and by <= ay + ah)


def fits_inside(child, parent) -> bool:
    """子控件矩形是否完整落在父矩形内（用于断言「没有控件被裁」）。"""
    cx, cy, cw, ch = child
    px, py, pw, ph = parent
    return cx >= px and cy >= py and cx + cw <= px + pw and cy + ch <= py + ph


def layout_problems(rects: dict[str, tuple[int, int, int, int]], *,
                    must_not_overlap: list[tuple[str, str]] | None = None,
                    must_inside: list[tuple[str, str]] | None = None) -> list[str]:
    """返回问题清单；空列表 = 布局通过。消息直接可用于测试失败提示。"""
    problems: list[str] = []
    for a, b in must_not_overlap or []:
        if a in rects and b in rects and rects_overlap(rects[a], rects[b]):
            problems.append(f"{a} 与 {b} 重叠：{rects[a]} / {rects[b]}")
    for child, parent in must_inside or []:
        if child in rects and parent in rects and not fits_inside(rects[child], rects[parent]):
            problems.append(f"{child} 超出 {parent}：{rects[child]} / {rects[parent]}")
    return problems


# ---------------------------------------------------------------- 流程说明
def describe_flow() -> list[str]:
    """「点模组 → 选版本 → 下载」的可见流程（界面提示与交付说明共用同一份文字）。"""
    return [
        "① 在模组列表点任意条目 → 打开「选择目标版本」列表",
        "② 列表里每行是一个游戏版本（图标 + 版本号 + 加载器 + 已安装/未安装）",
        "③ 点某一行（或用 ↑/↓ 键）= 选中该版本，该行高亮并显示「安装到：…」",
        "④ 选中后底部【下载】才可点；未选时按钮灰、提示「先选择一个目标版本」",
        "⑤ 点【下载】→ 按钮变「下载中…」并禁用 → 完成变「已安装」，日志打印真实落盘路径",
        "⑥ 若该版本还没装游戏本体，行内直接给【安装该版本】",
    ]
