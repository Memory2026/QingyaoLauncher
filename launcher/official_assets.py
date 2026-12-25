"""运行时从 Mojang 官方资源按需取单个贴图，缓存到本地。

设计边界（与 NOTICE_素材来源_UI18.md 保持一致）：
- 不把 Mojang 官方贴图打包进交付 zip；只在用户机器上运行时下载并缓存。
- 只读取官方 launchermeta / piston-data 地址；不访问第三方启动器目录或专有图标。
- 取贴图使用 HTTP Range 分段读取官方 client.jar 的 zip 中央目录，只拉取目标条目，
  不整包下载几十 MB 的客户端 jar。
- 任何网络/解析失败只抛异常，由界面回退到自研占位，不阻塞启动。

调用关系：``loader_icons``（原版卡片图标）-> ``fetch_block_texture``。
"""
from __future__ import annotations

import hashlib
import os
import struct
import zlib

from .mc_icons import official_icon_cache_dir

USER_AGENT = "mc-offline-launcher/1.1"
OFFICIAL_MANIFEST = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"

# 官方 client.jar 内贴图条目前缀。
BLOCK_ENTRY_TEMPLATE = "assets/minecraft/textures/block/{name}.png"

EOCD_SIG = b"PK\x05\x06"
ZIP64_LOCATOR_SIG = b"PK\x06\x07"
ZIP64_EOCD_SIG = b"PK\x06\x06"
CD_HEADER_SIG = b"PK\x01\x02"
LOCAL_HEADER_SIG = b"PK\x03\x04"

TAIL_BYTES = 66000          # EOCD 至少在这段尾部内
CD_CHUNK_BYTES = 256 * 1024  # 中央目录分段扫描块
MAX_CD_BYTES = 16 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# 记录本次进程内已尝试过的贴图，避免界面反复重绘时反复发请求。
_ATTEMPTED: set[str] = set()
_FAILED: set[str] = set()


def reset_runtime_state() -> None:
    """测试/重试用：清空本次进程内的下载尝试记录。"""
    _ATTEMPTED.clear()
    _FAILED.clear()


def block_cache_path(name: str, cache_dir: str | None = None, source_key: str = "") -> str:
    """单张贴图的缓存路径；按贴图名 + 来源分区，避免 dirt/stone 或不同来源串图。"""
    directory = cache_dir or official_icon_cache_dir()
    digest = hashlib.sha256(f"{source_key or OFFICIAL_MANIFEST}|block|{name}".encode("utf-8")).hexdigest()
    return os.path.join(directory, f"block_{name}_{digest[:12]}.png")


def _requests():
    import requests

    return requests


def _range_get(url: str, start: int, end: int, timeout: int = 45, retries: int = 1) -> bytes:
    """读取 [start, end] 闭区间字节；服务端忽略 Range 时按切片兜底。

    官方资源节点偶发 TLS 握手/读超时，这里做一次轻量重试。
    """
    if start < 0 or end < start:
        raise ValueError(f"非法的字节区间：{start}-{end}")
    last_error: Exception | None = None
    for _attempt in range(retries + 1):
        try:
            resp = _requests().get(
                url,
                headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT},
                timeout=timeout,
            )
            status = int(getattr(resp, "status_code", 0) or 0)
            if status == 206:
                data = resp.content or b""
                expected = end - start + 1
                if len(data) != expected:
                    raise ValueError(f"分段响应长度不符：期望 {expected}，实际 {len(data)}")
                return data
            if status == 200:
                # 部分 CDN/代理不支持 Range，退回整包切片；仍只保留需要的一段。
                return (resp.content or b"")[start:end + 1]
            raise ValueError(f"分段下载失败：HTTP {status}")
        except Exception as exc:  # noqa: BLE001 - 网络抖动时重试一次
            last_error = exc
            continue
    raise last_error  # type: ignore[misc]


def remote_file_size(url: str, timeout: int = 30) -> int:
    """取远端文件总字节数；优先 HEAD，失败时用 Range 探测。"""
    try:
        resp = _requests().head(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        length = int((getattr(resp, "headers", {}) or {}).get("content-length") or 0)
        if length > 0:
            return length
    except Exception:  # noqa: BLE001 - HEAD 不被支持时继续用 Range 探测
        pass
    resp = _requests().get(
        url, headers={"Range": "bytes=0-0", "User-Agent": USER_AGENT}, timeout=timeout
    )
    content_range = str((getattr(resp, "headers", {}) or {}).get("content-range") or "")
    if "/" in content_range:
        total = content_range.rsplit("/", 1)[-1].strip()
        if total.isdigit():
            return int(total)
    length = int((getattr(resp, "headers", {}) or {}).get("content-length") or 0)
    if length > 0:
        return length
    raise ValueError("无法确定官方文件大小")


def _parse_zip_meta(url: str, size: int, timeout: int) -> tuple[int, int]:
    """返回 (中央目录起始偏移, 中央目录字节数)，支持 Zip64。"""
    tail_len = min(size, TAIL_BYTES)
    tail = _range_get(url, size - tail_len, size - 1, timeout)
    idx = tail.rfind(EOCD_SIG)
    if idx < 0 or idx + 22 > len(tail):
        raise ValueError("未找到 zip 中央目录结尾记录")
    (_sig, _disk, _cd_disk, _n_disk, _n_total, cd_size, cd_offset, _clen) = struct.unpack_from(
        "<4sHHHHIIH", tail, idx
    )
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
        loc_idx = tail.rfind(ZIP64_LOCATOR_SIG)
        if loc_idx < 0:
            raise ValueError("zip64 定位记录缺失")
        z64_offset = struct.unpack_from("<Q", tail, loc_idx + 8)[0]
        record = _range_get(url, z64_offset, z64_offset + 55, timeout)
        if not record.startswith(ZIP64_EOCD_SIG) or len(record) < 56:
            raise ValueError("zip64 结尾记录无效")
        cd_size, cd_offset = struct.unpack_from("<QQ", record, 40)
    if cd_size <= 0 or cd_offset <= 0:
        raise ValueError("zip 中央目录信息无效")
    if cd_size > MAX_CD_BYTES:
        raise ValueError(f"中央目录过大（{cd_size} 字节），放弃分段读取")
    return int(cd_offset), int(cd_size)


def find_remote_zip_entry(url: str, entry_name: str, timeout: int = 45) -> dict:
    """分段扫描官方 jar 中央目录，定位单个条目；返回 method/csize/usize/offset。"""
    size = remote_file_size(url, timeout)
    cd_offset, cd_size = _parse_zip_meta(url, size, timeout)
    target = entry_name.replace("\\", "/")

    buffer = b""
    pos = 0
    previous_name = ""
    sorted_mode = True
    while pos < cd_size:
        chunk_end = min(cd_offset + cd_size - 1, cd_offset + pos + CD_CHUNK_BYTES - 1)
        buffer += _range_get(url, cd_offset + pos, chunk_end, timeout)
        pos = chunk_end - cd_offset + 1

        cursor = 0
        while True:
            if len(buffer) - cursor < 46:
                buffer = buffer[cursor:]
                break
            if buffer[cursor:cursor + 4] != CD_HEADER_SIG:
                raise ValueError("中央目录条目签名异常")
            (
                _made, _need, _flag, method, _t, _d, crc, csize, usize,
                nlen, elen, clen, _disk_no, _iattr, _eattr, offset,
            ) = struct.unpack_from("<HHHHHHIIIHHHHHII", buffer, cursor + 4)
            total_len = 46 + nlen + elen + clen
            if len(buffer) - cursor < total_len:
                buffer = buffer[cursor:]
                break
            name = buffer[cursor + 46:cursor + 46 + nlen].decode("utf-8", "replace")
            if name == target:
                return {
                    "name": name,
                    "method": int(method),
                    "csize": int(csize),
                    "usize": int(usize),
                    "offset": int(offset),
                    "crc": int(crc),
                }
            if name < previous_name:
                # 条目非字典序时不能提前退出，继续读完整目录。
                sorted_mode = False
            elif sorted_mode and name > target:
                raise FileNotFoundError(f"官方 jar 中不存在条目：{entry_name}")
            previous_name = name
            cursor += total_len
        if sorted_mode and previous_name > target:
            raise FileNotFoundError(f"官方 jar 中不存在条目：{entry_name}")
    raise FileNotFoundError(f"官方 jar 中不存在条目：{entry_name}")


def read_remote_zip_entry(url: str, entry_name: str, timeout: int = 45) -> bytes:
    """只读取官方 jar 内单个条目并解压，带 CRC 校验。"""
    entry = find_remote_zip_entry(url, entry_name, timeout)
    size = remote_file_size(url, timeout)
    head_end = min(size - 1, entry["offset"] + 30 + 2048 - 1)
    head = _range_get(url, entry["offset"], head_end, timeout)
    if len(head) < 30 or not head.startswith(LOCAL_HEADER_SIG):
        raise ValueError("本地条目头无效")
    method, _t, _d, _crc, _csize, _usize, nlen, elen = struct.unpack_from("<HHHIIIHH", head, 8)
    header_len = 30 + int(nlen) + int(elen)
    if header_len > len(head):
        head = _range_get(url, entry["offset"], entry["offset"] + header_len - 1, timeout)
    data_start = entry["offset"] + header_len
    compressed_size = int(entry["csize"])
    if compressed_size <= 0:
        raise ValueError("条目压缩长度为 0")
    payload = _range_get(url, data_start, data_start + compressed_size - 1, timeout)

    if int(entry["method"]) == 0:
        data = payload
    elif int(entry["method"]) == 8:
        data = zlib.decompress(payload, -15)
    else:
        raise ValueError(f"不支持的压缩方式：{entry['method']}")
    if int(entry["crc"]) and (zlib.crc32(data) & 0xFFFFFFFF) != int(entry["crc"]):
        raise ValueError("条目 CRC 校验失败")
    return data


def fetch_block_texture(
    name: str = "dirt",
    version_id: str = "",
    cache_dir: str | None = None,
    timeout: int = 45,
) -> str:
    """下载单张官方方块贴图到本地缓存，返回缓存路径。

    ``version_id`` 为空时使用官方清单里的最新正式版。已缓存则不发网络请求。
    """
    name = str(name or "dirt").strip().lower()
    target = block_cache_path(name, cache_dir)
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return target

    requests = _requests()
    manifest = requests.get(
        OFFICIAL_MANIFEST, headers={"User-Agent": USER_AGENT}, timeout=timeout
    ).json()
    versions = manifest.get("versions") or []
    vid = version_id or str((manifest.get("latest") or {}).get("release") or "")
    entry = next((v for v in versions if v.get("id") == vid), None)
    if entry is None:
        raise FileNotFoundError(f"官方版本清单中找不到版本：{vid}")
    version_json = requests.get(
        entry["url"], headers={"User-Agent": USER_AGENT}, timeout=timeout
    ).json()
    client = (version_json.get("downloads") or {}).get("client") or {}
    client_url = str(client.get("url") or "")
    if not client_url:
        raise ValueError(f"版本 {vid} 没有 client.jar 下载地址")

    data = read_remote_zip_entry(
        client_url, BLOCK_ENTRY_TEMPLATE.format(name=name), timeout=timeout
    )
    if not data.startswith(PNG_MAGIC):
        raise ValueError("官方贴图不是有效 PNG")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, target)
    return target


def cached_block_texture(name: str, cache_dir: str | None = None) -> str:
    """返回已缓存的贴图路径；没有缓存返回空字符串。"""
    path = block_cache_path(name, cache_dir)
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    return ""


def ensure_block_texture_cached(
    names: tuple[str, ...] | list[str] = ("dirt", "stone"),
    cache_dir: str | None = None,
    timeout: int = 45,
    force: bool = False,
) -> str:
    """按顺序尝试缓存贴图，返回第一个成功的路径；全部失败抛异常。

    同一进程内失败过的贴图默认不再重试，避免界面重绘时反复联网。
    """
    last_error: Exception | None = None
    for name in names:
        key = f"{name}|{cache_dir or ''}"
        cached = cached_block_texture(name, cache_dir)
        if cached:
            return cached
        if not force and key in _FAILED:
            continue
        if not force and key in _ATTEMPTED:
            continue
        _ATTEMPTED.add(key)
        try:
            return fetch_block_texture(name, cache_dir=cache_dir, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 逐张尝试，最后统一抛出
            _FAILED.add(key)
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    raise FileNotFoundError("官方贴图缓存不可用")
