"""本地资源迁移/导入扫描与复制。

边界（重要）：
- 本模块只处理用户主动选择的本地目录/文件，不联网、不内置任何模组、地图、材质或皮肤。
- 默认复制而不是移动，避免破坏旧启动器/旧实例目录；移动模式也不会在失败时删除源文件。
- 不读取 PCL 等启动器的专有配置、图标、截图或素材；只识别通用的 .minecraft/实例资源目录结构。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from datetime import datetime

CATEGORY_LABELS = {
    "mods": "模组",
    "modpacks": "整合包",
    "datapacks": "数据包",
    "resourcepacks": "资源包",
    "shaderpacks": "光影包",
    "saves": "地图",
    "skins": "皮肤",
}

CATEGORY_DIRS = {
    "mods": "mods",
    "modpacks": "modpacks",
    "datapacks": "datapacks",
    "resourcepacks": "resourcepacks",
    "shaderpacks": "shaderpacks",
    "saves": "saves",
    "skins": "skins",
}

# 本轮支持从旧启动器目录批量导入的分类；整合包继续走实例页已有导入链路。
IMPORTABLE_CATEGORIES = ("mods", "resourcepacks", "shaderpacks", "datapacks", "saves", "skins")

_MC_VERSION_RE = re.compile(r"1\.\d+(?:\.\d+)?")
_LOADER_KEYWORDS = (
    ("neoforge", "NeoForge"),
    ("fabric", "Fabric"),
    ("forge", "Forge"),
    ("quilt", "Quilt"),
)


def human_size(num: int | None) -> str:
    if num is None:
        return "文件夹"
    try:
        value = float(num)
    except (TypeError, ValueError):
        return "未知大小"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def _safe_file_size(path: str) -> int | None:
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _guess_mod_info(name: str) -> str:
    lower = name.lower()
    parts: list[str] = []
    for keyword, label in _LOADER_KEYWORDS:
        if keyword in lower:
            parts.append(label)
            break
    match = _MC_VERSION_RE.search(name)
    if match:
        parts.append(f"MC {match.group(0)}")
    return " · ".join(parts) if parts else "加载器/版本需在导入后核对"


def _make_item(category: str, path: str, name: str, kind: str) -> dict:
    is_dir = os.path.isdir(path)
    size = None if is_dir else _safe_file_size(path)
    info = ""
    if category == "mods" and not is_dir:
        info = _guess_mod_info(name)
    elif category == "saves" and is_dir:
        info = "地图文件夹（含 level.dat）" if os.path.isfile(os.path.join(path, "level.dat")) else "文件夹"
    elif category == "skins" and not is_dir:
        info = "皮肤 PNG"
    elif category in ("resourcepacks", "shaderpacks", "datapacks"):
        info = "压缩包" if not is_dir else "资源文件夹"
    return {
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, category),
        "name": name,
        "path": os.path.abspath(path),
        "kind": kind,
        "size": size,
        "size_text": human_size(size),
        "info": info,
    }


def _scan_category_dir(folder: str, category: str) -> list[dict]:
    items: list[dict] = []
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return items
    for entry in entries:
        path = os.path.join(folder, entry)
        try:
            is_dir = os.path.isdir(path)
            lower = entry.lower()
            if category == "mods":
                if not is_dir and lower.endswith((".jar", ".zip")):
                    items.append(_make_item(category, path, entry, "file"))
            elif category == "resourcepacks":
                if (not is_dir and lower.endswith(".zip")) or is_dir:
                    items.append(_make_item(category, path, entry, "folder" if is_dir else "file"))
            elif category == "shaderpacks":
                if (not is_dir and lower.endswith(".zip")) or is_dir:
                    items.append(_make_item(category, path, entry, "folder" if is_dir else "file"))
            elif category == "datapacks":
                if (not is_dir and lower.endswith(".zip")) or is_dir:
                    items.append(_make_item(category, path, entry, "folder" if is_dir else "file"))
            elif category == "saves":
                if is_dir and os.path.isfile(os.path.join(path, "level.dat")):
                    items.append(_make_item(category, path, entry, "folder"))
                elif not is_dir and lower.endswith(".zip"):
                    items.append(_make_item(category, path, entry, "file"))
            elif category == "skins":
                if not is_dir and lower.endswith(".png"):
                    items.append(_make_item(category, path, entry, "file"))
        except OSError:
            continue
    return items


def scan_source(source_dir: str, category: str | None = None) -> list[dict]:
    """扫描旧启动器实例/.minecraft 目录或某个资源目录。

    支持三种输入：
    1. 含 mods/resourcepacks/... 子目录的实例根目录；
    2. 直接选择 mods/resourcepacks/saves 等分类目录；
    3. 选择一个资源文件所在目录（按 category 或文件名推断）。
    """
    if not source_dir or not os.path.isdir(source_dir):
        return []
    source_dir = os.path.abspath(source_dir)
    categories = [category] if category in IMPORTABLE_CATEGORIES else list(IMPORTABLE_CATEGORIES)
    result: list[dict] = []

    if category in IMPORTABLE_CATEGORIES:
        direct = os.path.join(source_dir, CATEGORY_DIRS[category])
        if os.path.isdir(direct):
            result.extend(_scan_category_dir(direct, category))
        elif os.path.basename(source_dir.rstrip("/\\")) == CATEGORY_DIRS[category]:
            result.extend(_scan_category_dir(source_dir, category))
        else:
            result.extend(_scan_category_dir(source_dir, category))
        return result

    found_known_subdir = False
    for cat in categories:
        sub = os.path.join(source_dir, CATEGORY_DIRS[cat])
        if os.path.isdir(sub):
            found_known_subdir = True
            result.extend(_scan_category_dir(sub, cat))

    if found_known_subdir:
        return result

    base_name = os.path.basename(source_dir.rstrip("/\\"))
    if base_name in CATEGORY_DIRS:
        cat = next(k for k, v in CATEGORY_DIRS.items() if v == base_name)
        if cat in IMPORTABLE_CATEGORIES:
            return _scan_category_dir(source_dir, cat)

    # 直接选择了一个混合资源目录：按内容做轻量推断，不做任何复制。
    for entry in sorted(os.listdir(source_dir)):
        path = os.path.join(source_dir, entry)
        lower = entry.lower()
        try:
            if os.path.isdir(path):
                if os.path.isfile(os.path.join(path, "level.dat")):
                    result.append(_make_item("saves", path, entry, "folder"))
                elif os.path.isfile(os.path.join(path, "pack.mcmeta")):
                    result.append(_make_item("resourcepacks", path, entry, "folder"))
                else:
                    # 未知文件夹不强行归类，避免误导入。
                    continue
            elif lower.endswith(".png"):
                result.append(_make_item("skins", path, entry, "file"))
            elif lower.endswith(".jar"):
                result.append(_make_item("mods", path, entry, "file"))
            elif lower.endswith(".zip"):
                # 压缩包无法仅凭扩展名区分资源包/光影/数据包/地图，留给用户在预览窗选择分类。
                result.append(_make_item("resourcepacks", path, entry, "file"))
        except OSError:
            continue
    return result


def _has_resource_dirs(path: str) -> bool:
    return any(os.path.isdir(os.path.join(path, CATEGORY_DIRS[cat])) for cat in IMPORTABLE_CATEGORIES)


def discover_resource_roots(source_dir: str) -> list[dict]:
    """发现任意启动器根目录、实例目录或 .minecraft 目录。

    只按通用目录名识别，不读取启动器专有配置、图标或素材。支持：
    - 选择的目录本身就是实例/.minecraft 根；
    - 根目录下直接有 mods/resourcepacks/...；
    - 根目录下的 instances/、versions/、profiles/、.minecraft/ 等常见容器；
    - 根目录下一层的多个实例目录。
    """
    if not source_dir or not os.path.isdir(source_dir):
        return []
    base = os.path.abspath(source_dir)
    roots: list[dict] = []
    seen: set[str] = set()

    def add(path: str, label: str, kind: str) -> None:
        path = os.path.abspath(path)
        if path in seen or not os.path.isdir(path):
            return
        if _has_resource_dirs(path):
            seen.add(path)
            roots.append({"path": path, "label": label, "kind": kind})

    add(base, os.path.basename(base.rstrip("/\\")) or base, "root")

    try:
        children = [os.path.join(base, name) for name in sorted(os.listdir(base))]
    except OSError:
        children = []

    for child in children:
        if not os.path.isdir(child):
            continue
        name = os.path.basename(child)
        add(child, name, "instance")
        if name.lower() in {"instances", "versions", "profiles", ".minecraft", "game", "games"}:
            try:
                grandchildren = [os.path.join(child, sub) for sub in sorted(os.listdir(child))]
            except OSError:
                grandchildren = []
            for grand in grandchildren:
                if os.path.isdir(grand):
                    add(grand, f"{name}/{os.path.basename(grand)}", "instance")
    return roots


def scan_roots(roots: list[dict] | list[str], category: str | None = None) -> list[dict]:
    """扫描多个已发现的实例根目录；条目带 source_root/source_instance。"""
    result: list[dict] = []
    seen_paths: set[str] = set()
    for root in roots or []:
        if isinstance(root, str):
            root_path = root
            label = os.path.basename(root.rstrip("/\\")) or root
        else:
            root_path = root.get("path", "")
            label = root.get("label") or os.path.basename(root_path.rstrip("/\\"))
        if not root_path:
            continue
        for item in scan_source(root_path, category):
            path = item.get("path")
            if path in seen_paths:
                continue
            seen_paths.add(path)
            item["source_root"] = root_path
            item["source_instance"] = label
            result.append(item)
    return result


def file_sha256(path: str, chunk_size: int = 1024 * 1024) -> str | None:
    """计算文件 SHA-256；文件夹或不可读文件返回 None。"""
    if not os.path.isfile(path):
        return None
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(chunk_size)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def mark_duplicates(items: list[dict], compute_hashes: bool = True) -> list[dict]:
    """按“分类 + 文件哈希”标记重复文件；不删除任何源文件。

    文件夹不做哈希，只按路径去重。返回原列表（原地补充字段），便于 GUI 展示。
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in items:
        item.setdefault("duplicate_of", "")
        item.setdefault("duplicate_group_size", 1)
        if compute_hashes and item.get("kind") == "file":
            item["sha256"] = file_sha256(item["path"]) or ""
        else:
            item["sha256"] = ""
        key = (item.get("category", ""), item.get("sha256", "") or f"path:{item.get('path','')}")
        groups.setdefault(key, []).append(item)
    for group in groups.values():
        if len(group) <= 1:
            continue
        first = group[0]
        for idx, item in enumerate(group):
            item["duplicate_group_size"] = len(group)
            if idx > 0:
                item["duplicate_of"] = first.get("path", "")
    return items


def unique_import_items(items: list[dict]) -> list[dict]:
    """导入前默认只保留每组重复文件的第一项；重复项保留在原列表供提示。"""
    kept: list[dict] = []
    seen_groups: set[tuple[str, str]] = set()
    for item in items:
        key = (item.get("category", ""), item.get("sha256", "") or f"path:{item.get('path','')}")
        if key in seen_groups and item.get("sha256"):
            continue
        seen_groups.add(key)
        kept.append(item)
    return kept


def _unique_destination(target_dir: str, name: str, conflict: str) -> str | None:
    dest = os.path.join(target_dir, name)
    if not os.path.exists(dest):
        return dest
    if conflict == "skip":
        return None
    if conflict == "overwrite":
        return dest
    stem, ext = os.path.splitext(name)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for i in range(1, 1000):
        suffix = f"_imported_{stamp}" if i == 1 else f"_imported_{stamp}_{i}"
        candidate = os.path.join(target_dir, f"{stem}{suffix}{ext}")
        if not os.path.exists(candidate):
            return candidate
    raise FileExistsError(f"无法为 {name} 生成不冲突的目标名称")


def _copy_or_move(src: str, dest: str, mode: str, conflict: str) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if mode == "move":
        if os.path.exists(dest):
            if conflict == "overwrite":
                if os.path.isdir(dest) and not os.path.islink(dest):
                    shutil.rmtree(dest)
                else:
                    os.remove(dest)
            else:
                raise FileExistsError(dest)
        shutil.move(src, dest)
        return

    if os.path.isdir(src):
        shutil.copytree(src, dest, dirs_exist_ok=(conflict == "overwrite"))
    else:
        shutil.copy2(src, dest)


def import_items(
    items: list[dict],
    target_game_dir: str,
    *,
    mode: str = "copy",
    conflict: str = "rename",
) -> dict:
    """把预览中选中的资源导入当前实例目录。

    返回结构化报告；单个失败不会中断整批导入。
    """
    report = {
        "target_game_dir": os.path.abspath(target_game_dir),
        "mode": mode,
        "conflict": conflict,
        "imported": [],
        "skipped": [],
        "failed": [],
        "target_dirs": {},
    }
    if not target_game_dir:
        raise ValueError("目标实例游戏目录为空")

    for item in items or []:
        category = item.get("category")
        if category not in CATEGORY_DIRS:
            report["failed"].append({"name": item.get("name", ""), "error": "未知资源分类"})
            continue
        src = item.get("path") or ""
        name = item.get("name") or os.path.basename(src)
        target_dir = os.path.join(target_game_dir, CATEGORY_DIRS[category])
        report["target_dirs"][category] = target_dir
        try:
            if not os.path.exists(src):
                raise FileNotFoundError(src)
            # 世界 zip 必须解压并定位 level.dat，不能原样复制成 saves/<名>.zip。
            if category == "saves" and os.path.isfile(src) and name.lower().endswith(".zip"):
                from . import localfiles
                world_result = localfiles.import_world_zip(
                    src, target_dir, conflict="skip" if conflict == "skip" else "rename"
                )
                if mode == "move" and not world_result.get("skipped"):
                    os.remove(src)
                report["imported"].append({
                    "name": name,
                    "category": category,
                    "target": world_result.get("target_dir", target_dir),
                    "action": "world_import",
                    "skipped": bool(world_result.get("skipped")),
                })
                continue
            dest = _unique_destination(target_dir, name, conflict)
            if dest is None:
                report["skipped"].append({"name": name, "category": category, "target_dir": target_dir})
                continue
            _copy_or_move(src, dest, mode=mode, conflict=conflict)
            report["imported"].append({
                "name": name,
                "category": category,
                "target": dest,
                "action": "moved" if mode == "move" else "copied",
            })
        except Exception as exc:  # noqa: BLE001 - 批量导入需要收集每项错误
            report["failed"].append({"name": name, "category": category, "error": f"{type(exc).__name__}: {exc}"})
    return report


def report_text(report: dict) -> str:
    lines = [
        f"目标实例目录：{report.get('target_game_dir', '')}",
        f"模式：{'移动' if report.get('mode') == 'move' else '复制'}；冲突处理：{report.get('conflict', 'rename')}",
        f"成功 {len(report.get('imported', []))} 项；跳过 {len(report.get('skipped', []))} 项；失败 {len(report.get('failed', []))} 项。",
    ]
    for item in report.get("imported", []):
        lines.append(f"[成功] {item.get('category_label') or item.get('category')}：{item.get('name')} -> {item.get('target')}")
    for item in report.get("skipped", []):
        lines.append(f"[跳过] {item.get('category')}：{item.get('name')}（目标已存在）")
    for item in report.get("failed", []):
        lines.append(f"[失败] {item.get('category')}：{item.get('name')} — {item.get('error')}")
    return "\n".join(lines)
