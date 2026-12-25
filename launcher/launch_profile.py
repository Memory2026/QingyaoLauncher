"""r8.0 启动参数解析：版本/实例级 profile 覆盖全局设置，并修掉 ``KeyError: 'path'``。

背景（r7.9 Windows 实机复现）：
    首页「版本设置」把条目交给版本设置面板，面板第一行就写
    ``item["path"]``；但首页拿到的条目来自**实例列表**，字段是
    ``game_dir`` / ``id`` / ``name``，没有 ``path``，于是直接 KeyError。

本模块的定位：**纯逻辑**（不 import Qt、不 import Tk），只做三件事：
1. ``normalize_version_item()`` —— 任何入口传进来的条目先过这一层：缺字段补默认值、
   把 ``path`` / ``source_path`` / ``game_dir`` 三者对齐，返回 ``(item, warnings)``。
   只要过这一层，界面上就不可能再出现 ``KeyError: 'path'``。
2. ``resolve_launch_settings()`` —— 按「条目 profile → 全局 launch → 内置默认」三级取值，
   得到真正要用的 ``memory_mb`` / ``java_path`` / ``jvm_arguments``，
   启动器拼命令行时用它的结果，所以「版本设置里改内存 → ``-Xmx`` 生效」是可以被断言的事实。
3. ``apply_profile()`` / ``validate_fields()`` —— 保存前校验（内存范围、目录绝对路径、
   Java 是否指向可执行文件），不合法就**整体不写盘**，避免把配置写脏。
"""
from __future__ import annotations

import ntpath
import os
import posixpath

#: profile 里本模块关心的键与默认值（没写过的键按默认值读，不报错）
PROFILE_DEFAULTS = {
    "display_name": "",
    "description": "",
    "icon": "自动",
    "category": "自动",
    "favorite": False,
    "java_path": "",
    "memory_mb": 0,          # 0 = 没有单独设置，回落到全局
    "jvm_arguments": "",
    "auto_chinese_language": None,   # None = 继承全局
}

#: 内存合法区间（与设置页滑块/输入框保持一致）
MEMORY_MIN_MB = 512
MEMORY_MAX_MB = 65536
MEMORY_DEFAULT_MB = 2048


def is_abs_path(path: str) -> bool:
    r"""同时认 POSIX 与 Windows 绝对路径（``D:\...`` 在 Linux 上也算绝对，别误报）。"""
    text = str(path or "").strip()
    if not text:
        return False
    return posixpath.isabs(text) or ntpath.isabs(text)


def _as_int(value, fallback: int = 0) -> int:
    try:
        return int(value)
    except Exception:  # noqa: BLE001
        return fallback


def normalize_path_fields(item: dict) -> tuple[dict, list[str]]:
    """把条目里的路径字段对齐，缺什么补什么；返回 (新条目, 提示列表)。

    规则（顺序即优先级）：``source_path`` → ``path`` → ``game_dir``。
    三者都缺时给出空串并记一条提示，**不抛异常**。
    """
    warnings: list[str] = []
    data = dict(item or {})
    candidates = [
        ("source_path", data.get("source_path")),
        ("path", data.get("path")),
        ("game_dir", data.get("game_dir")),
    ]
    picked = ""
    for name, value in candidates:
        text = str(value or "").strip()
        if text:
            picked = text
            break
    if not picked:
        warnings.append("条目没有路径字段（source_path/path/game_dir 都为空），已按空路径处理。")
    for name, _value in candidates:
        if not str(data.get(name) or "").strip():
            data[name] = picked
    if picked and not is_abs_path(picked):
        warnings.append(f"路径不是绝对路径：{picked}（启动器只按原样显示，不做猜测性拼接）")
    return data, warnings


def normalize_version_item(item: dict | None) -> tuple[dict, list[str]]:
    """版本/实例条目的统一入口：补齐界面要用的所有字段。

    保证返回的字典一定有这些键：
    ``title`` / ``version_id`` / ``loader`` / ``path`` / ``source_path`` /
    ``game_dir`` / ``profile_key`` / ``kind``，界面直接下标取值也不会 KeyError。
    """
    data, warnings = normalize_path_fields(item or {})
    path = str(data.get("source_path") or "")

    title = str(data.get("title") or data.get("name") or data.get("label") or "").strip()
    if not title:
        title = os.path.basename(path.rstrip(os.sep)) if path else "未命名版本"
        warnings.append("条目没有标题，已用目录名/占位名兜底。")

    version_id = str(
        data.get("version_id")
        or data.get("internal_name")
        or data.get("game_version")
        or (data.get("primary") or {}).get("name")
        or ""
    ).strip()
    if not version_id:
        version_id = title
        warnings.append("条目没有版本号字段，已用标题兜底。")

    loader = str(data.get("loader") or data.get("icon") or "").strip()
    profile_key = str(data.get("profile_key") or "").strip() or path or f"instance:{version_id}"

    data.update({
        "title": title,
        "version_id": version_id,
        "loader": loader,
        "game_dir": str(data.get("game_dir") or path),
        "profile_key": profile_key,
        "kind": str(data.get("kind") or ("version" if data.get("internal_name") else "instance")),
    })
    return data, warnings


def version_dir(game_dir: str, version: str) -> str:
    """版本目录（``<game_dir>/versions/<version>``），用作 profile 的路径键。"""
    game_dir = str(game_dir or "").strip()
    version = str(version or "").strip()
    if not game_dir or not version:
        return ""
    return os.path.join(game_dir, "versions", version)


def profile_keys_for(cfg: dict, item: dict | None = None, *,
                     game_dir: str = "", version: str = "") -> list[str]:
    """该条目自己的 profile 键候选（顺序即优先级，与 Tk 版 ``_version_profile_keys`` 同序）。

    顺序：``instance:<活动实例>`` → 版本目录绝对路径 → ``version:<版本 id>`` → 游戏目录（旧版键）。
    """
    keys: list[str] = []
    inst: dict = {}
    try:
        from . import config as cfg_mod

        inst = cfg_mod.get_active_instance(cfg or {}) or {}
    except Exception:  # noqa: BLE001
        inst = {}
    inst_id = str((item or {}).get("instance_id") or inst.get("id") or "").strip()
    kind = str((item or {}).get("kind") or "")
    if inst_id:
        keys.append(f"instance:{inst_id}")
    path = str((item or {}).get("path") or "").strip()
    if path:
        keys.append(os.path.abspath(path))
    gdir = str(game_dir or (item or {}).get("game_dir") or inst.get("game_dir")
               or inst.get("game_directory") or "").strip()
    vid = str(version or (item or {}).get("version_id") or (item or {}).get("name") or "").strip()
    vdir = version_dir(gdir, vid)
    if vdir and os.path.abspath(vdir) not in keys:
        keys.append(os.path.abspath(vdir))
    if kind == "version" and vid:
        keys.append(f"version:{vid}")
    if gdir:
        keys.append(os.path.abspath(gdir))
    return keys


def get_profile(cfg: dict, key: str) -> dict:
    """取某个 profile（缺的键按默认值补齐，返回的是副本）。"""
    profiles = (cfg or {}).get("version_profiles") or {}
    stored = profiles.get(key) if isinstance(profiles, dict) else None
    profile = dict(PROFILE_DEFAULTS)
    if isinstance(stored, dict):
        profile.update({k: v for k, v in stored.items() if v is not None})
    return profile


def resolve_launch_settings(cfg: dict, item: dict | None = None) -> dict:
    """解析「这次启动实际要用」的内存 / Java / JVM 参数。

    优先级：条目 profile（非空值） > 全局 ``launch`` 配置 > 内置默认。
    返回字典里附带 ``sources``，界面可以如实显示「内存来自哪个层级」。
    """
    cfg = cfg or {}
    launch_cfg = cfg.get("launch") or {}
    profile = {}
    key = ""
    if item:
        candidates: list[str] = []
        explicit = str(item.get("profile_key") or "").strip()
        if explicit:
            candidates.append(explicit)
        for extra in profile_keys_for(cfg, item, game_dir=str(item.get("game_dir") or ""),
                                      version=str(item.get("version_id") or "")):
            if extra not in candidates:
                candidates.append(extra)
        profiles = cfg.get("version_profiles") or {}
        for candidate in candidates:
            stored = profiles.get(candidate) if isinstance(profiles, dict) else None
            if isinstance(stored, dict) and stored:
                key = candidate
                profile = get_profile(cfg, candidate)
                break
        if not key:
            key = candidates[0] if candidates else ""

    sources: dict[str, str] = {}

    mem = _as_int(profile.get("memory_mb"), 0)
    if mem > 0:
        sources["memory_mb"] = "本条目"
    else:
        mem = _as_int(launch_cfg.get("memory_mb"), MEMORY_DEFAULT_MB)
        sources["memory_mb"] = "全局设置" if launch_cfg.get("memory_mb") else "默认值"
    mem = max(MEMORY_MIN_MB, min(MEMORY_MAX_MB, mem))

    java_path = str(profile.get("java_path") or "").strip()
    if java_path:
        sources["java_path"] = "本条目"
    else:
        java_path = str(launch_cfg.get("java_path") or "").strip()
        sources["java_path"] = "全局设置" if java_path else "自动探测"

    jvm = str(profile.get("jvm_arguments") or "").strip()
    if jvm:
        sources["jvm_arguments"] = "本条目"
    else:
        jvm = str(launch_cfg.get("jvm_arguments") or "").strip()
        sources["jvm_arguments"] = "全局设置" if jvm else "默认值"

    chinese = profile.get("auto_chinese_language")
    if chinese is None:
        chinese = bool(launch_cfg.get("auto_chinese_language", True))
        sources["auto_chinese_language"] = "全局设置" if launch_cfg.get("auto_chinese_language") is not None else "默认值"
    else:
        chinese = bool(chinese)
        sources["auto_chinese_language"] = "本条目"

    return {
        "profile_key": key,
        "memory_mb": mem,
        "java_path": java_path,
        "jvm_arguments": jvm,
        "auto_chinese_language": chinese,
        "sources": sources,
        "xmx": f"-Xmx{mem}m",
        "xms": f"-Xms{max(MEMORY_MIN_MB, mem // 2)}m",
    }


def validate_fields(fields: dict) -> tuple[dict, list[str]]:
    """保存前校验：返回 (清洗过的字段, 问题列表)。问题列表非空时调用方不许写盘。"""
    problems: list[str] = []
    clean: dict = {}

    if "display_name" in fields:
        clean["display_name"] = str(fields.get("display_name") or "").strip()
    if "description" in fields:
        clean["description"] = str(fields.get("description") or "").strip()
    if "icon" in fields:
        clean["icon"] = str(fields.get("icon") or "自动")
    if "category" in fields:
        clean["category"] = str(fields.get("category") or "自动")
    if "favorite" in fields:
        clean["favorite"] = bool(fields.get("favorite"))

    if "memory_mb" in fields:
        raw = fields.get("memory_mb")
        mem = _as_int(raw, -1)
        if mem < 0:
            problems.append(f"内存必须是数字（收到 {raw!r}）。")
        elif not (MEMORY_MIN_MB <= mem <= MEMORY_MAX_MB):
            problems.append(f"内存要在 {MEMORY_MIN_MB}–{MEMORY_MAX_MB} MB 之间（收到 {mem}）。")
        else:
            clean["memory_mb"] = mem

    if "java_path" in fields:
        java_path = str(fields.get("java_path") or "").strip().strip('"')
        if java_path and not is_abs_path(java_path):
            problems.append(f"Java 路径必须是绝对路径（收到 {java_path}）。")
        elif java_path and not os.path.isfile(java_path):
            # 只警告不拦：用户可能先填路径、稍后装 Java
            clean["java_path"] = java_path
            problems.append(f"提示：这个 Java 路径当前不存在（{java_path}），保存后启动会失败，装好再启动即可。")
        else:
            clean["java_path"] = java_path

    if "jvm_arguments" in fields:
        clean["jvm_arguments"] = str(fields.get("jvm_arguments") or "").strip()

    if "game_dir" in fields:
        game_dir = str(fields.get("game_dir") or "").strip().strip('"')
        if game_dir and not is_abs_path(game_dir):
            problems.append(f"游戏目录必须是绝对路径（收到 {game_dir}）。")
        else:
            clean["game_dir"] = game_dir

    return clean, problems


def blocking_problems(problems: list[str]) -> list[str]:
    """从 ``validate_fields`` 的结果里挑出真正拦保存的问题（``提示：`` 开头的只提示）。"""
    return [p for p in problems if not p.startswith("提示：")]


def apply_profile(cfg: dict, key: str, fields: dict) -> tuple[dict, list[str]]:
    """把校验过的字段写进 ``cfg['version_profiles'][key]``（只在内存里改，保存由调用方做）。"""
    clean, problems = validate_fields(fields)
    if blocking_problems(problems):
        return {}, problems
    profiles = cfg.setdefault("version_profiles", {})
    profile = dict(profiles.get(key) or {})
    profile.update(clean)
    profiles[key] = profile
    return profile, problems


def describe_sources(settings: dict) -> str:
    """一句话说明这次启动的内存/Java 来自哪一层（界面如实显示用）。"""
    sources = settings.get("sources") or {}
    parts = []
    if settings.get("memory_mb"):
        parts.append(f"内存 {settings['memory_mb']} MB（{sources.get('memory_mb', '默认值')}）")
    if sources.get("java_path"):
        parts.append(f"Java：{sources['java_path']}")
    if sources.get("jvm_arguments"):
        parts.append(f"JVM 参数：{sources['jvm_arguments']}")
    return "；".join(parts)
