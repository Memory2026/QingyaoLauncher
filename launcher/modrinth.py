"""Modrinth 公开 API 封装：模组/资源包/数据包搜索、版本匹配与下载。

依据 Modrinth 官方 API 文档（2026-12 核对，端点以官方文档为准）：
- GET https://api.modrinth.com/v2/search?query=...&facets=...
- GET https://api.modrinth.com/v2/project/{id}/version?game_versions=[...]&loaders=[...]
- 版本文件 downloads[0].url / filename / hashes.sha1
Modrinth 要求请求带 User-Agent；本模块已设置。
注意：
- 这是公开 API，无需密钥；但有速率限制，请勿高频刷接口。
- CurseForge 下载需要 API Key，本版不实现，仅在 localfiles.py 解析 manifest 元数据。
- 下载的模组必须与 MC 版本、加载器（Fabric/Forge/Quilt/NeoForge）匹配，否则游戏可能崩溃。
"""
from __future__ import annotations

import hashlib
import os
import requests

DEFAULT_BASE = "https://api.modrinth.com"

#: 运行时 HTTP 代理（由设置页写入；None/空 dict 表示直连）
PROXIES: dict[str, str] | None = None


def set_proxy_from_cfg(cfg: dict | None) -> str:
    """从配置读 ``download.proxy`` 并生效；返回实际使用的代理串（空串＝直连）。"""
    global PROXIES
    raw = str(((cfg or {}).get("download") or {}).get("proxy") or "").strip()
    if not raw:
        PROXIES = None
        return ""
    PROXIES = {"http": raw, "https": raw}
    return raw
USER_AGENT = "mc-offline-launcher/1.0 (local offline launcher; contact: local-user)"


def _headers() -> dict:
    return {"User-Agent": USER_AGENT, "Accept": "application/json"}


def search_projects(
    query: str,
    project_type: str = "mod",
    game_version: str | None = None,
    loader: str | None = None,
    limit: int = 20,
    base: str = DEFAULT_BASE,
    timeout: int = 25,
) -> list[dict]:
    """搜索项目。project_type: mod / resourcepack / datapack / shader（以 Modrinth 实际支持为准）。"""
    facets: list[list[str]] = [[f"project_type:{project_type}"]]
    if game_version:
        facets.append([f"versions:{game_version}"])
    if loader:
        # Modrinth 把加载器放在 categories facet
        facets.append([f"categories:{loader}"])
    params = {
        "query": query or "",
        "facets": __import__("json").dumps(facets, ensure_ascii=False),
        "limit": limit,
    }
    resp = requests.get(f"{base.rstrip('/')}/v2/search", params=params, headers=_headers(),
                        timeout=timeout, proxies=PROXIES)
    resp.raise_for_status()
    data = resp.json()
    return data.get("hits", []) or []


def list_versions(
    project_id: str,
    game_version: str | None = None,
    loader: str | None = None,
    base: str = DEFAULT_BASE,
    timeout: int = 25,
) -> list[dict]:
    params: dict = {}
    if game_version:
        params["game_versions"] = [game_version]
    if loader:
        params["loaders"] = [loader]
    resp = requests.get(
        f"{base.rstrip('/')}/v2/project/{project_id}/version",
        proxies=PROXIES,
        params=params,
        headers=_headers(),
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json() or []


def pick_version(versions: list[dict], game_version: str | None = None, loader: str | None = None) -> dict | None:
    """从版本列表中挑一个最匹配的：优先同时匹配游戏版本与加载器，否则取第一个。"""
    if not versions:
        return None
    if game_version and loader:
        for v in versions:
            if game_version in (v.get("game_versions") or []) and loader in (v.get("loaders") or []):
                return v
    if game_version:
        for v in versions:
            if game_version in (v.get("game_versions") or []):
                return v
    if loader:
        for v in versions:
            if loader in (v.get("loaders") or []):
                return v
    return versions[0]


def download_version_file(version_info: dict, target_dir: str, timeout: int = 60) -> str:
    """下载版本的主文件到 target_dir，返回本地路径。"""
    files = version_info.get("files") or []
    if not files:
        raise ValueError("该版本没有可下载文件")
    primary = next((f for f in files if f.get("primary")), files[0])
    url = primary.get("url")
    filename = primary.get("filename") or f"{version_info.get('id', 'mod')}.jar"
    if not url:
        raise ValueError("下载文件缺少 URL")
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, filename)
    tmp = target + ".part"
    expected_sha1 = ((primary.get("hashes") or {}).get("sha1") or "").lower()
    try:
        with requests.get(url, headers=_headers(), stream=True, timeout=timeout,
                          proxies=PROXIES) as resp:
            resp.raise_for_status()
            digest = hashlib.sha1()
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        f.write(chunk)
                        digest.update(chunk)
        if expected_sha1 and digest.hexdigest().lower() != expected_sha1:
            raise ValueError("下载文件 SHA1 校验失败，已拒绝写入 mods 目录")
        os.replace(tmp, target)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
    return target


def install_mod(
    project_id: str,
    target_dir: str,
    game_version: str | None = None,
    loader: str | None = None,
    base: str = DEFAULT_BASE,
    timeout: int = 25,
) -> tuple[str, str]:
    """一站式：查版本 -> 选匹配 -> 下载到 mods 目录。返回 (文件名, 版本号)。"""
    versions = list_versions(project_id, game_version=game_version, loader=loader, base=base, timeout=timeout)
    chosen = pick_version(versions, game_version, loader)
    if chosen is None:
        raise ValueError("没有找到可用版本（可能该模组不支持所选 MC 版本/加载器）")
    # 即使 API 过滤或 pick_version 发生回退，也不能把明显不兼容的文件静默写入 mods。
    chosen_game_versions = chosen.get("game_versions") or []
    chosen_loaders = chosen.get("loaders") or []
    if game_version and game_version not in chosen_game_versions:
        raise ValueError(f"选中的文件不支持 MC {game_version}；请更换 MC 版本或模组版本")
    if loader and loader not in chosen_loaders:
        raise ValueError(f"选中的文件不支持 {loader}；请更换加载器或模组版本")
    path = download_version_file(chosen, target_dir, timeout=max(timeout, 60))
    return os.path.basename(path), chosen.get("version_number", "")
