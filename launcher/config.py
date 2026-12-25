"""配置读写、账户数据结构、实例目录与离线 UUID。

安全说明（重要）：
- 离线账户可完整使用，不产生令牌；离线用户名与 UUID 可普通保存在 config.json。
- external 已接入真实 Yggdrasil 登录/刷新请求；密码只在登录请求内存中使用，不写入配置。
- microsoft 已接入微软官方设备授权流（common 租户），并保留 mclib 8.0 授权码 + PKCE
  登录/刷新模块；需用户自行填写 Azure 应用 client_id，不内置他人凭据。
- external/microsoft 的 access_token / refresh_token 目前按本地配置能力保存在 config.json，
  存在明文泄露风险；日志不得打印令牌。Windows 后续推荐 keyring（系统凭据管理器/DPAPI）
  或 pywin32 的 win32crypt 加密存储。
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import uuid

#: 品牌名集中在 ``launcher/branding.py``：对外只有 ``Qingyao``，中文「青瑶」只作小字点缀。
from .branding import APP_NAME, APP_NAME_CN, DATA_DIR_NAME, LEGACY_DATA_DIR_NAMES  # noqa: E402

APP_VERSION = "1.0.0"
CONFIG_FILENAME = "config.json"
AUTH_MODES = ("offline", "external", "microsoft")

#: UI19.5：微软登录预置位。
#: 微软 device code 流程必须带真实 client_id（协议要求，不能伪造/省略）。
#: 目前工程里没有可以合法使用的应用 ID（不能挪用 PCL/HMCL/其它启动器的 id），
#: 所以这里先留空：留空时界面会走“首次填一次，之后隐藏”的引导；
#: 维护者在 Azure 门户注册自己的应用后，把 ID 填进这个常量重新打包，
#: 用户侧就变成“点一下按钮 → 自动开浏览器 → 回来已登录”，看不到任何技术名词。
DEFAULT_MICROSOFT_CLIENT_ID = ""

DEFAULT_CONFIG = {
    # 当前激活实例 id；每个实例对应一个独立游戏目录（版本隔离）
    "active_instance_id": "default",
    "instances": [
        {"id": "default", "name": "默认实例", "game_directory": ""}
    ],
    "auth": {
        # offline = 离线账户；external = Yggdrasil/皮肤站外置登录；
        # microsoft = 微软正版设备授权流；旧授权码 + PKCE 模块保留
        "mode": "offline",
        "active_account_id": "offline-default",
        "offline_username": "",
        "offline_uuid": "",
        # 账户列表：offline 可完整使用；external/microsoft 登录成功后也会写入账户快照
        "accounts": [
            {
                "id": "offline-default",
                "mode": "offline",
                "name": "",
                "uuid": "",
                "skin_url": "",
                "model": "classic",  # classic=Steve 模型，slim=Alex 纤细模型
                "cape_url": "",
            }
        ],
        "external": {
            # 示例地址来自 LittleSkin 用户手册（2026-12 核实可访问）；
            # 实际使用时必须以你选择的皮肤站官方文档为准，不要照抄他人站点。
            "server_url": "https://littleskin.cn/api/yggdrasil",
            "username": "",
            "agent_jar": "authlib-injector.jar",
            "profile_uuid": "",
            "access_token": "",
            "client_token": "",
            "expires_at": "",
            "user_properties": "{}",
            # 密码只在登录请求内存中使用，不写入配置；access_token/refresh_token
            # 目前在未接入系统密钥环时会保存在 config.json，日志不得打印令牌。
            "note": "外置 Yggdrasil 登录：密码不落盘；令牌建议后续改用 keyring/DPAPI 加密存储",
        },
        "microsoft": {
            "client_id": "",
            "redirect_uri": "http://localhost",
            "access_token": "",
            "refresh_token": "",
            "profile_uuid": "",
            "username": "",
            "expires_at": "",
            "note": "微软设备授权流：需用户自行填写 Azure 应用 client_id；授权码+PKCE 模块保留；令牌建议后续改用 keyring/DPAPI 加密存储",
        },
    },
    "java": {"executable_path": ""},
    "version": {"selected": "", "source": "official", "type_filter": "release"},
    "launch": {
        "memory_mb": 2048,
        "jvm_arguments": [],
        "auto_close_after_launch": False,
        "kill_on_close": False,
        # 启动前静态修改实例游戏目录 options.txt 的 lang=zh_cn；不是启动器界面语言。
        "auto_chinese_language": True,
    },
    "download": {
        "modrinth_base": "https://api.modrinth.com",
        "request_timeout": 25,
        # 并发下载/请求线程数（Qt 侧 TaskRunner 读取；设置页可改）
        "concurrency": 4,
        # 可选 HTTP 代理，例如 http://127.0.0.1:7890；留空＝直连（只影响启动器自己的请求）
        "proxy": "",
        # 版本安装专用游戏根目录；为空时使用当前激活实例目录。
        "install_game_dir": "",
    },
    "mod_updates": {
        # 默认只检查、不自动替换；自动下载替换需用户显式开启。
        "auto_mod_update": False,
        "auto_mod_update_mode": "check_only",  # check_only / auto_download
        "check_on_page_open": True,
        "check_before_launch": False,
        "backup_before_update": True,
        "backup_dirname": "backup",
    },
    # theme 取值："墨蓝草绿（默认）" 为中性现代桌面主题；
    # 也可填 clam / vista / default 作为 ttk 基础底主题（墨蓝/草绿配色仍会叠加）。
    # background_image：自定义背景图绝对路径（不复制进包，丢失时优雅回退）；
    # background_mode：cover=填充覆盖居中裁剪 / contain=适应窗口留边 / stretch=拉伸；
    # background_overlay：背景黑色遮罩浓度 0-80（%），用于压暗背景保证文字清晰。
    "ui": {
        # r9.3：界面语言 zh（默认中文）/ en / auto（跟系统）；默认中文，
        # 免得英文系统的机器一打开就自动变英文，让人以为界面坏了
        "language": "zh",
        "theme": "墨蓝草绿（默认）",
        "window_width": 1180,
        "window_height": 720,
        "background_image": "",
        # none=基础纯色；bamboo_mist=UI18 默认竹雾中性渐变；system_default/ink_blue/charcoal/warm_white/bamboo_geometric=运行时生成的内置预设；
        # custom=用户选择的本地图片。
        "background_preset": "bamboo_mist",
        "background_mode": "cover",
        "background_overlay": 0,
        "background_scale": 100,
        "background_offset_x": 0,
        "background_offset_y": 0,
        "background_blur": 0,
        "background_saturation": 100,
        # 渲染策略：standard=标准；performance=性能/低配；compatibility=兼容/强制刷新；light_list=轻量列表。
        # performance_mode 为旧版布尔字段，保留用于兼容旧配置和已有分支。
        "render_mode": "standard",
        "performance_mode": False,
    },
    # 外观（原「个性化」）：新写入统一放这里；旧键由 load_config 自动迁移
    "appearance": {
        # bright=白底淡灰（默认）；mist=淡灰；dark=深色；blue=灰蓝强调
        "theme": "bright",
    },
    "music": {
        # 默认关闭；只记住用户选择，不自动出声。
        "enabled": False,
        "files": [],
        "volume": 40,
        "mode": "list_loop",
    },
}


def project_root() -> str:
    """工程根目录（main.py 所在目录）。

    源码运行时返回本文件上两级（工程根）；PyInstaller 冻结后（sys.frozen=True）
    返回可执行文件所在目录，使 config.json / instances 与 exe 同级，
    升级覆盖程序文件时用户数据不会被放进临时解包目录或 Program Files 只读区。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def user_data_root() -> str:
    """用户级数据根：Windows 用 %APPDATA%，macOS 用 ~/Library/Application Support，其它用 ~/.config。"""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return base


def legacy_data_roots() -> list[str]:
    """旧配置可能所在的数据根：macOS 上还要兜住早期版本写过的 ``~/.config``。"""
    roots = [user_data_root()]
    if sys.platform == "darwin":
        roots.append(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"))
    return roots


def data_dir(create: bool = False) -> str:
    """配置目录：``qingyao``（不再把配置丢在工程根/exe 旁边）。"""
    path = os.path.join(user_data_root(), DATA_DIR_NAME)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def legacy_config_paths() -> list[str]:
    """旧配置可能出现的位置：旧数据目录 + 旧版放在 exe/工程根的 config.json。"""
    paths = [os.path.join(project_root(), CONFIG_FILENAME)]
    for root in legacy_data_roots():
        for name in LEGACY_DATA_DIR_NAMES + (DATA_DIR_NAME,):
            paths.append(os.path.join(root, name, CONFIG_FILENAME))
    return paths


def migrate_data_dir() -> str | None:
    """把旧配置搬到 ``qingyao``，返回迁移来源；没有旧配置则返回 None。

    只复制不删除：旧包还能继续用，用户设置也不会丢。
    """
    target = os.path.join(data_dir(create=True), CONFIG_FILENAME)
    if os.path.isfile(target):
        return None
    for legacy in legacy_config_paths():
        if os.path.isfile(legacy) and os.path.abspath(legacy) != os.path.abspath(target):
            try:
                with open(legacy, "rb") as src, open(target, "wb") as dst:
                    dst.write(src.read())
            except OSError:
                continue
            return legacy
    return None


def config_path() -> str:
    return os.path.join(data_dir(), CONFIG_FILENAME)


def deep_merge(base: dict, override: dict) -> dict:
    """递归合并：override 覆盖 base；缺失键用默认值补齐。"""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_config(path: str | None = None) -> dict:
    if path is None:
        migrate_data_dir()
        path = config_path()
        if not os.path.isfile(path):
            # 迁移失败也要能读到旧配置，不让用户“突然变成全新安装”
            for legacy in legacy_config_paths():
                if os.path.isfile(legacy):
                    path = legacy
                    break
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            if isinstance(user_cfg, dict):
                cfg = deep_merge(cfg, user_cfg)
                before = copy.deepcopy(cfg.get("appearance"))
                migrate_appearance(cfg, user_cfg)
                if cfg.get("appearance") != before:
                    try:  # 迁移结果写回磁盘：下次启动不再走迁移分支
                        save_config(cfg, path)
                    except OSError:
                        pass
        except (json.JSONDecodeError, OSError):
            # 配置损坏时回退默认值，不覆盖原文件，避免丢用户数据
            pass
    return cfg


#: 旧“个性化”键 → 新“外观”键（只加不改名，保证旧配置还能读）
LEGACY_THEME_NAMES = {
    # UI19.11：旧配置里所有历史值一律归位到「明亮」，不沿用深色/绿色，也不提示。
    "bright": "bright",
    "mist": "bright",
    "dark": "bright",
    "blue": "bright",
    "淡灰": "bright",
    "灰蓝": "bright",
    "深色（默认）": "bright",
    "浅色": "bright",
    "墨蓝草绿（默认）": "bright",
    "竹绿（默认）": "bright",
    "竹青": "bright",
    "中性灰": "bright",
    "青蓝": "bright",
    "bamboo": "bright",
    "green": "bright",
    "light": "bright",
    "neutral": "bright",
    "azure": "bright",
}

#: 外观配置的版本标记。没有这个键 = 旧配置（主题来源不明），一律强制「明亮」。
APPEARANCE_SCHEMA_KEY = "schema"
APPEARANCE_SCHEMA = 2
#: 本进程内发生过的迁移记录（给「运行环境定位」用）
MIGRATION_NOTES: list[str] = []


def note_migration(text: str) -> None:
    if text and text not in MIGRATION_NOTES:
        MIGRATION_NOTES.append(text)


def migrate_appearance(cfg: dict, user_cfg: dict | None = None) -> dict:
    """把旧的个性化配置迁移到 ``appearance``，并强制把主题归位到「明亮」。

    规则（UI19.11，用户口径：「默认必须是白底，旧配置不许把深色/绿色带回来」）：

    * 旧配置（``appearance.schema`` 缺失或 < 2）——主题来源不可信，**一律**设为 ``bright``，
      写回 ``schema=2``；不沿用 ``dark``/``green``/``bamboo``/``mist`` 等历史值，也不弹提示。
    * 新配置（``schema >= 2``）——尊重用户在外观页自己点选的方案（可能是 dark/mist/blue）。
    * 任何无法识别的主题值仍然回退 ``bright``。
    """
    appearance = cfg.setdefault("appearance", {})
    raw = user_cfg or {}
    try:
        schema = int(appearance.get(APPEARANCE_SCHEMA_KEY) or 0)
    except (TypeError, ValueError):
        schema = 0

    legacy_theme = str(appearance.get("theme") or "").strip()
    legacy_sources = []
    legacy = raw.get("personalization")
    if isinstance(legacy, dict):
        legacy_sources.append(legacy.get("theme"))
        for key, value in legacy.items():
            if key != "theme":
                cfg.setdefault("appearance", {}).setdefault(key, copy.deepcopy(value))
    ui = raw.get("ui")
    if isinstance(ui, dict):
        legacy_sources.append(ui.get("qt_theme"))
        legacy_sources.append(ui.get("theme"))
    for candidate in legacy_sources:
        if str(candidate or "").strip():
            legacy_sources_found = True
            break

    if schema < APPEARANCE_SCHEMA:
        # 旧配置：不管里面写的是什么，主题就是明亮
        previous = legacy_theme or next(
            (str(c) for c in legacy_sources if str(c or "").strip()), ""
        )
        appearance["theme"] = "bright"
        appearance[APPEARANCE_SCHEMA_KEY] = APPEARANCE_SCHEMA
        if previous and previous != "bright":
            note_migration(f"appearance.theme: {previous} → bright（旧配置强制归位）")
        else:
            note_migration("appearance.schema: 旧配置补写 schema=2（主题固定 bright）")
    elif appearance.get("theme") not in ("bright", "mist", "dark", "blue", "green", "violet"):
        # 新 Tk 四方案：bright（黑白）/ blue（晴空蓝）/ green（青草绿）/ violet（薰衣紫）；
        # 旧 mist/dark/blue 仍允许留在配置里，由 tk_theme.normalize 在读取时映射，不在这里强改。
        note_migration(f"appearance.theme: {appearance.get('theme')!r} → bright（无法识别）")
        appearance["theme"] = "bright"

    for candidate in legacy_sources:
        mapped = LEGACY_THEME_NAMES.get(str(candidate or "").strip())
        if mapped == "bright" and str(candidate or "").strip() not in ("", "bright"):
            note_migration(f"旧主题键 {candidate!r} 已归位到 bright")
        break
    return cfg


def save_config(cfg: dict, path: str | None = None) -> str:
    path = path or config_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return path


def offline_uuid(username: str) -> str:
    """生成 Minecraft 离线模式 UUID（与 Java UUID.nameUUIDFromBytes 算法一致）。

    算法：MD5("OfflinePlayer:" + 用户名)，然后把第 7 字节版本位设为 3、
    第 9 字节变体位设为 RFC4122 variant。注意不能直接用 Python uuid.uuid3，
    因为 uuid3 会在摘要前拼接命名空间 UUID，与 Minecraft 算法不同。
    """
    username = (username or "").strip()
    if not username:
        return ""
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + username).encode("utf-8")).digest())
    digest[6] &= 0x0F
    digest[6] |= 0x30  # version 3
    digest[8] &= 0x3F
    digest[8] |= 0x80  # RFC 4122 variant
    return str(uuid.UUID(bytes=bytes(digest)))


def get_active_instance(cfg: dict) -> dict:
    instances = cfg.get("instances") or []
    active_id = cfg.get("active_instance_id")
    for inst in instances:
        if inst.get("id") == active_id:
            return inst
    if instances:
        cfg["active_instance_id"] = instances[0].get("id")
        return instances[0]
    inst = {"id": "default", "name": "默认实例", "game_directory": ""}
    cfg.setdefault("instances", []).append(inst)
    cfg["active_instance_id"] = "default"
    return inst


#: r7.8 版本隔离：游戏安装根（版本定义层）与实例运行目录（隔离层）彻底分开。
#: - install_root  ：versions/<版本>/<版本>.json、libraries、assets、runtime 所在目录；
#: - instance_game_dir：实例自己的运行目录，mods/resourcepacks/shaderpacks/saves/config 都在这里。
#: 启动时 mclib 的 minecraft_directory 传 install_root，命令里的 --gameDir 传实例目录，
#: 这样多个实例可以共享同一份游戏本体，但模组/存档/配置互不可见。
INSTANCE_TEMPLATE_SUBDIRS = (
    "mods",
    "resourcepacks",
    "shaderpacks",
    "datapacks",
    "config",
    "saves",
    "skins",
    "logs",
    "crash-reports",
)

#: 实例标记文件：记录实例 id/名称/绑定版本/加载器，便于删除实例后核对目录归属。
INSTANCE_MARKER = ".qingyao_instance.json"

#: 老数据兼容：这些子目录在旧版是「所有实例共用」的，r7.8 首次进入时按实例复制（不移动、不删除）。
LEGACY_RESOURCE_SUBDIRS = (
    "mods",
    "resourcepacks",
    "shaderpacks",
    "datapacks",
    "config",
    "saves",
    "skins",
)


def install_root(cfg: dict) -> str:
    """游戏安装根目录（版本定义层）：versions/ libraries/ assets/ runtime 所在目录。

    r7.8 之前该目录同时被当成「实例运行目录」，导致所有未显式设置目录的实例共用同一个
    mods/saves（版本隔离只有文案）。现在它只负责游戏本体与版本定义。
    """
    try:
        from . import disk_utils

        return disk_utils.default_install_dir(cfg)
    except Exception:  # noqa: BLE001 - GUI 外的纯逻辑调用不依赖 disk_utils
        saved = str((cfg.get("download") or {}).get("install_game_dir") or "").strip()
        if saved:
            return os.path.abspath(saved)
        return os.path.join(project_root(), "游戏版本")


def instance_base(cfg: dict) -> str:
    """实例运行目录根：每个实例在它下面拥有唯一子目录（版本隔离的落点）。"""
    saved = str((cfg.get("download") or {}).get("instance_base") or "").strip()
    if saved:
        return os.path.abspath(saved)
    return os.path.join(install_root(cfg), "instances")


def instance_game_dir(cfg: dict, inst: dict | None = None) -> str:
    """返回实例自己的运行目录（≠ minecraft_directory）。

    规则（r7.8）：
    1. 实例显式配置了 game_directory 就用它（例如用户选择了已有 .minecraft，或老数据迁移时
       显式指向旧共享目录）——这是唯一会与其他实例共享目录的显式声明；
    2. 否则一律使用 instance_base(cfg)/<实例id>，保证「一个实例一个目录」，
       不再像 r7.6/r7.7 那样让当前激活实例回落到共享安装根。
    """
    inst = inst or get_active_instance(cfg)
    custom = (inst.get("game_directory") or "").strip()
    if custom:
        return os.path.abspath(custom)
    return os.path.join(instance_base(cfg), str(inst.get("id", "default")))


def instance_marker_path(game_dir: str) -> str:
    return os.path.join(game_dir, INSTANCE_MARKER)


def read_instance_meta(game_dir: str) -> dict:
    """读取实例标记文件；不存在或损坏时返回空 dict（不抛异常）。"""
    path = instance_marker_path(game_dir)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def ensure_instance_structure(cfg: dict, inst: dict | None = None, *,
                              version: str = "", loader: str = "",
                              create: bool = True) -> dict:
    """按模板初始化实例目录：运行目录 + 各资源子目录 + 实例标记文件。

    返回 {"game_dir", "created", "marker", "ok", "error"}；
    create=False 时只检查不创建（用于界面展示前预检）。
    """
    inst = inst or get_active_instance(cfg)
    run_dir = instance_game_dir(cfg, inst)
    created: list[str] = []
    ok = True
    error = ""
    if create:
        try:
            os.makedirs(run_dir, exist_ok=True)
            for sub in INSTANCE_TEMPLATE_SUBDIRS:
                path = os.path.join(run_dir, sub)
                if not os.path.isdir(path):
                    os.makedirs(path, exist_ok=True)
                    created.append(sub)
        except OSError as exc:
            ok = False
            error = f"{type(exc).__name__}: {exc}"
    marker = instance_marker_path(run_dir)
    if create and ok:
        meta = read_instance_meta(run_dir)
        desired = {
            "id": str(inst.get("id", "")),
            "name": str(inst.get("name", "")),
            "version": version or str(meta.get("version") or inst.get("version") or ""),
            "loader": loader or str(meta.get("loader") or inst.get("loader") or ""),
            "game_dir": run_dir,
            "install_root": install_root(cfg),
            "isolation": "per-instance",
        }
        if not meta or any(meta.get(k) != v for k, v in desired.items()):
            meta.update(desired)
            try:
                with open(marker, "w", encoding="utf-8") as handle:
                    json.dump(meta, handle, ensure_ascii=False, indent=2)
            except OSError as exc:
                ok = False
                error = f"写入实例标记失败：{exc}"
    return {"game_dir": run_dir, "created": created, "marker": marker,
            "ok": ok, "error": error}


def legacy_shared_resources(cfg: dict, inst: dict | None = None) -> dict:
    """检测「旧共享目录里已有资源、但该实例自己的目录还是空的」情况。

    只读检测，绝不移动/删除任何文件；返回 {子目录: {"from": 旧路径, "count": n}}。
    """
    inst = inst or get_active_instance(cfg)
    root = os.path.abspath(install_root(cfg))
    run_dir = os.path.abspath(instance_game_dir(cfg, inst))
    if root == run_dir:
        return {}
    found: dict[str, dict] = {}
    for sub in LEGACY_RESOURCE_SUBDIRS:
        src = os.path.join(root, sub)
        if not os.path.isdir(src):
            continue
        try:
            entries = [n for n in os.listdir(src) if not n.startswith(".")]
        except OSError:
            continue
        if not entries:
            continue
        dst = os.path.join(run_dir, sub)
        try:
            have = len(os.listdir(dst)) if os.path.isdir(dst) else 0
        except OSError:
            have = 0
        if have == 0:
            found[sub] = {"from": src, "count": len(entries)}
    return found


def copy_legacy_resources(cfg: dict, inst: dict | None = None,
                          subs: list[str] | None = None) -> dict:
    """把旧共享目录里的资源**复制**到实例目录（不移动、不删除、已存在同名文件跳过）。

    返回 {"copied": n, "skipped": n, "errors": [...]}，供界面如实汇报。
    """
    import shutil

    inst = inst or get_active_instance(cfg)
    root = os.path.abspath(install_root(cfg))
    run_dir = os.path.abspath(instance_game_dir(cfg, inst))
    if root == run_dir:
        return {"copied": 0, "skipped": 0, "errors": ["实例目录与旧共享目录相同，无需复制"]}
    targets = subs if subs is not None else list(LEGACY_RESOURCE_SUBDIRS)
    copied = 0
    skipped = 0
    errors: list[str] = []
    for sub in targets:
        src_root = os.path.join(root, sub)
        dst_root = os.path.join(run_dir, sub)
        if not os.path.isdir(src_root):
            continue
        for name in sorted(os.listdir(src_root)):
            src = os.path.join(src_root, name)
            dst = os.path.join(dst_root, name)
            if os.path.exists(dst):
                skipped += 1
                continue
            try:
                os.makedirs(dst_root, exist_ok=True)
                if os.path.isdir(src):
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                copied += 1
            except OSError as exc:
                errors.append(f"{sub}/{name}: {exc}")
    return {"copied": copied, "skipped": skipped, "errors": errors}


def ensure_instance_dir(cfg: dict, inst: dict | None = None) -> str:
    game_dir = instance_game_dir(cfg, inst)
    os.makedirs(game_dir, exist_ok=True)
    return game_dir


def get_active_account(cfg: dict) -> dict:
    auth = cfg.get("auth", {})
    accounts = auth.get("accounts") or []
    active_id = auth.get("active_account_id")
    for acc in accounts:
        if acc.get("id") == active_id:
            return acc
    return accounts[0] if accounts else {}


#: 账户类型（数据层显式区分，头像分支按类型走，不靠“有没有皮肤文件”隐式判断）。
AUTH_TYPE_OFFLINE = "offline"
AUTH_TYPE_YGGDRASIL = "yggdrasil"
AUTH_TYPE_MICROSOFT = "microsoft"
AUTH_TYPES = (AUTH_TYPE_OFFLINE, AUTH_TYPE_YGGDRASIL, AUTH_TYPE_MICROSOFT)


def account_auth_type(acc: dict | None, default_mode: str = "") -> str:
    """返回账户的显式类型：``offline`` / ``yggdrasil`` / ``microsoft``。

    兼容旧配置里的 ``mode`` 字段：``external``（外置 Yggdrasil）归一化为 ``yggdrasil``。
    离线账户一律返回 ``offline``——它**不联网取皮肤**，只用官方初始头像。
    """
    acc = acc or {}
    raw = str(acc.get("auth_type") or acc.get("mode") or default_mode or "").strip().lower()
    if raw in ("offline", "local", "离线"):
        return AUTH_TYPE_OFFLINE
    if raw in ("external", "yggdrasil", "littleskin", "authlib", "外置"):
        return AUTH_TYPE_YGGDRASIL
    if raw in ("microsoft", "msa", "正版", "mojang"):
        return AUTH_TYPE_MICROSOFT
    return AUTH_TYPE_YGGDRASIL if acc.get("skin_url") else AUTH_TYPE_OFFLINE
