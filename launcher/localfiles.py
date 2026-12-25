"""本地游戏文件管理：模组/资源包/光影/数据包/存档/截图/崩溃报告，
以及实例备份恢复、整合包导入（本地文件夹/zip/CurseForge manifest 解析）与导出（zip/mrpack）。

版权红线（重要）：
- 导出/备份只打包用户自有文件（mods、resourcepacks、shaderpacks、datapacks、config、saves 等），
  绝不打包官方游戏 jar、libraries、assets、natives、runtime（这些受 Mojang 版权与许可约束）。
- 他人版权模组/资源能否再分发取决于其许可证；导出的整合包应只用于个人分享，
  不要把他人版权文件公开发布。
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime

# 实例目录下可管理的子目录
MANAGED_DIRS = {
    "mods": "mods",
    "resourcepacks": "resourcepacks",
    "shaderpacks": "shaderpacks",
    "datapacks": "datapacks",
    "config": "config",
    "saves": "saves",
    "skins": "skins",
    "screenshots": "screenshots",
    "crash-reports": "crash-reports",
}

# 目录类型的中文显示名（仅用于界面；内部键仍为 MANAGED_DIRS 的英文目录名）
MANAGED_LABELS = {
    "mods": "模组 mods",
    "resourcepacks": "资源包 resourcepacks",
    "shaderpacks": "光影包 shaderpacks",
    "datapacks": "数据包 datapacks",
    "config": "配置 config",
    "saves": "地图 saves",
    "skins": "皮肤 skins",
    "screenshots": "截图 screenshots",
    "crash-reports": "崩溃报告 crash-reports",
}

# 导出/备份默认包含的目录（不含游戏本体）
EXPORT_DIRS = ["mods", "resourcepacks", "shaderpacks", "datapacks", "config"]
BACKUP_DIRS = ["mods", "resourcepacks", "shaderpacks", "datapacks", "config", "saves"]


def subdir(game_dir: str, name: str) -> str:
    return os.path.join(game_dir, MANAGED_DIRS.get(name, name))


def list_files(game_dir: str, name: str, exts: tuple[str, ...] | None = None) -> list[dict]:
    folder = subdir(game_dir, name)
    if not os.path.isdir(folder):
        return []
    result = []
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if not os.path.isfile(path):
            continue
        if exts and not entry.lower().endswith(exts):
            continue
        try:
            stat = os.stat(path)
            result.append(
                {
                    "name": entry,
                    "path": path,
                    "size": stat.st_size,
                    "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                }
            )
        except OSError:
            continue
    return result


def list_saves(game_dir: str) -> list[dict]:
    folder = subdir(game_dir, "saves")
    if not os.path.isdir(folder):
        return []
    result = []
    for entry in sorted(os.listdir(folder)):
        level = os.path.join(folder, entry, "level.dat")
        if os.path.isfile(level):
            result.append({"name": entry, "path": os.path.join(folder, entry)})
    return result


def _safe_world_folder_name(name: str, fallback: str) -> str:
    """清洗世界文件夹名，避免路径分隔符/非法字符；不处理 Windows 保留名以外的复杂场景。"""
    name = os.path.basename(name.replace("\\", "/").rstrip("/"))
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, "_")
    name = name.strip(" .")
    return name or fallback


def import_world_zip(zip_path: str, saves_dir: str, conflict: str = "rename") -> dict:
    """导入世界/存档 zip 到 saves 目录。

    安全解压到临时目录，递归定位含 ``level.dat`` 的世界根目录，再非破坏复制到
    ``saves/<世界名>``。不会删除源 zip，也不会合并/删除已有存档。
    """
    if not os.path.isfile(zip_path):
        raise FileNotFoundError(f"找不到世界压缩包：{zip_path}")
    os.makedirs(saves_dir, exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix=".mc_world_import_", dir=saves_dir)
    try:
        _safe_extract_zip(zip_path, temp_dir)
        level_dat = None
        for root, _dirs, files in os.walk(temp_dir):
            if "level.dat" in files:
                level_dat = os.path.join(root, "level.dat")
                break
        if level_dat is None:
            raise ValueError("压缩包内未找到 level.dat；请确认它是 Minecraft 世界/存档 zip，而不是普通资源包。")

        world_root = os.path.dirname(level_dat)
        fallback = os.path.splitext(os.path.basename(zip_path))[0] or "imported_world"
        # level.dat 位于解压临时目录根时，world_root 是随机临时目录名；此时应使用 ZIP 文件名。
        if os.path.abspath(world_root) == os.path.abspath(temp_dir):
            world_name = _safe_world_folder_name(fallback, fallback)
        else:
            world_name = _safe_world_folder_name(os.path.basename(world_root), fallback)
        target = os.path.join(saves_dir, world_name)
        if os.path.exists(target):
            if conflict == "skip":
                return {"world_name": world_name, "target_dir": target, "level_dat": os.path.join(target, "level.dat"), "skipped": True}
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            candidate = os.path.join(saves_dir, f"{world_name}_imported_{stamp}")
            index = 1
            while os.path.exists(candidate):
                candidate = os.path.join(saves_dir, f"{world_name}_imported_{stamp}_{index}")
                index += 1
            target = candidate
        shutil.copytree(world_root, target)
        if not os.path.isfile(os.path.join(target, "level.dat")):
            raise FileNotFoundError("复制后未在目标目录找到 level.dat，导入未完成。")
        return {
            "world_name": os.path.basename(target),
            "target_dir": target,
            "level_dat": os.path.join(target, "level.dat"),
            "skipped": False,
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def delete_path(path: str, allowed_root: str) -> None:
    """删除文件/目录，强制路径必须位于 allowed_root 内（防误删/路径穿越）。"""
    abs_path = os.path.abspath(path)
    abs_root = os.path.abspath(allowed_root)
    if os.path.commonpath([abs_root, abs_path]) != abs_root:
        raise ValueError("路径不在允许的实例目录内，已拒绝删除。")
    if os.path.isdir(abs_path) and not os.path.islink(abs_path):
        shutil.rmtree(abs_path)
    elif os.path.isfile(abs_path) or os.path.islink(abs_path):
        os.remove(abs_path)
    else:
        raise FileNotFoundError(path)


def open_folder(path: str) -> None:
    """跨平台打开文件夹（Windows 资源管理器 / macOS Finder / Linux 文件管理器）。"""
    os.makedirs(path, exist_ok=True)
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys_platform() == "darwin":
        import subprocess

        subprocess.Popen(["open", path])
    else:
        import subprocess

        subprocess.Popen(["xdg-open", path])


def sys_platform() -> str:
    import sys

    return sys.platform


# ---------------- 备份 / 恢复 ----------------

def backup_instance(game_dir: str, out_zip: str, include_saves: bool = True) -> str:
    """把实例的 mods/资源包/配置/存档等打包为 zip（不含游戏本体）。"""
    dirs = list(BACKUP_DIRS)
    if not include_saves:
        dirs = [d for d in dirs if d != "saves"]
    manifest = {
        "app": "mc-offline-launcher",
        "type": "instance-backup",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "instance_dir": os.path.basename(os.path.abspath(game_dir)),
        "included": dirs,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("instance-backup.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for d in dirs:
            folder = subdir(game_dir, d)
            if not os.path.isdir(folder):
                continue
            for root, _dirs, files in os.walk(folder):
                for f in files:
                    full = os.path.join(root, f)
                    arc = os.path.relpath(full, game_dir)
                    zf.write(full, arc)
    return out_zip


def restore_backup(zip_path: str, game_dir: str) -> str:
    """从备份 zip 恢复到实例目录；只解压白名单顶层目录，拒绝绝对路径/.. 穿越。"""
    allowed = set(BACKUP_DIRS)
    os.makedirs(game_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            name = _decode_zip_member_name(member).replace("\\", "/")
            if name.startswith("instance-backup.json"):
                continue
            top = name.split("/", 1)[0]
            if top not in allowed:
                continue
            target = os.path.abspath(os.path.join(game_dir, name))
            if os.path.commonpath([os.path.abspath(game_dir), target]) != os.path.abspath(game_dir):
                raise ValueError(f"备份内存在非法路径：{name}")
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
    return game_dir


# ---------------- 导出 ----------------

def export_instance_zip(
    game_dir: str,
    out_zip: str,
    include_saves: bool = False,
    include_config: bool = True,
    dirs: list[str] | None = None,
) -> str:
    """导出通用 zip：实例清单 + 白名单目录（不含游戏本体）。

    dirs 显式传入时以它为准（用于“仅备份 mods/config/saves”等精简导出）；
    否则使用默认 EXPORT_DIRS，并按 include_config/include_saves 调整。
    """
    if dirs is not None:
        dirs = list(dirs)
        if include_saves and "saves" not in dirs:
            dirs.append("saves")
    else:
        dirs = list(EXPORT_DIRS)
        if not include_config:
            dirs = [d for d in dirs if d != "config"]
        if include_saves:
            dirs.append("saves")
    manifest = {
        "app": "mc-offline-launcher",
        "type": "generic-instance-export",
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "instance_dir": os.path.basename(os.path.abspath(game_dir)),
        "included": dirs,
        "note": "不含官方游戏 jar/库/资源；请遵守各模组/资源的分发许可。",
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("instance-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for d in dirs:
            folder = subdir(game_dir, d)
            if not os.path.isdir(folder):
                continue
            for root, _dirs, files in os.walk(folder):
                for f in files:
                    full = os.path.join(root, f)
                    zf.write(full, os.path.relpath(full, game_dir))
    return out_zip


def export_mrpack(
    game_dir: str,
    out_mrpack: str,
    name: str,
    mc_version: str,
    loader: str | None = None,
    loader_version: str | None = None,
    include_saves: bool = False,
) -> str:
    """导出为 .mrpack（Modrinth 格式）。

    实现方式（诚实说明边界）：
    - 生成 modrinth.index.json（formatVersion 1，dependencies 记录 MC 与加载器）；
    - 模组/资源包/配置等放入 overrides/ 目录，安装时会被原样复制到实例；
    - 本版不解析 Modrinth 下载 URL/sha1，因此 index.files 为空；
      若要在 Modrinth 平台发布或让其他启动器自动下载模组，需要按官方规范补全 files 条目。
    """
    dependencies: dict = {"minecraft": mc_version}
    loader_key = {
        "forge": "forge",
        "neoforge": "neoforge",
        "fabric": "fabric-loader",
        "quilt": "quilt-loader",
    }.get((loader or "").lower())
    if loader_key and loader_version:
        dependencies[loader_key] = loader_version
    index = {
        "formatVersion": 1,
        "gameVersion": mc_version,
        "versionId": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "name": name or "导出的整合包",
        "summary": "由 Qingyao 导出（overrides 方式，未含在线下载条目）",
        "dependencies": dependencies,
        "files": [],
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_mrpack)), exist_ok=True)
    copy_dirs = ["mods", "resourcepacks", "shaderpacks", "datapacks", "config"]
    if include_saves:
        copy_dirs.append("saves")
    with zipfile.ZipFile(out_mrpack, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("modrinth.index.json", json.dumps(index, ensure_ascii=False, indent=2))
        for d in copy_dirs:
            folder = subdir(game_dir, d)
            if not os.path.isdir(folder):
                continue
            for root, _dirs, files in os.walk(folder):
                for f in files:
                    full = os.path.join(root, f)
                    arc = f"overrides/{os.path.relpath(full, game_dir)}"
                    zf.write(full, arc)
    return out_mrpack


# ---------------- 导入 ----------------

def _decode_zip_member_name(member: zipfile.ZipInfo) -> str:
    """解码 ZIP 条目名：优先 UTF-8 标志；无标志时按 CP437 还原字节并尝试 GBK/CP936。

    Windows 资源管理器/旧压缩工具生成的中文 ZIP 常不置 UTF-8 标志，Python 会先按
    CP437 解出乱码；这里只做文件名编码兜底，不改变条目内容。
    """
    name = str(member.filename or "")
    if member.flag_bits & 0x800:
        return name
    try:
        raw = name.encode("cp437", errors="replace")
    except Exception:  # noqa: BLE001
        return name
    for encoding in ("utf-8", "gbk", "cp936"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return name


def _safe_extract_zip(zip_path: str, target_dir: str) -> list[str]:
    """安全解压 zip 到 target_dir，返回解压出的顶层条目名。"""
    os.makedirs(target_dir, exist_ok=True)
    target_abs = os.path.abspath(target_dir)
    top_entries: set[str] = set()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            name = _decode_zip_member_name(member).replace("\\", "/")
            if name.endswith("/"):
                continue
            dest = os.path.abspath(os.path.join(target_dir, name))
            if os.path.commonpath([target_abs, dest]) != target_abs:
                raise ValueError(f"压缩包内存在非法路径：{name}")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(member) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
            top_entries.add(name.split("/", 1)[0])
    return sorted(top_entries)


def import_local_zip(zip_path: str, target_dir: str) -> list[str]:
    """导入本地 zip 整合包/实例压缩包：安全解压到实例目录。

    支持两种常见结构：
    1) 根目录直接含 mods/resourcepacks/config 等；
    2) 根目录只有一个顶层文件夹（解压后把其内容合并进实例目录）。
    """
    top = _safe_extract_zip(zip_path, target_dir)
    # 若全部内容都在唯一顶层文件夹内，且该文件夹下有 mods/config 等，则上移一层
    if len(top) == 1:
        only = os.path.join(target_dir, top[0])
        if os.path.isdir(only):
            markers = {"mods", "resourcepacks", "config", "saves", "manifest.json", "instance-manifest.json"}
            if any(os.path.exists(os.path.join(only, m)) for m in markers):
                for item in os.listdir(only):
                    src = os.path.join(only, item)
                    dst = os.path.join(target_dir, item)
                    if os.path.exists(dst):
                        continue
                    shutil.move(src, dst)
                try:
                    os.rmdir(only)
                except OSError:
                    pass
    return top


def import_local_folder(src_dir: str, target_dir: str) -> list[str]:
    """从本地文件夹导入：只复制白名单目录（mods/resourcepacks/shaderpacks/datapacks/config/saves）。"""
    os.makedirs(target_dir, exist_ok=True)
    copied = []
    for d in ["mods", "resourcepacks", "shaderpacks", "datapacks", "config", "saves"]:
        src = os.path.join(src_dir, d)
        if not os.path.isdir(src):
            continue
        dst = os.path.join(target_dir, d)
        if os.path.isdir(dst):
            # 合并复制，不删除目标已有文件
            for root, _dirs, files in os.walk(src):
                rel = os.path.relpath(root, src)
                out_root = os.path.join(dst, rel) if rel != "." else dst
                os.makedirs(out_root, exist_ok=True)
                for f in files:
                    shutil.copy2(os.path.join(root, f), os.path.join(out_root, f))
        else:
            shutil.copytree(src, dst)
        copied.append(d)
    return copied


def parse_curseforge_manifest(path: str) -> dict:
    """解析 CurseForge manifest.json（仅元数据，不下载）。

    返回 {name, mc_version, loaders, files:[{projectID,fileID,required}]}。
    下载 CurseForge 文件需要 API Key（CurseForge 官方 API 条款），本版不实现自动下载，
    界面会提示用户改用 mrpack/本地文件夹导入，或在 V2 接入带 Key 的 CurseForge API。
    """
    if os.path.isdir(path):
        manifest_path = os.path.join(path, "manifest.json")
    else:
        manifest_path = path
    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    mc = (data.get("minecraft") or {}).get("version", "")
    loaders = []
    for loader in (data.get("minecraft") or {}).get("modLoaders", []) or []:
        if isinstance(loader, dict):
            loaders.append({"id": loader.get("id", ""), "primary": bool(loader.get("primary"))})
    files = []
    for item in data.get("files", []) or []:
        if isinstance(item, dict):
            files.append(
                {
                    "projectID": item.get("projectID"),
                    "fileID": item.get("fileID"),
                    "required": bool(item.get("required", True)),
                }
            )
    return {
        "name": data.get("name", ""),
        "mc_version": mc,
        "loaders": loaders,
        "files": files,
        "note": "CurseForge 自动下载需要 API Key；本版仅解析清单，不下载。",
    }
