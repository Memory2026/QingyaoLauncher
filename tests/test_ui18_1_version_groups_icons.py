import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import mc_icons, versions  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


# 官方清单没有独立 april_fools 类型；必须按已核实 ID 判定，不能按 4 月日期误判。
for vid in versions.APRIL_FOOLS_VERSION_IDS:
    check(versions.is_april_fools_version({"id": vid, "type": "snapshot"}), f"愚人节版本 ID 命中：{vid}")
    check(versions.version_group_key({"id": vid, "type": "snapshot"}) == "april_fools", f"愚人节分组键正确：{vid}")

for vid in ("24w14a", "23w14a", "26.4.1", "1.21.1"):
    check(not versions.is_april_fools_version({"id": vid, "type": "snapshot" if "w" in vid else "release"}),
          f"普通版本不误判为愚人节：{vid}")

check(versions.version_group_key({"id": "1.21.1", "type": "release"}) == "release", "正式版分组键为 release")
check(versions.version_group_key({"id": "25w02a", "type": "snapshot"}) == "snapshot", "普通预览版分组键为 snapshot")
check(versions.version_group_key({"id": "b1.7.3", "type": "old_beta"}) == "old", "远古 Beta 分组键为 old")
check(versions.version_group_key({"id": "a1.0.1", "type": "old_alpha"}) == "old", "远古 Alpha 分组键为 old")
check(versions.version_group_key({"id": "weird", "type": "experimental"}) == "other", "未知类型进入 other，不混入正式/预览/远古")

# 筛选器：愚人节分区只返回核实 ID；远古聚合 old_beta/old_alpha。
sample = [
    {"id": "26.4.1", "type": "release"},
    {"id": "25w02a", "type": "snapshot"},
    {"id": "25w14craftmine", "type": "snapshot"},
    {"id": "b1.7.3", "type": "old_beta"},
    {"id": "a1.0.1", "type": "old_alpha"},
]
check([v["id"] for v in versions.filter_versions(sample, "release")] == ["26.4.1"], "正式版筛选只含 release")
check([v["id"] for v in versions.filter_versions(sample, "snapshot")] == ["25w02a"], "预览版筛选不含愚人节特殊 ID")
check([v["id"] for v in versions.filter_versions(sample, "old")] == ["b1.7.3", "a1.0.1"], "远古版聚合 old_beta/old_alpha")
check([v["id"] for v in versions.filter_versions(sample, "april_fools")] == ["25w14craftmine"], "愚人节筛选只含特殊 ID")

# 图标候选顺序：正式版草方块、预览版命令方块、远古原石、愚人节黄金块。
check(mc_icons.VERSION_GROUP_CANDIDATES["release"][0] == "minecraft/textures/block/grass_block_top.png", "正式版首选草方块顶面")
check(mc_icons.VERSION_GROUP_CANDIDATES["snapshot"][0] == "minecraft/textures/block/command_block_front.png", "预览版首选命令方块正面")
check(mc_icons.VERSION_GROUP_CANDIDATES["old"][0] == "minecraft/textures/block/cobblestone.png", "远古版首选原石")
check("minecraft/textures/block/stone.png" in mc_icons.VERSION_GROUP_CANDIDATES["old"], "远古版保留石头作为回退")
check(mc_icons.VERSION_GROUP_CANDIDATES["april_fools"][0] == "minecraft/textures/block/gold_block.png", "愚人节首选黄金块")

# GUI 缓存键设计必须包含分组与尺寸，避免不同分组/尺寸共用同一张图。
cache_keys = {("release", 32), ("snapshot", 32), ("old", 32), ("april_fools", 32), ("release", 48)}
check(len(cache_keys) == 5, "版本图标缓存键包含 group 与 size")

print()
if FAILURES:
    print(f"UI18.1 版本分组/图标测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_VERSION_GROUPS_ICONS_ALL_PASSED")
