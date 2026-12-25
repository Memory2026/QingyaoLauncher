"""版本清单、已安装版本、删除/修复与版本 JSON 读取。

来源（2026-12-21 云端实测，仅证明端点当时可达，不代表用户国内网络一定可达）：
- 官方清单 https://launchermeta.mojang.com/mc/game/version_manifest_v2.json  HTTP 200
- BMCLAPI 清单 https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json
  curl 曾返回 HTTP 200（随后跳转到签名 CDN 临时地址）；同次 urllib 出现一次 DNS 失败，
  因此镜像可用性需用户网络自测。
- 注意：mclib 8.0 的 install_minecraft_version 内部硬编码官方下载域名，
  V1/MVP 的“镜像”只作用于版本列表；完整下载加速（库/资产/runtime 域名改写）属 V2 范围。
"""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime

import requests

OFFICIAL_MANIFEST = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
BMCLAPI_MANIFEST = "https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json"

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(PROJECT_ROOT, "cache")
VERSION_CACHE_PATH = os.path.join(CACHE_DIR, "version_manifest_cache.json")
# 10 分钟内视为新鲜缓存：进入版本页直接使用，不强制联网；超过后先显示缓存再后台静默刷新。
VERSION_CACHE_TTL_SECONDS = 600

TYPE_LABELS = {
    "release": "正式版",
    "snapshot": "预览版",
    "old_beta": "远古版",
    "old_alpha": "远古版",
    "old": "远古版",
    "april_fools": "愚人节版",
    "experimental": "实验版",
    "pending": "待发布",
}

# 版本页筛选栏：all 为聚合项；old 聚合 old_beta/old_alpha/old。
TYPE_FILTER_OPTIONS = [
    ("all", "全部"),
    ("release", "正式版"),
    ("snapshot", "预览版"),
    ("old", "远古版"),
    ("april_fools", "愚人节版"),
]
OLD_TYPE_KEYS = {"old_beta", "old_alpha", "old"}

# 官方 version_manifest_v2.json 没有独立 april_fools 类型；以下 ID 是 2026-12-22
# 从当前官方清单实测存在、并与 Minecraft Wiki/MCReference 愚人节版本史交叉核对的
# Java 版可下载愚人节版本。普通 4 月快照（如 24w14a、23w14a）不在此集合内，避免误分类。
APRIL_FOOLS_VERSION_IDS = frozenset({
    "26w14a",
    "25w14craftmine",
    "24w14potato",
    "23w13a_or_b",
    "22w13oneblockatatime",
    "20w14infinite",
    "3D Shareware v1.34",
    "1.RV-Pre1",
    "15w14a",
})


def is_april_fools_version(version: dict | str | None) -> bool:
    """判断版本是否属于愚人节分区。

    优先尊重清单若未来提供的独立 ``april_fools`` 类型；否则只按已核实的特殊 ID 判定，
    不使用“4 月日期”这种会误伤普通快照的宽松规则。
    """
    if isinstance(version, str):
        vtype, vid = "", version
    elif isinstance(version, dict):
        vtype = str(version.get("type") or "")
        vid = str(version.get("id") or "")
    else:
        return False
    if vtype == "april_fools":
        return True
    return vid in APRIL_FOOLS_VERSION_IDS


def version_group_key(version: dict | str | None) -> str:
    """返回 UI 分组键：release/snapshot/old/april_fools/other。"""
    if isinstance(version, str):
        vtype, vid = "", version
    elif isinstance(version, dict):
        vtype = str(version.get("type") or "")
        vid = str(version.get("id") or "")
    else:
        vtype, vid = "", ""
    if vtype == "release":
        return "release"
    # 愚人节特殊版本单独成组；即使清单类型是 old_*，也不要落入远古版分组。
    if is_april_fools_version({"type": vtype, "id": vid}):
        return "april_fools"
    if vtype in OLD_TYPE_KEYS:
        return "old"
    if vtype == "snapshot":
        return "snapshot"
    return "other"


def _normalize(data: dict) -> list[dict]:
    result = []
    for item in data.get("versions", []) or []:
        result.append(
            {
                "id": item.get("id", ""),
                "type": item.get("type", ""),
                "releaseTime": item.get("releaseTime", ""),
                "url": item.get("url", ""),
            }
        )
    return result


def fetch_version_list(source: str = "official", timeout: int = 25) -> list[dict]:
    url = BMCLAPI_MANIFEST if source == "bmclapi" else OFFICIAL_MANIFEST
    resp = requests.get(
        url,
        timeout=timeout,
        headers={"User-Agent": "mc-offline-launcher/1.0"},
    )
    resp.raise_for_status()
    return _normalize(resp.json())


def fetch_version_list_safe(source: str = "official", timeout: int = 25) -> tuple[list[dict], str, str | None]:
    """按所选源拉取；失败自动回退另一源。返回 (列表, 实际使用源, 错误信息)。

    timeout 透传给 ``fetch_version_list``；GUI 加载链路可传较短超时（如 15s），
    避免网络异常时长时间停留在“正在加载”。
    """
    order = [source] + [s for s in ("official", "bmclapi") if s != source]
    errors: list[str] = []
    for candidate in order:
        try:
            return fetch_version_list(candidate, timeout=timeout), candidate, None
        except Exception as exc:  # noqa: BLE001 - 界面需要展示任意网络错误
            errors.append(f"{candidate}: {type(exc).__name__}: {exc}")
    return [], source, " | ".join(errors)


def filter_versions(versions: list[dict], type_filter: str = "release") -> list[dict]:
    if not type_filter or type_filter == "all":
        return versions
    if type_filter == "old":
        return [
            v for v in versions
            if v.get("type") in OLD_TYPE_KEYS and not is_april_fools_version(v)
        ]
    if type_filter == "april_fools":
        return [v for v in versions if is_april_fools_version(v)]
    if type_filter == "snapshot":
        return [
            v for v in versions
            if v.get("type") == "snapshot" and not is_april_fools_version(v)
        ]
    return [v for v in versions if v.get("type") == type_filter]


def _read_cache_file() -> dict:
    try:
        with open(VERSION_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_cache_file(data: dict) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp_path = VERSION_CACHE_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, VERSION_CACHE_PATH)


def load_version_cache(source: str = "official") -> dict | None:
    """读取指定下载源的版本清单缓存；无缓存或格式损坏时返回 None。"""
    data = _read_cache_file()
    entry = data.get(source)
    if not isinstance(entry, dict):
        return None
    versions = entry.get("versions")
    if not isinstance(versions, list):
        return None
    return {
        "source": source,
        "cached_source": str(entry.get("source") or source),
        "fetched_at": str(entry.get("fetched_at", "")),
        "fetched_ts": float(entry.get("fetched_ts", 0) or 0),
        "versions": versions,
    }


def save_version_cache(source: str, versions: list[dict], fetched_source: str = "") -> dict:
    """原子写入指定源的版本清单缓存，并记录本地时间戳与实际下载源。"""
    data = _read_cache_file()
    now = time.time()
    entry = {
        "source": fetched_source or source,
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "fetched_ts": now,
        "versions": versions,
    }
    data[source] = entry
    _write_cache_file(data)
    return entry


def cache_age_seconds(source: str = "official") -> float | None:
    cache = load_version_cache(source)
    if not cache or not cache.get("fetched_ts"):
        return None
    return max(0.0, time.time() - float(cache["fetched_ts"]))


def is_version_cache_fresh(source: str = "official", ttl: int = VERSION_CACHE_TTL_SECONDS) -> bool:
    age = cache_age_seconds(source)
    return age is not None and age <= ttl


def installed_version_ids(game_dir: str) -> list[str]:
    versions_dir = os.path.join(game_dir, "versions")
    if not os.path.isdir(versions_dir):
        return []
    ids = []
    for name in os.listdir(versions_dir):
        json_path = os.path.join(versions_dir, name, f"{name}.json")
        if os.path.isfile(json_path):
            ids.append(name)
    return sorted(ids, reverse=True)


def is_version_installed(version: str, game_dir: str) -> bool:
    return os.path.isfile(os.path.join(game_dir, "versions", version, f"{version}.json"))


def version_json_path(game_dir: str, version: str) -> str:
    return os.path.join(game_dir, "versions", version, f"{version}.json")


def read_version_json(game_dir: str, version: str) -> dict | None:
    path = version_json_path(game_dir, version)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def delete_version(game_dir: str, version: str) -> None:
    """删除已安装版本目录（仅允许删除 game_dir/versions/<version>，防路径穿越）。"""
    versions_dir = os.path.abspath(os.path.join(game_dir, "versions"))
    target = os.path.abspath(os.path.join(versions_dir, version))
    if os.path.commonpath([versions_dir, target]) != versions_dir:
        raise ValueError("非法版本路径")
    if not os.path.isdir(target):
        raise FileNotFoundError(f"版本目录不存在：{version}")
    shutil.rmtree(target)


def latest_release_id(versions: list[dict]) -> str:
    for v in versions:
        if v.get("type") == "release":
            return v.get("id", "")
    return versions[0]["id"] if versions else ""
