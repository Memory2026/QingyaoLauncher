import hashlib
import os
import sys
import zipfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import localfiles, modrinth, resource_drag, world_sources  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def make_zip(path: str, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)


def item_for(path: str) -> dict:
    return resource_drag.resource_import._make_item("mods", path, os.path.basename(path), "file")


# ---------------- 模组：jar / zip / 文件夹 / 目录创建 ----------------
with tempfile.TemporaryDirectory(prefix="ui181-mods-") as td:
    game_dir = os.path.join(td, "game")
    src_jar = os.path.join(td, "example-mod.jar")
    with open(src_jar, "wb") as f:
        f.write(b"PK\x03\x04fake-jar")

    report = resource_drag.install_mod_items([item_for(src_jar)], game_dir)
    target_jar = os.path.join(game_dir, "mods", "example-mod.jar")
    check(os.path.isfile(target_jar), "拖入 .jar 后复制到当前游戏目录 mods")
    check(report["imported"][0]["target"] == target_jar, "jar 导入报告包含完整目标路径")

    # 目标 mods 目录不存在时自动创建。
    game_dir2 = os.path.join(td, "game2")
    report2 = resource_drag.install_mod_items([item_for(src_jar)], game_dir2)
    check(os.path.isdir(os.path.join(game_dir2, "mods")), "目标 mods 目录不存在时自动创建")
    check(os.path.isfile(report2["imported"][0]["target"]), "自动创建目录后 jar 复制成功")

    # 含 jar 的 zip：解压并提取内部 jar，而不是把 zip 原样丢进 mods。
    zip_path = os.path.join(td, "mod-pack.zip")
    make_zip(zip_path, {"mods/inner-mod.jar": b"PK\x03\x04inner", "readme.txt": b"ok"})
    game_dir3 = os.path.join(td, "game3")
    report3 = resource_drag.install_mod_items([item_for(zip_path)], game_dir3)
    extracted = os.path.join(game_dir3, "mods", "inner-mod.jar")
    check(os.path.isfile(extracted), "含 .jar 的 zip 被解压并提取内部 jar")
    check(not os.path.isfile(os.path.join(game_dir3, "mods", "mod-pack.zip")), "模组 zip 本身不原样复制到 mods")
    check(report3["imported"][0]["name"] == "inner-mod.jar", "zip 内 jar 名称进入成功报告")

    # 模组文件夹：扫描顶层 jar 并复制。
    folder = os.path.join(td, "mod-folder")
    os.makedirs(folder)
    folder_jar = os.path.join(folder, "folder-mod.jar")
    with open(folder_jar, "wb") as f:
        f.write(b"PK\x03\x04folder")
    items, routed, unsupported = resource_drag.mod_items_from_paths([folder])
    check(not routed and not unsupported and len(items) == 1, "模组文件夹被识别为模组来源")
    game_dir4 = os.path.join(td, "game4")
    report4 = resource_drag.install_mod_items(items, game_dir4)
    check(os.path.isfile(os.path.join(game_dir4, "mods", "folder-mod.jar")), "模组文件夹内 jar 导入成功")

    # 误命名为 .zip 的模组 jar：按清单标记复制为 .jar。
    fake_jar_zip = os.path.join(td, "fabric-mod.zip")
    make_zip(fake_jar_zip, {"fabric.mod.json": b'{"schemaVersion":1,"id":"fake"}'})
    game_dir5 = os.path.join(td, "game5")
    report5 = resource_drag.install_mod_items([item_for(fake_jar_zip)], game_dir5)
    check(os.path.isfile(os.path.join(game_dir5, "mods", "fabric-mod.jar")), "误命名 zip 的模组 jar 自动改名为 .jar")

    # 非法文件：分类层直接拒绝，不进入复制。
    txt_path = os.path.join(td, "not-mod.txt")
    with open(txt_path, "w") as f:
        f.write("not a mod")
    bad_items, bad_routed, bad_unsupported = resource_drag.mod_items_from_paths([txt_path])
    check(not bad_items and not bad_routed and bad_unsupported == [os.path.abspath(txt_path)], "非法文件返回不支持分类")

    # 坏 zip / 无 jar zip：报告明确失败原因。
    bad_zip = os.path.join(td, "bad.zip")
    with open(bad_zip, "wb") as f:
        f.write(b"not a zip")
    game_dir6 = os.path.join(td, "game6")
    report6 = resource_drag.install_mod_items([item_for(bad_zip)], game_dir6)
    check(len(report6["failed"]) == 1 and "zip" in report6["failed"][0]["error"].lower(), "损坏 zip 返回中文/类型错误到失败报告")

    no_jar_zip = os.path.join(td, "no-jar.zip")
    make_zip(no_jar_zip, {"readme.txt": b"no jar"})
    game_dir7 = os.path.join(td, "game7")
    report7 = resource_drag.install_mod_items([item_for(no_jar_zip)], game_dir7)
    check(len(report7["failed"]) == 1 and "未找到 .jar" in report7["failed"][0]["error"], "无 jar 压缩包给出明确中文失败原因")

    # 重复文件：默认重命名；skip 模式跳过。
    game_dir8 = os.path.join(td, "game8")
    resource_drag.install_mod_items([item_for(src_jar)], game_dir8)
    dup_report = resource_drag.install_mod_items([item_for(src_jar)], game_dir8, conflict="rename")
    check(len(dup_report["imported"]) == 1 and "_imported_" in dup_report["imported"][0]["target"], "重复模组默认重命名，不覆盖原文件")
    skip_report = resource_drag.install_mod_items([item_for(src_jar)], game_dir8, conflict="skip")
    check(len(skip_report["skipped"]) == 1 and not skip_report["imported"], "重复模组 skip 模式跳过")

    # 目标 mods 被普通文件占用：自动创建目录失败并返回明确异常。
    game_dir9 = os.path.join(td, "game9")
    os.makedirs(game_dir9)
    with open(os.path.join(game_dir9, "mods"), "wb") as f:
        f.write(b"blocker")
    try:
        resource_drag.install_mod_items([item_for(src_jar)], game_dir9)
        check(False, "目标 mods 路径被文件占用时应失败")
    except Exception as exc:  # noqa: BLE001
        check("FileExistsError" in type(exc).__name__ or "已存在" in str(exc), "目标不可写/路径冲突返回明确错误")

# 拖放数据解析：中文、空格、Windows 盘符和花括号列表不能被空白切坏。
parsed = resource_drag.parse_drop_data(
    r"{D:\MC 离线启动器\游戏版本\mods\测试 模组.jar} {C:\Users\用户\Desktop\mods.zip}"
)
check(len(parsed) == 2, "拖入多个带空格路径时解析为两个路径")
check(parsed[0] == r"D:\MC 离线启动器\游戏版本\mods\测试 模组.jar", "中文/空格/盘符路径原样保留")
check(parsed[1] == r"C:\Users\用户\Desktop\mods.zip", "第二个花括号路径原样保留")
check(resource_drag.parse_drop_data("") == [], "空拖放数据返回空列表")


# ---------------- 在线模组安装：mock HTTP 写入正确目录 ----------------
class FakeHTTPResponse:
    def __init__(self, payload=None, content=b""):
        self.payload = payload
        self.content = content
        self.status_code = 200

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size: int = 1024 * 256):
        yield self.content


original_get = modrinth.requests.get
try:
    def fake_get(url: str, **kwargs):
        if "/version" in url:
            return FakeHTTPResponse(payload=[{
                "id": "fake-version",
                "version_number": "1.0.0",
                "game_versions": ["1.21.1"],
                "loaders": ["fabric"],
                "files": [{
                    "primary": True,
                    "filename": "fake-mod.jar",
                    "url": "https://modrinth.test/files/fake-mod.jar",
                }],
            }])
        if url.endswith("fake-mod.jar"):
            return FakeHTTPResponse(content=b"PK\x03\x04fake-mod-bytes")
        raise AssertionError(f"unexpected URL: {url}")

    modrinth.requests.get = fake_get
    with tempfile.TemporaryDirectory(prefix="ui181-online-mod-") as td:
        target_dir = os.path.join(td, "mods")
        filename, version = modrinth.install_mod(
            "test-project", target_dir, game_version="1.21.1", loader="fabric",
            base="https://modrinth.test", timeout=5,
        )
        check(filename == "fake-mod.jar" and version == "1.0.0", "mock HTTP 在线安装返回文件名与版本")
        check(os.path.isfile(os.path.join(target_dir, "fake-mod.jar")), "mock HTTP 下载文件写入目标 mods 目录")
finally:
    modrinth.requests.get = original_get

# 在线安装兼容性校验：API 回退到不匹配版本时不能静默写入。
original_get = modrinth.requests.get
try:
    def fake_get_mismatch(url: str, **kwargs):
        if "/version" in url:
            return FakeHTTPResponse(payload=[{
                "id": "mismatch-version",
                "version_number": "9.9.9",
                "game_versions": ["1.21.1"],
                "loaders": ["fabric"],
                "files": [{"primary": True, "filename": "mismatch.jar", "url": "https://modrinth.test/x.jar"}],
            }])
        raise AssertionError(f"不应下载不兼容文件：{url}")

    modrinth.requests.get = fake_get_mismatch
    with tempfile.TemporaryDirectory(prefix="ui181-mod-mismatch-") as td:
        try:
            modrinth.install_mod(
                "test-project", os.path.join(td, "mods"),
                game_version="1.20.1", loader="fabric",
                base="https://modrinth.test", timeout=5,
            )
            check(False, "MC 版本不匹配时应拒绝安装")
        except ValueError as exc:
            check("不支持 MC" in str(exc), "不兼容 MC 版本返回明确中文错误")
        check(not os.path.exists(os.path.join(td, "mods", "mismatch.jar")), "不兼容文件不写入 mods")
finally:
    modrinth.requests.get = original_get

# 在线下载 SHA1 校验：匹配时写入，不匹配时拒绝并清理临时文件。
original_get = modrinth.requests.get
try:
    good_content = b"PK\x03\x04sha1-good"
    good_sha1 = hashlib.sha1(good_content).hexdigest()

    def fake_get_sha1(url: str, **kwargs):
        if url.endswith("good.jar"):
            return FakeHTTPResponse(content=good_content)
        if url.endswith("bad.jar"):
            return FakeHTTPResponse(content=b"PK\x03\x04sha1-bad")
        raise AssertionError(f"unexpected URL: {url}")

    modrinth.requests.get = fake_get_sha1
    with tempfile.TemporaryDirectory(prefix="ui181-sha1-") as td:
        target_dir = os.path.join(td, "mods")
        good_version = {
            "id": "sha-good",
            "files": [{
                "primary": True,
                "filename": "good.jar",
                "url": "https://modrinth.test/good.jar",
                "hashes": {"sha1": good_sha1},
            }],
        }
        downloaded = modrinth.download_version_file(good_version, target_dir)
        check(os.path.isfile(downloaded), "SHA1 匹配的在线模组写入 mods")
        with open(downloaded, "rb") as f:
            check(f.read() == good_content, "SHA1 匹配文件内容完整写入")

        bad_version = {
            "id": "sha-bad",
            "files": [{
                "primary": True,
                "filename": "bad.jar",
                "url": "https://modrinth.test/bad.jar",
                "hashes": {"sha1": "0" * 40},
            }],
        }
        try:
            modrinth.download_version_file(bad_version, target_dir)
            check(False, "SHA1 不匹配时应拒绝写入")
        except ValueError as exc:
            check("SHA1" in str(exc), "SHA1 不匹配返回明确中文错误")
        check(not os.path.exists(os.path.join(target_dir, "bad.jar")), "SHA1 失败后不留下正式模组文件")
        check(not os.path.exists(os.path.join(target_dir, "bad.jar.part")), "SHA1 失败后清理 .part 临时文件")
finally:
    modrinth.requests.get = original_get


# ---------------- 地图世界 zip 导入 ----------------
with tempfile.TemporaryDirectory(prefix="ui181-world-") as td:
    saves_dir = os.path.join(td, "saves")
    world_zip = os.path.join(td, "MyWorld.zip")
    make_zip(world_zip, {
        "MyWorld/level.dat": b"fake-level",
        "MyWorld/region/r.0.0.mca": b"fake-region",
    })
    result = localfiles.import_world_zip(world_zip, saves_dir)
    check(os.path.isfile(os.path.join(result["target_dir"], "level.dat")), "世界 zip 导入后目标目录含 level.dat")
    check(result["world_name"] == "MyWorld", "世界文件夹名来自 level.dat 所在目录")
    check(os.path.isfile(os.path.join(result["target_dir"], "region", "r.0.0.mca")), "世界子目录文件完整复制")

    # 重复世界默认重命名，不覆盖。
    result2 = localfiles.import_world_zip(world_zip, saves_dir)
    check(result2["target_dir"] != result["target_dir"] and "_imported_" in result2["target_dir"], "重复世界导入自动重命名")

    # 缺少 level.dat 明确失败。
    bad_world = os.path.join(td, "not-world.zip")
    make_zip(bad_world, {"readme.txt": b"no level.dat"})
    try:
        localfiles.import_world_zip(bad_world, saves_dir)
        check(False, "缺少 level.dat 的 zip 应拒绝导入")
    except ValueError as exc:
        check("level.dat" in str(exc), "非世界 zip 返回中文原因")

    # 路径穿越被安全解压拒绝。
    evil_zip = os.path.join(td, "evil.zip")
    make_zip(evil_zip, {"../../evil.txt": b"evil", "World/level.dat": b"x"})
    try:
        localfiles.import_world_zip(evil_zip, saves_dir)
        check(False, "含 ../ 路径穿越的世界 zip 应拒绝")
    except ValueError as exc:
        check("非法路径" in str(exc), "路径穿越 zip 返回安全错误")

# 地图来源（r4）：内置精选索引可搜索/分页；动态公开源在未验证前诚实禁用，不伪造结果。
sources = world_sources.available_sources()
by_id = {s["id"]: s for s in sources}
check(by_id.get("curated", {}).get("enabled") is True, "内置精选地图索引启用（离线兜底）")
check(all(by_id[i]["enabled"] is False for i in ("modrinth", "planetminecraft", "curseforge")),
      "Modrinth / Planet Minecraft / CurseForge 动态源在未验证前均标记为未启用")
check("world" in by_id["modrinth"]["status"], "Modrinth 无独立 world 项目类型的事实进入来源状态")
hits, total = world_sources.search_worlds("map")
check(isinstance(hits, list) and isinstance(total, int), "精选索引搜索返回 (hits, total) 元组，空索引不抛异常")

# 可插拔动态适配器：单个源抛错/不可用应被捕获，不拖垮精选列表。
def _bad_adapter(*args, **kwargs):
    raise world_sources.WorldSourceUnavailable("no verified api")

world_sources.DYNAMIC_ADAPTERS.append(_bad_adapter)
try:
    hits2, total2 = world_sources.search_worlds("map")
    check(isinstance(hits2, list) and isinstance(total2, int), "单个动态源不可用/抛错时被捕获，精选列表仍可返回")
finally:
    world_sources.DYNAMIC_ADAPTERS.remove(_bad_adapter)
check("精选" in world_sources.source_summary(), "地图来源说明标注内置精选索引与受限动态源")


print()
if FAILURES:
    print(f"UI18.1 模组/地图/来源测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_MOD_WORLD_SOURCES_ALL_PASSED")
