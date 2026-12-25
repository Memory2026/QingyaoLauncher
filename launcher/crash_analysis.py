"""r8.7：崩溃报告 / 日志一键分析。

不做「AI 猜测」，只做**能指着原文说的判断**：

* 找最新 ``crash-reports/crash-*.txt``，没有就找 ``hs_err_pid*.log``，再没有就退回
  ``logs/latest.log`` 的尾巴；
* 每条结论都带上「命中哪一行 + 建议动作」，命不中就说没命中，不编原因；
* 规则表按网上常见崩因整理（Java 版本、内存、模组缺失/重复、驱动、Forge 版本、权限）。
"""
from __future__ import annotations

import glob
import os
import re

#: (正则, 结论, 建议)
RULES: tuple[tuple[str, str, str], ...] = (
    (r"java\.lang\.UnsupportedClassVersionError",
     "Java 版本太低：class 文件版本比当前 Java 新",
     "把 Java 换成更高版本（1.20.5+ 用 Java 21，1.18–1.20.4 用 17），设置页可「自动安装 Java」。"),
    (r"java\.lang\.OutOfMemoryError|GC overhead limit exceeded",
     "内存不够：堆内存被撑爆",
     "把启动内存调低一点反而更稳（32 位 Java 别超 1G），或换 64 位 Java；模组多的话 4–6G 起。"),
    (r"Missing or unsupported mandatory dependencies|requires .* which is missing|Missing mods:",
     "缺前置模组：某个模组依赖的库没装",
     "按提示装上缺失的前置（例如 Fabric API / Sodium），下载页现在会在装模组时自动补前置。"),
    (r"Duplicate mods|duplicate mod|Found a duplicate mod",
     "模组重复：同一个模组装了两份",
     "去 mods 目录删掉重复的那个 jar（常见于 *-1.20.1.jar 和 *-1.20.1 (1).jar）。"),
    (r"Mod file .* is not a valid mod file|Invalid mod file|ZipException",
     "模组文件损坏或不匹配",
     "删掉报错的那个 jar 重新下载；确认加载器类型（Fabric 的包装到 Forge 里会这样）。"),
    (r"java\.lang\.NoSuchMethodError|java\.lang\.NoSuchFieldError|IncompatibleClassChangeError",
     "模组之间有版本冲突（A 调用了 B 里不存在的方法）",
     "把冲突的两个模组升/降到互相兼容的版本，尤其注意 Sodium 与光影前置、Fabric API 版本。"),
    (r"Pixel format not accelerated|Failed to create window|GLFW error|OpenGL",
     "显卡驱动/OpenGL 问题",
     "更新显卡驱动；老显卡把渲染改成兼容模式；远程桌面/虚拟机里常常起不来。"),
    (r"java\.lang\.IllegalAccessError|AccessDeniedException|Permission denied",
     "权限或文件占用问题",
     "别把游戏装在 Program Files；关掉占用文件的杀毒/网盘同步；用管理员运行一次试试。"),
    (r"The game crashed whilst|Failed to start the minecraft server",
     "游戏主线程崩溃（通常是某个模组引发，上面几行有具体类名）",
     "看结论里提到的类名对应哪个模组，先移除它再试。"),
    (r"Could not find or load main class|Unrecognized option|Unsupported option",
     "启动参数与 Java 版本不匹配",
     "检查启动参数里的 --add-opens / -XX 选项，或直接点「版本设置」用默认参数。"),
)

MAX_SCAN_LINES = 4000


def find_latest_log(game_dir: str) -> tuple[str, str]:
    """返回 (文件路径, 类型)；类型 = crash / hs_err / latest。找不到返回 ("", "")。"""
    if not game_dir:
        return "", ""
    patterns = (
        ("crash", os.path.join(game_dir, "crash-reports", "crash-*.txt")),
        ("hs_err", os.path.join(game_dir, "hs_err_pid*.log")),
        ("latest", os.path.join(game_dir, "logs", "latest.log")),
    )
    for kind, pattern in patterns:
        files = glob.glob(pattern)
        if not files:
            continue
        newest = max(files, key=lambda p: os.path.getmtime(p))
        return newest, kind
    return "", ""


def analyze_file(path: str) -> dict:
    """读一个日志文件，返回 {path, kind, findings:[{title, advice, line}], lines}。"""
    if not path or not os.path.isfile(path):
        return {"path": path, "findings": [], "lines": 0}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return {"path": path, "findings": [], "lines": 0}
    lines = text.splitlines()[-MAX_SCAN_LINES:]
    findings: list[dict] = []
    used: set[str] = set()
    for pattern, title, advice in RULES:
        if title in used:
            continue
        regex = re.compile(pattern, re.IGNORECASE)
        for line in lines:
            if regex.search(line):
                findings.append({"title": title, "advice": advice,
                                 "line": line.strip()[:220]})
                used.add(title)
                break
    return {"path": path, "findings": findings, "lines": len(lines)}


def analyze(game_dir: str) -> dict:
    """一键分析：自动挑最新日志（崩溃报告优先），返回结构化结论。"""
    path, kind = find_latest_log(game_dir)
    result = analyze_file(path)
    result["kind"] = kind
    result["game_dir"] = game_dir
    if not path:
        result["message"] = "没找到崩溃报告或日志：crash-reports / hs_err_pid*.log / logs/latest.log 都没有。"
    elif not result["findings"]:
        result["message"] = "没命中已知崩因；把日志末尾 50 行发出来看更准。"
    else:
        result["message"] = f"命中 {len(result['findings'])} 条已知原因。"
    return result


def summary_text(result: dict) -> str:
    """把结论拼成一段能直接贴给用户的中文。"""
    if not result:
        return "没有分析结果。"
    head = result.get("message") or ""
    path = result.get("path") or ""
    lines = result.get("lines") or 0
    parts = [head]
    if path:
        parts.append(f"文件：{path}（扫描 {lines} 行）")
    for index, finding in enumerate(result.get("findings") or [], 1):
        parts.append(f"{index}. {finding['title']}\n   建议：{finding['advice']}\n   依据：{finding['line']}")
    return "\n".join(parts)
