"""联机：局域网房间发现、一键进服、樱花穿透（SakuraFrp）、第三方联机平台入口。

只用标准库，不引入任何第三方依赖。

设计取舍（r9.5）：
- **局域网**：Minecraft 在游戏里开「对局域网开放」时，会在 UDP 4445 上广播
  ``[ADVERTISER]名字[/ADVERTISER][MOTD]简介[/MOTD][PORT]端口[/PORT]``。我们直接监听
  这个端口，把同一 WiFi 下的世界列出来，点一下就用 ``--server <对方IP> --port <端口>``
  启动游戏直连。这条链路不需要任何账号、服务器，是真正「点了就能进」的部分。
- **樱花穿透**：SakuraFrp 的客户端是 ``frpc``，CLI 用法为 ``frpc -f <访问密钥>:<隧道ID>``
  （以面板给出的启动命令为准，界面里留了「自定义参数」可以覆盖）。
  我们只负责拼命令、起进程、读它打印的日志，不打包 frpc 本体。
- **陶瓦联机 / 其他平台**：第三方平台没有公开 API，这里做成「入口 + 房间码 → 地址」，
  用系统默认浏览器打开平台，房间码可以一键填进直连地址栏。
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

#: Minecraft 局域网广播端口
LAN_PORT = 4445
#: 游戏默认端口
DEFAULT_GAME_PORT = 25565

_TAG_RE = re.compile(r"\[(?P<tag>[A-Z]+)\](?P<value>.*?)\[/[A-Z]+\]", re.S)


@dataclass
class LanRoom:
    """一个扫到的局域网房间。"""

    host: str
    port: int
    name: str = ""
    motd: str = ""
    seen_at: float = field(default_factory=time.time)

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    def title(self) -> str:
        name = self.name or self.motd or "未命名世界"
        motd = f" · {self.motd}" if self.motd and self.motd != name else ""
        return f"{name}{motd}    {self.address}"


def parse_lan_payload(data: bytes) -> dict:
    """解析 Minecraft 局域网广播包。不是广播包就返回空字典。"""
    text = data.decode("utf-8", "replace")
    if "[ADVERTISER]" not in text and "[MOTD]" not in text:
        return {}
    found = {m.group("tag").lower(): m.group("value").strip() for m in _TAG_RE.finditer(text)}
    if "port" not in found:
        return {}
    try:
        port = int(found["port"])
    except (TypeError, ValueError):
        return {}
    return {
        "name": found.get("advertiser", ""),
        "motd": found.get("motd", ""),
        "port": port,
    }


def scan_lan(seconds: float = 3.0, port: int = LAN_PORT) -> list[LanRoom]:
    """监听 ``seconds`` 秒局域网广播，返回扫到的房间（同 IP+端口去重）。"""
    rooms: dict[tuple[str, int], LanRoom] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:  # Windows 上要显式允许端口复用，否则被别的程序占着会抛错
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            pass
        sock.bind(("", port))
        sock.settimeout(0.4)
        deadline = time.time() + max(0.5, seconds)
        while time.time() < deadline:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            info = parse_lan_payload(data)
            if not info:
                continue
            rooms[(addr[0], info["port"])] = LanRoom(
                host=addr[0], port=info["port"], name=info["name"], motd=info["motd"])
    except OSError:
        return []
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return sorted(rooms.values(), key=lambda r: (r.name, r.host))


def local_ip() -> str:
    """本机在局域网里的 IPv4（用来告诉朋友「连我」该填什么）。取不到返回空串。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # 连一个外网地址只为让系统选出口网卡，UDP 不会真的发包
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        try:
            sock.close()
        except OSError:
            pass


def probe_server(host: str, port: int = DEFAULT_GAME_PORT, timeout: float = 1.2) -> bool:
    """TCP 连一下，判断这个地址现在通不通（服务器有没有在听）。"""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def split_address(text: str, default_port: int = DEFAULT_GAME_PORT) -> tuple[str, int]:
    """把 ``1.2.3.4:25565`` / ``mc.example.com`` / ``[::1]:25565`` 拆成 (主机, 端口)。"""
    raw = (text or "").strip()
    raw = raw.replace("minecraft://", "").replace("mc://", "").strip("/")
    if not raw:
        raise ValueError("地址是空的。")
    if raw.startswith("["):
        host, _, rest = raw.partition("]")
        host = host.lstrip("[")
        port = rest.lstrip(":") or str(default_port)
        return host, int(port)
    if raw.count(":") == 1:
        host, _, port = raw.partition(":")
        return host, int(port or default_port)
    if ":" in raw:  # 裸 IPv6，按默认端口
        return raw, default_port
    return raw, default_port


# ---------------------------------------------------------------- 樱花穿透


@dataclass
class FrpProfile:
    """一条樱花穿透配置。"""

    exe: str = ""
    token: str = ""
    tunnel_id: str = ""
    extra_args: str = ""

    def command(self) -> list[str]:
        """拼 frpc 命令。空 token / 隧道 ID 时抛 ValueError，让界面写清缺什么。"""
        exe = self.exe or find_frpc()
        if not exe:
            raise ValueError("没找到 frpc，请先在下面指定 frpc 可执行文件的位置。")
        if not self.token.strip():
            raise ValueError("还没填访问密钥（樱花面板 → 访问密钥）。")
        if not self.tunnel_id.strip():
            raise ValueError("还没填隧道 ID。")
        cmd = [exe, "-f", f"{self.token.strip()}:{self.tunnel_id.strip()}"]
        extra = (self.extra_args or "").strip()
        if extra:
            cmd.extend(extra.split())
        return cmd


#: frpc 常见位置（用户自己下载解压后一般在这几个目录；macOS/Linux 的可执行文件没有 .exe 后缀）
FRPC_HINTS = (
    "frpc.exe", "frpc",
    os.path.join("sakura", "frpc.exe"), os.path.join("sakura", "frpc"),
    os.path.join("SakuraFrp", "frpc.exe"), os.path.join("SakuraFrp", "frpc"),
    os.path.join("SakuraLauncher", "frpc.exe"), os.path.join("SakuraLauncher", "frpc"),
)


def find_frpc() -> str:
    """在 PATH 和几个常见目录里找 frpc，找不到返回空串。"""
    name = "frpc.exe" if sys.platform.startswith("win") else "frpc"
    hit = shutil.which(name) or shutil.which("frpc")
    if hit:
        return hit
    base = os.path.abspath(os.getcwd())
    for hint in FRPC_HINTS:
        path = hint if os.path.isabs(hint) else os.path.join(base, hint)
        if os.path.isfile(path):
            return path
    return ""


def frpc_available() -> tuple[bool, str]:
    """返回 (有没有 frpc, 说明)。说明用于界面如实提示，不假装能连。"""
    path = find_frpc()
    if path:
        return True, f"已找到 frpc：{path}"
    return False, "没找到 frpc。樱花穿透需要你先从面板下载 SakuraFrp 客户端，再在下面指定 frpc 可执行文件的位置。"


class FrpProcess:
    """跑一个 frpc 子进程，把它的输出按行回调出去。"""

    def __init__(self, on_line=None) -> None:
        self.on_line = on_line
        self.proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, profile: FrpProfile) -> list[str]:
        if self.running:
            raise RuntimeError("穿透已经在跑了，先停掉再启动。")
        cmd = profile.command()
        flags = 0
        if sys.platform.startswith("win"):
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=flags,
        )
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        return cmd

    def _pump(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            if self.on_line:
                try:
                    self.on_line(line.rstrip())
                except Exception:  # noqa: BLE001 - 回调出错不能带崩读取线程
                    pass
        if self.on_line:
            try:
                self.on_line("（frpc 已退出）")
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------- 第三方平台


@dataclass
class Platform:
    """一个联机平台的入口。没有公开 API，只能给入口 + 房间码转地址。"""

    key: str
    name: str
    url: str
    note: str


PLATFORMS: tuple[Platform, ...] = (
    Platform("taowa", "陶瓦联机", "https://www.taoworld.cn/", "进去开房间，把房间地址/端口填到下面，回来直接用这里开游戏进服。"),
    Platform("sakura", "樱花联机", "https://www.sakurafrp.com/", "樱花是穿透服务：在面板建隧道并把 25565 指向你的机器，再把节点地址填到下面。"),
    Platform("openfrp", "OpenFrp", "https://www.openfrp.net/", "同样是穿透服务，用法和樱花一样，填节点地址即可。"),
)
