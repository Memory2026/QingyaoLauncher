"""本地版本 / 实例 / 整合包扫描（只读）。

只扫描用户主动选择或当前实例目录中的真实文件，不联网、不内置他人实例。
支持常见结构：
- <game_dir>/versions/<version_id>/<version_id>.json
- <game_dir>/instances/<instance>/
- <game_dir>/modrinth.index.json / manifest.json / instance.json
- <game_dir>/saves/<save>/level.dat
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any


LOADER_LABELS = {
    "vanilla": "原版",
    "fabric": "Fabric",
    "forge": "Forge",
    "neoforge": "NeoForge",
    "quilt": "Quilt",
}


def official_minecraft_dir() -> str:
    """返回当前系统默认 .minecraft 路径；不存在也返回路径，由调用方判断。"""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
        return os.path.join(appdata, ".minecraft")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/minecraft")
    return os.path.expanduser("~/.minecraft")


def _read_json(path: str) -> dict[str, Any] | None:
    """读取本地 JSON；UTF-8 失败时按 GBK 兜底，避免中文整合包名称乱码或整条读取失败。"""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, "r", encoding=encoding) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else None
        except UnicodeDecodeError:
            continue
        except Exception:
            return None
    return None


def detect_loader(version_id: str, version_json: dict[str, Any] | None = None) -> dict[str, str]:
    """从版本 id / JSON 推断加载器与游戏版本；无法确定时返回 vanilla。"""
    vid = str(version_id or "")
    low = vid.lower()
    game_version = ""
    if isinstance(version_json, dict):
        game_version = str(version_json.get("inheritsFrom") or version_json.get("mainClass") or "")
    loader = "vanilla"
    loader_version = ""

    m = re.search(r"fabric-loader-([^-]+)-(.+)$", low)
    if m:
        loader, loader_version, game_version = "fabric", m.group(1), m.group(2)
    elif low.startswith("fabric-loader-"):
        loader = "fabric"
    elif re.search(r"quilt-loader-([^-]+)-(.+)$", low):
        m = re.search(r"quilt-loader-([^-]+)-(.+)$", low)
        loader, loader_version, game_version = "quilt", m.group(1), m.group(2)
    elif low.startswith("quilt-loader-"):
        loader = "quilt"
    elif "neoforge" in low:
        loader = "neoforge"
        m = re.search(r"neoforge-([0-9][^-]*)-([0-9][^-]*)$", low)
        if m:
            game_version, loader_version = m.group(1), m.group(2)
        else:
            m = re.search(r"neoforge-([0-9][^-]*)$", low)
            if m:
                loader_version = m.group(1)
    elif "forge" in low:
        loader = "forge"
        m = re.search(r"forge-([0-9][^-]*)-([0-9][^-]*)$", low)
        if m:
            game_version, loader_version = m.group(1), m.group(2)
        else:
            m = re.search(r"([0-9][^-]*)-forge-([0-9][^-]*)$", low)
            if m:
                game_version, loader_version = m.group(1), m.group(2)
            else:
                m = re.search(r"forge-([0-9][^-]*)$", low)
                if m:
                    loader_version = m.group(1)
    if not game_version:
        # 原版 id 通常就是 1.21.1 / 26.3；加载器 id 兜底取最后一个版本段。
        if loader == "vanilla" and re.match(r"^[0-9]+(\.[0-9]+)+", vid):
            game_version = vid
        elif loader != "vanilla":
            parts = re.findall(r"\d+(?:\.\d+)+", vid)
            if parts:
                game_version = parts[-1]
    return {
        "loader": loader,
        "loader_version": loader_version,
        "game_version": game_version,
        "label": LOADER_LABELS[loader],
    }


def _entry(kind: str, name: str, title: str, subtitle: str, path: str,
           icon: str, loader: str = "vanilla", game_version: str = "",
           loader_version: str = "", instance_id: str = "", source_path: str = "",
           detail: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "title": title,
        "subtitle": subtitle,
        "path": path,
        "icon": icon,
        "loader": loader,
        "game_version": game_version,
        "loader_version": loader_version,
        "instance_id": instance_id,
        "source_path": source_path,
        "detail": detail or {},
    }


def scan_versions(game_dir: str, source_path: str = "") -> list[dict[str, Any]]:
    versions_dir = os.path.join(game_dir, "versions")
    if not os.path.isdir(versions_dir):
        return []
    result: list[dict[str, Any]] = []
    try:
        names = sorted(os.listdir(versions_dir), reverse=True)
    except OSError:
        return []
    for name in names:
        vdir = os.path.join(versions_dir, name)
        json_path = os.path.join(vdir, f"{name}.json")
        if not os.path.isdir(vdir) or not os.path.isfile(json_path):
            continue
        data = _read_json(json_path) or {}
        info = detect_loader(name, data)
        game_version = info["game_version"] or str(data.get("inheritsFrom") or "")
        subtitle_parts = []
        if game_version:
            subtitle_parts.append(game_version)
        if info["loader"] != "vanilla":
            subtitle_parts.append(info["label"])
            if info["loader_version"]:
                subtitle_parts.append(info["loader_version"])
        subtitle_parts.append("本地已安装")
        result.append(_entry(
            "version", name, name, " · ".join(subtitle_parts), vdir,
            info["loader"] if info["loader"] != "vanilla" else "grass",
            loader=info["loader"], game_version=game_version,
            loader_version=info["loader_version"], source_path=source_path or game_dir,
            detail={"json_path": json_path},
        ))
    return result


def _read_instance_metadata(instance_dir: str) -> tuple[str, dict[str, Any]]:
    for filename in ("instance.json", "modrinth.index.json", "manifest.json"):
        data = _read_json(os.path.join(instance_dir, filename))
        if isinstance(data, dict):
            name = data.get("name") or data.get("displayName") or data.get("title")
            if name:
                return str(name), data
    return "", {}


def scan_instances(game_dir: str, source_path: str = "") -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    instances_dir = os.path.join(game_dir, "instances")
    if os.path.isdir(instances_dir):
        try:
            names = sorted(os.listdir(instances_dir), reverse=True)
        except OSError:
            names = []
        for name in names:
            idir = os.path.join(instances_dir, name)
            if not os.path.isdir(idir):
                continue
            display, meta = _read_instance_metadata(idir)
            versions_dir = os.path.join(idir, "versions")
            if not os.path.isdir(versions_dir):
                versions_dir = os.path.join(idir, "minecraft", "versions")
            loader = "vanilla"
            game_version = ""
            loader_version = ""
            if os.path.isdir(versions_dir):
                try:
                    vnames = sorted(os.listdir(versions_dir), reverse=True)
                except OSError:
                    vnames = []
                for vname in vnames:
                    vjson = os.path.join(versions_dir, vname, f"{vname}.json")
                    if os.path.isfile(vjson):
                        info = detect_loader(vname, _read_json(vjson))
                        if info["loader"] != "vanilla":
                            loader = info["loader"]
                            loader_version = info["loader_version"]
                            game_version = info["game_version"]
                            break
                        if not game_version:
                            game_version = info["game_version"]
            title = display or name
            subtitle = " · ".join([x for x in [game_version, LOADER_LABELS[loader] if loader != "vanilla" else "", "本地实例"] if x])
            result.append(_entry(
                "instance", name, title, subtitle, idir,
                loader if loader != "vanilla" else "box",
                loader=loader, game_version=game_version, loader_version=loader_version,
                source_path=source_path or game_dir, detail={"metadata": meta},
            ))
    # 根目录本身是整合包/实例目录（含 modrinth.index.json / manifest.json）。
    root_name, root_meta = _read_instance_metadata(game_dir)
    if root_name and os.path.isdir(os.path.join(game_dir, "versions")):
        info = detect_loader(str(root_meta.get("versionId") or ""), root_meta)
        result.insert(0, _entry(
            "modpack", os.path.basename(game_dir.rstrip("/\\")) or game_dir,
            root_name, f"整合包 · {info['label']}", game_dir, "box",
            loader=info["loader"], game_version=info["game_version"],
            loader_version=info["loader_version"], source_path=source_path or game_dir,
            detail={"metadata": root_meta},
        ))
    return result


def scan_saves(game_dir: str, source_path: str = "") -> list[dict[str, Any]]:
    saves_dir = os.path.join(game_dir, "saves")
    if not os.path.isdir(saves_dir):
        return []
    result: list[dict[str, Any]] = []
    try:
        names = sorted(os.listdir(saves_dir), reverse=True)
    except OSError:
        return []
    for name in names:
        sdir = os.path.join(saves_dir, name)
        if os.path.isdir(sdir) and os.path.isfile(os.path.join(sdir, "level.dat")):
            result.append(_entry(
                "save", name, name, "本地存档 / 旧实例关联", sdir, "pin",
                source_path=source_path or game_dir,
            ))
    return result


def scan_folder(path: str) -> list[dict[str, Any]]:
    """扫描一个游戏/实例文件夹，返回版本、实例、整合包和存档条目。"""
    if not path or not os.path.isdir(path):
        return []
    entries: list[dict[str, Any]] = []
    entries.extend(scan_versions(path, path))
    entries.extend(scan_instances(path, path))
    entries.extend(scan_saves(path, path))
    # 去重：同路径同类型只保留一条。
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for item in entries:
        key = (item["kind"], os.path.abspath(item["path"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def scan_sources(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """生成版本选择页左侧来源。

    UI18 口径：默认只把本启动器专属/当前实例目录作为主来源；其他启动器目录不自动混入。
    用户显式添加的旧实例/旧目录仍可单独显示，并在标签中标明来源路径。
    """
    from . import config as cfg_mod

    sources: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def add(label: str, path: str, kind: str, instance_id: str = "") -> None:
        if not path:
            return
        abs_path = os.path.abspath(path)
        if abs_path in seen_paths:
            return
        seen_paths.add(abs_path)
        sources.append({
            "label": label,
            "path": abs_path,
            "kind": kind,
            "instance_id": instance_id,
            "exists": os.path.isdir(abs_path),
        })

    active = cfg_mod.get_active_instance(cfg)
    active_dir = cfg_mod.instance_game_dir(cfg, active)
    # r7.8：版本 JSON/Jar 统一放在安装根下（versions/<版本>），必须先扫描安装根，
    # 否则实例运行目录里没有 versions 子目录，版本选择页会看不到已安装版本。
    install_root = cfg_mod.install_root(cfg)
    add(f"游戏安装根 · 版本定义", install_root, "install")
    add(
        f"实例目录 · {active.get('name', '默认实例')}",
        active_dir,
        "active",
        active.get("id", ""),
    )

    for inst in cfg.get("instances", []) or []:
        custom = str(inst.get("game_directory") or "").strip()
        if not custom:
            continue
        abs_custom = os.path.abspath(custom)
        if abs_custom == os.path.abspath(active_dir):
            continue
        add(
            f"本地旧实例 · {inst.get('name', inst.get('id', ''))}",
            abs_custom,
            "instance",
            inst.get("id", ""),
        )

    for path in cfg.get("version_folders", []) or []:
        if isinstance(path, str) and path.strip():
            abs_path = os.path.abspath(path)
            short_name = os.path.basename(os.path.normpath(abs_path)) or abs_path
            add(f"已添加目录 · {short_name}", abs_path, "added")

    return sources
