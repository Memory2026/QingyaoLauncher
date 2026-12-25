import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import check as check_mod, diagnostics, disk_utils  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


# mclib 版本读取：模块属性优先，缺失时走 importlib.metadata/未知兜底。
class FakeMclWithVersion:
    __version__ = "9.9.9-test"


class FakeMclWithoutVersion:
    pass


check(check_mod._mclib_version(FakeMclWithVersion()) == "9.9.9-test", "mclib 优先读取模块 __version__")
fallback_version = check_mod._mclib_version(FakeMclWithoutVersion())
check(isinstance(fallback_version, str) and bool(fallback_version), "mclib 无 __version__ 时不抛异常并返回可读版本或未知")

# D 盘不存在时，自检必须给出中文原因和回退目录。
original_is_windows = disk_utils.is_windows
original_preferred = disk_utils.preferred_dedicated_dir
original_status = disk_utils.dedicated_dir_status
original_fallback = disk_utils.fallback_dedicated_dir
original_validate = disk_utils.validate_game_dir
try:
    disk_utils.is_windows = lambda: True
    disk_utils.preferred_dedicated_dir = lambda: r"D:\MC离线启动器\游戏版本"
    disk_utils.dedicated_dir_status = lambda: (
        r"D:\MC离线启动器\游戏版本",
        False,
        "未检测到 D: 盘；将回退到用户目录下的专属文件夹。",
    )
    disk_utils.fallback_dedicated_dir = lambda: r"C:\Users\test\MC离线启动器\游戏版本"
    disk_utils.validate_game_dir = lambda path, create=True: (True, "回退目录预检通过", path)
    directory_text = "\n".join(diagnostics._ui18_directory_lines())
    check("未检测到 D: 盘" in directory_text, "D 盘不可用原因进入自检报告")
    check("安装回退目录" in directory_text, "D 盘不可用时显示回退目录标题")
    check(r"C:\Users\test\MC离线启动器\游戏版本" in directory_text, "D 盘不可用时显示具体回退路径")
finally:
    disk_utils.is_windows = original_is_windows
    disk_utils.preferred_dedicated_dir = original_preferred
    disk_utils.dedicated_dir_status = original_status
    disk_utils.fallback_dedicated_dir = original_fallback
    disk_utils.validate_game_dir = original_validate

# 完整 --check 报告必须包含 UI18 新增诊断段。
report = diagnostics.render_environment_report()
check("【UI18 专属目录 / 素材 / 下载中心 / 资源浏览器】" in report, "自检报告包含 UI18 增强诊断段")
check("默认专属游戏目录" in report, "自检报告显示默认专属游戏目录")
check("NOTICE 素材来源文件：存在" in report, "自检报告确认 NOTICE 素材来源文件存在")
check("官方图标未内置进 zip" in report, "自检报告明确官方图标为运行时缓存而非内置")
check("下载中心模块：可导入" in report, "自检报告确认下载中心模块可导入")
check("阶段分组 5 个" in report, "自检报告确认下载中心五个阶段分组")
check("资源浏览器：7 个分类" in report, "自检报告确认资源浏览器七个分类")
check("UI18 主题：" in report and "bamboo_mist" in report, "自检报告显示 UI18 默认主题与背景预设")
check("Tk 默认字体：" in report, "自检报告采集 Tk 默认字体，便于排查高缩放字体问题")

print()
if FAILURES:
    print(f"UI18.1 自检诊断测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_SELFCHECK_DIAGNOSTICS_ALL_PASSED")
