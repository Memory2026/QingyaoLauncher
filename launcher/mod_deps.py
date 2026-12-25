"""r8.7：Mod 前置依赖自动补齐。

口径（按 Modrinth 真实接口来，不猜）：

* 依赖信息只认 **版本级** ``dependencies`` 字段（``/v2/version/<id>`` 里带
  ``dependency_type``）；项目级 ``/project/<id>/dependencies`` 不带依赖类型，
  里面还混着「互斥替代品」，照它装会把 Canvas 装到 Sodium 上，所以不用它。
* 只装 ``dependency_type == "required"``；可选/内嵌/不兼容的一律不动。
* 依赖若锁了 ``version_id`` 就装那个版本，没锁才按当前 MC 版本 + 加载器挑最新兼容版。
* 递归深度限 2 层，已装在目标目录里的跳过（按 jar 里的项目 id 判断）。
"""
from __future__ import annotations

import requests

from . import modrinth

MAX_DEPTH = 2


def fetch_version(version_id: str, base: str = modrinth.DEFAULT_BASE,
                  timeout: int = 25) -> dict:
    resp = requests.get(
        f"{base.rstrip('/')}/v2/version/{version_id}",
        headers=modrinth._headers(),
        proxies=modrinth.PROXIES,
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json() or {}


def required_from_version(version: dict) -> list[dict]:
    """某版本声明的 required 依赖（原始条目）。"""
    rows = (version or {}).get("dependencies") or []
    return [row for row in rows
            if isinstance(row, dict) and str(row.get("dependency_type") or "") == "required"]


def installed_project_ids(target_dir: str) -> set[str]:
    try:
        from . import mod_updates

        return {str(row.get("project_id") or "")
                for row in mod_updates.scan_installed_mods(target_dir)
                if row.get("project_id")}
    except Exception:  # noqa: BLE001
        return set()


def resolve(version: dict, game_version: str | None, loader: str | None,
            target_dir: str, depth: int = 0, seen: set[str] | None = None,
            progress=None) -> list[dict]:
    """算出要补装的前置版本，返回 [{project_id, title, version_id, filename}]（只算不装）。"""
    seen = seen if seen is not None else set()
    if depth >= MAX_DEPTH or not isinstance(version, dict):
        return []
    already = installed_project_ids(target_dir)
    plan: list[dict] = []
    for dep in required_from_version(version):
        project_id = str(dep.get("project_id") or "")
        if not project_id or project_id in seen or project_id in already:
            continue
        seen.add(project_id)
        picked: dict | None = None
        locked_id = str(dep.get("version_id") or "")
        if locked_id:
            try:
                picked = fetch_version(locked_id)
            except Exception:  # noqa: BLE001
                picked = None
        if picked is None:
            try:
                versions = modrinth.list_versions(project_id, game_version=game_version,
                                                  loader=loader)
                picked = modrinth.pick_version(versions, game_version=game_version,
                                               loader=loader)
            except Exception:  # noqa: BLE001
                picked = None
        if not picked:
            continue
        files = picked.get("files") or []
        primary = next((f for f in files if f.get("primary")), files[0] if files else {})
        plan.append({
            "project_id": project_id,
            "title": str(picked.get("name") or project_id),
            "version_id": str(picked.get("id") or ""),
            "filename": str(primary.get("filename") or ""),
        })
        if progress:
            progress(0, 0, f"要先装前置：{plan[-1]['title']}")
        plan.extend(resolve(picked, game_version, loader, target_dir,
                            depth=depth + 1, seen=seen, progress=progress))
    return plan
