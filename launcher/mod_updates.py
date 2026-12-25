"""已安装模组更新检查框架（只检查，不自动替换）。

现状边界：
- 本模块读取当前实例 mods 目录中的 .jar 元数据，并尝试通过公开 Modrinth API 匹配项目。
- 本地 jar 若缺少 Fabric/Forge/NeoForge 元数据或 Modrinth 项目标识，会标记为“无法识别来源”，不猜测更新。
- 本轮不执行下载、备份、替换或回滚；GUI 不得显示为已可用的更新按钮。
- 兼容版本按当前实例游戏版本与加载器过滤；无法确定加载器时只做项目级查询，不承诺兼容。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime

from . import modrinth

_VERSION_RE = re.compile(r"\d+(?:\.\d+)*")


def _parse_toml_simple(text: str) -> dict:
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"')
        if key in {"modId", "version", "displayName", "loaderVersion"}:
            result[key] = value
    return result


def read_jar_metadata(path: str) -> dict:
    """读取常见模组元数据；失败时返回空字典，不抛异常。"""
    meta: dict = {"file": os.path.basename(path), "path": path, "mod_id": "", "name": "", "version": "", "loader": ""}
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "fabric.mod.json" in names:
                try:
                    data = json.loads(zf.read("fabric.mod.json").decode("utf-8", errors="replace"))
                    meta["mod_id"] = str(data.get("id") or "")
                    meta["name"] = str(data.get("name") or meta["mod_id"])
                    meta["version"] = str(data.get("version") or "")
                    meta["loader"] = "fabric"
                except (json.JSONDecodeError, OSError):
                    pass
            for toml_name, loader in (
                ("META-INF/mods.toml", "forge"),
                ("META-INF/neoforge.mods.toml", "neoforge"),
            ):
                if toml_name in names:
                    try:
                        parsed = _parse_toml_simple(zf.read(toml_name).decode("utf-8", errors="replace"))
                        meta["mod_id"] = parsed.get("modId", meta["mod_id"])
                        meta["name"] = parsed.get("displayName", meta["name"]) or meta["mod_id"]
                        meta["version"] = parsed.get("version", meta["version"])
                        meta["loader"] = loader
                    except OSError:
                        pass
            if not meta["version"] and "META-INF/MANIFEST.MF" in names:
                try:
                    manifest = zf.read("META-INF/MANIFEST.MF").decode("utf-8", errors="replace")
                    for line in manifest.splitlines():
                        if line.lower().startswith("implementation-version:"):
                            meta["version"] = line.split(":", 1)[1].strip()
                        elif line.lower().startswith("implementation-title:") and not meta["name"]:
                            meta["name"] = line.split(":", 1)[1].strip()
                        elif line.lower().startswith("automatic-module-name:") and not meta["mod_id"]:
                            meta["mod_id"] = line.split(":", 1)[1].strip()
                except OSError:
                    pass
    except (zipfile.BadZipFile, OSError):
        return meta
    if not meta["name"]:
        meta["name"] = meta["file"]
    return meta


def _version_key(value: str):
    match = _VERSION_RE.search(value or "")
    if not match:
        return (0,)
    return tuple(int(x) for x in match.group(0).split("."))


def is_newer_version(latest: str, current: str) -> bool:
    if not latest or not current:
        return False
    latest_key = _version_key(latest)
    current_key = _version_key(current)
    if latest_key != current_key:
        return latest_key > current_key
    return latest.strip().lower() != current.strip().lower()


def _project_direct(project_id: str, base: str, timeout: int) -> dict | None:
    import requests

    try:
        resp = requests.get(
            f"{base.rstrip('/')}/v2/project/{project_id}",
            headers=modrinth._headers(),
            timeout=timeout,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception:  # noqa: BLE001 - 单个项目匹配失败应继续下一个
        return None
    return None


def find_modrinth_project(meta: dict, base: str = modrinth.DEFAULT_BASE, timeout: int = 25) -> dict | None:
    mod_id = (meta.get("mod_id") or "").strip()
    if mod_id:
        project = _project_direct(mod_id, base, timeout)
        if project:
            return project
    query = meta.get("name") or meta.get("mod_id") or meta.get("file")
    if not query:
        return None
    try:
        hits = modrinth.search_projects(query, project_type="mod", limit=5, base=base, timeout=timeout)
    except Exception:  # noqa: BLE001
        return None
    if not hits:
        return None
    if mod_id:
        for hit in hits:
            if str(hit.get("slug") or "").lower() == mod_id.lower() or str(hit.get("project_id") or "") == mod_id:
                return hit
    return hits[0]


def _compatible_versions(versions: list[dict], game_version: str, loader: str) -> list[dict]:
    result = []
    for version in versions or []:
        game_versions = version.get("game_versions") or []
        loaders = version.get("loaders") or []
        if game_version and game_versions and game_version not in game_versions:
            continue
        if loader and loaders and loader.lower() not in [str(x).lower() for x in loaders]:
            continue
        result.append(version)
    return result


def latest_compatible_version(
    project_id: str,
    game_version: str = "",
    loader: str = "",
    base: str = modrinth.DEFAULT_BASE,
    timeout: int = 25,
) -> dict | None:
    versions = modrinth.list_versions(project_id, game_version=None, loader=None, base=base, timeout=timeout)
    compatible = _compatible_versions(versions, game_version, loader)
    if not compatible:
        return None
    return sorted(compatible, key=lambda v: _version_key(str(v.get("version_number") or "")), reverse=True)[0]


def scan_installed_mods(
    game_dir: str,
    game_version: str = "",
    loader: str = "",
    *,
    base: str = modrinth.DEFAULT_BASE,
    timeout: int = 25,
) -> list[dict]:
    """扫描当前实例 mods 目录并检查更新；网络/匹配失败按单项返回，不中断整批。"""
    mods_dir = os.path.join(game_dir, "mods")
    if not os.path.isdir(mods_dir):
        return []
    results: list[dict] = []
    for entry in sorted(os.listdir(mods_dir)):
        path = os.path.join(mods_dir, entry)
        if not os.path.isfile(path) or not entry.lower().endswith((".jar", ".zip")):
            continue
        meta = read_jar_metadata(path)
        item = {
            "file": entry,
            "path": path,
            "mod_id": meta.get("mod_id", ""),
            "name": meta.get("name", entry),
            "current_version": meta.get("version", ""),
            "loader": meta.get("loader") or loader,
            "project_id": "",
            "project_slug": "",
            "latest_version": "",
            "update_available": False,
            "status": "",
            "detail": "",
        }
        if not meta.get("mod_id"):
            item["status"] = "无法识别来源"
            item["detail"] = "缺少 Modrinth 项目 ID 或标准模组元数据；请手动核对，不自动猜测更新。"
            results.append(item)
            continue
        try:
            project = find_modrinth_project(meta, base=base, timeout=timeout)
            if not project:
                item["status"] = "未匹配到 Modrinth 项目"
                item["detail"] = "本地模组可能来自其他平台或来源不同；未执行更新。"
                results.append(item)
                continue
            item["project_id"] = str(project.get("project_id") or project.get("id") or "")
            item["project_slug"] = str(project.get("slug") or "")
            latest = latest_compatible_version(
                item["project_id"] or item["project_slug"],
                game_version=game_version,
                loader=item["loader"] or loader,
                base=base,
                timeout=timeout,
            )
            if not latest:
                item["status"] = "无兼容版本"
                item["detail"] = f"未找到匹配 MC {game_version or '任意版本'} / {item['loader'] or '任意加载器'} 的版本。"
                results.append(item)
                continue
            item["latest_version"] = str(latest.get("version_number") or "")
            item["latest_version_info"] = latest
            if is_newer_version(item["latest_version"], item["current_version"]):
                item["update_available"] = True
                item["status"] = "可更新"
                item["detail"] = f"当前 {item['current_version'] or '未知'} → 最新兼容 {item['latest_version']}；下载替换/备份/回滚本轮未开放。"
            else:
                item["status"] = "已是最新或版本无法比较"
                item["detail"] = f"最新兼容版本：{item['latest_version']}。"
        except Exception as exc:  # noqa: BLE001 - 单项网络失败不影响其他模组
            item["status"] = "检查失败"
            item["detail"] = f"{type(exc).__name__}: {exc}"
        results.append(item)
    return results


def _sha1_file(path: str) -> str | None:
    digest = hashlib.sha1()
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _primary_file(version_info: dict) -> dict:
    files = version_info.get("files") or []
    return next((f for f in files if f.get("primary")), files[0]) if files else {}


def update_mods(
    items: list[dict],
    game_dir: str,
    *,
    backup: bool = True,
    progress_cb=None,
) -> dict:
    """下载并替换可更新模组；更新前备份旧 jar，失败尽量回滚。

    只处理 scan_installed_mods 标记为 update_available 且带 latest_version_info 的条目。
    本函数不负责游戏进程占用检测；GUI 应在游戏运行/更新进行中阻止启动。
    """
    mods_dir = os.path.join(game_dir, "mods")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = os.path.join(game_dir, "launcher_backups", "mods")
    backup_dir = os.path.join(backup_root, stamp)
    os.makedirs(backup_root, exist_ok=True)
    staging_dir = tempfile.mkdtemp(prefix="mod-update-", dir=backup_root)
    report = {
        "game_dir": os.path.abspath(game_dir),
        "backup_dir": backup_dir if backup else "",
        "updated": [],
        "skipped": [],
        "failed": [],
    }

    def log(message: str) -> None:
        if callable(progress_cb):
            try:
                progress_cb(message)
            except Exception:  # noqa: BLE001 - 进度回调失败不影响更新
                pass

    try:
        for item in items or []:
            name = item.get("file") or item.get("name") or "未知模组"
            if not item.get("update_available") or not item.get("latest_version_info"):
                report["skipped"].append({"name": name, "reason": "没有可更新版本或缺少版本信息"})
                continue
            old_path = item.get("path") or os.path.join(mods_dir, name)
            backup_path = ""
            staged_path = ""
            try:
                if not os.path.isfile(old_path):
                    raise FileNotFoundError(old_path)
                if backup:
                    os.makedirs(backup_dir, exist_ok=True)
                    backup_path = os.path.join(backup_dir, name)
                    shutil.copy2(old_path, backup_path)
                    log(f"已备份 {name} -> {backup_path}")

                version_info = item["latest_version_info"]
                log(f"正在下载 {name} 的兼容版本 {item.get('latest_version') or ''}")
                staged_name = modrinth.download_version_file(version_info, staging_dir, timeout=90)
                staged_path = os.path.join(staging_dir, staged_name)
                if not os.path.isfile(staged_path) or os.path.getsize(staged_path) <= 0:
                    raise ValueError("下载文件为空或不存在")

                primary = _primary_file(version_info)
                expected_sha1 = str((primary.get("hashes") or {}).get("sha1") or "")
                if expected_sha1:
                    actual_sha1 = _sha1_file(staged_path)
                    if actual_sha1 != expected_sha1.lower():
                        raise ValueError("下载文件 SHA-1 校验失败，已保留旧文件")

                new_path = os.path.join(mods_dir, staged_name)
                os.makedirs(mods_dir, exist_ok=True)
                if os.path.abspath(staged_path) == os.path.abspath(old_path):
                    raise ValueError("暂存路径与旧文件路径相同，已中止")

                if os.path.abspath(new_path) == os.path.abspath(old_path):
                    shutil.move(staged_path, old_path)
                else:
                    # 新文件名不同：先备份，再删除旧 jar，最后放入新 jar，避免旧模组残留。
                    os.remove(old_path)
                    try:
                        shutil.move(staged_path, new_path)
                    except Exception:
                        if backup_path and os.path.isfile(backup_path):
                            shutil.copy2(backup_path, old_path)
                        raise
                report["updated"].append({
                    "name": name,
                    "old_path": old_path,
                    "new_path": new_path,
                    "backup_path": backup_path,
                    "old_version": item.get("current_version", ""),
                    "new_version": item.get("latest_version", ""),
                })
                log(f"已更新 {name}：{item.get('current_version') or '未知'} -> {item.get('latest_version')}")
            except Exception as exc:  # noqa: BLE001 - 单项失败保留旧文件并继续
                if backup_path and os.path.isfile(backup_path) and not os.path.isfile(old_path):
                    try:
                        shutil.copy2(backup_path, old_path)
                    except OSError:
                        pass
                report["failed"].append({"name": name, "error": f"{type(exc).__name__}: {exc}", "backup_path": backup_path})
                log(f"更新失败 {name}：{exc}")
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)
    return report


def rollback_mod_update(report: dict) -> dict:
    """按更新报告把备份 jar 恢复回原路径；不删除备份目录。"""
    result = {"restored": [], "failed": []}
    for item in report.get("updated", []):
        old_path = item.get("old_path")
        backup_path = item.get("backup_path")
        new_path = item.get("new_path")
        try:
            if not old_path or not backup_path or not os.path.isfile(backup_path):
                raise FileNotFoundError(backup_path or old_path or "")
            if new_path and os.path.isfile(new_path) and os.path.abspath(new_path) != os.path.abspath(old_path):
                os.remove(new_path)
            shutil.copy2(backup_path, old_path)
            result["restored"].append({"name": item.get("name"), "old_path": old_path})
        except Exception as exc:  # noqa: BLE001
            result["failed"].append({"name": item.get("name"), "error": f"{type(exc).__name__}: {exc}"})
    return result

