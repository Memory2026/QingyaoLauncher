# 下载中心镐子图标来源与许可留痕（r5）

## 结论

r5 起，底栏「下载中心」入口前的镐子图标使用 **Mojang 官方 Minecraft 钻石镐（Diamond Pickaxe）** 贴图，
不再使用 `tools/make_pickaxe.py` 程序化绘制的灰阶近似镐，也不使用 emoji / 字体字形替代。

- 官方源素材名：`diamond_pickaxe.png`
- 官方源尺寸 / 模式：16×16，`P` 模式（4-bit 调色板 + tRNS 透明，jar 原始像素格式；`unzip -p` 原样提取，与 jar 内条目**字节一致**，未改色、未重绘、未拉伸）。活动多尺寸图为 RGBA（NEAREST 放大）。
- 提取后源文件 SHA-256：`dfec8e1467b335133521a42c8fde0f124ba7b5c45c0a84fba789736df4f92325`（与 `unzip -p client.jar assets/minecraft/textures/item/diamond_pickaxe.png` 输出一致）
- 包内保留的原始源图：`assets/logo/official/diamond_pickaxe_16.png`（16×16，jar 条目原样复制）
- 活动图标：`assets/logo/pickaxe.png`（64×64，由官方源 NEAREST 放大）以及
  `assets/logo/pickaxe_16.png / pickaxe_20.png / pickaxe_22.png / pickaxe_24.png / pickaxe_32.png / pickaxe_48.png / pickaxe_64.png`
  （均由同一官方 16×16 源图 NEAREST 放大，保持像素硬边，未改色）。

## 获取方式与来源 URL（2026-12-23，云主机无密钥公开下载）

1. Mojang 版本清单（公开）：
   `https://piston-meta.mojang.com/mc/game/version_manifest_v2.json`
   - HTTP 200；`latest.release = 26.4.1`，`versions` 共 936 条（与真机“版本清单已更新：936 条”一致）。
2. 26.4.1 版本 JSON（公开）：
   `https://piston-meta.mojang.com/v1/packages/2e78ccd27d8b41f8450ba452a9d47689ee544578/26.4.1.json`
3. 客户端 jar（公开下载，`downloads.client`）：
   `https://piston-data.mojang.com/v1/objects/c51ee711a01fe08367403248f57ab6be85b372ac/client.jar`
   - 大小：42,629,497 字节
   - SHA-1：`c51ee711a01fe08367403248f57ab6be85b372ac`（与版本 JSON 中 `downloads.client.sha1` 一致，下载后校验通过）
4. jar 内条目路径：
   `assets/minecraft/textures/item/diamond_pickaxe.png`
   - 提取命令（等价）：`unzip -p client.jar assets/minecraft/textures/item/diamond_pickaxe.png > diamond_pickaxe_16.png`
   - 同目录另有 `copper_pickaxe.png / golden_pickaxe.png / iron_pickaxe.png / netherite_pickaxe.png / stone_pickaxe.png / wooden_pickaxe.png`，本次仅选用辨识度最高、与“下载中心”语义最匹配的钻石镐。

## 许可 / 版权归属

- 素材版权归 **Mojang Studios / Microsoft** 所有（Minecraft 资产受 Minecraft EULA 与版权法保护）。
- 本项目仅将该贴图作为本地启动器界面的功能图标使用，未声称拥有素材版权，未用于商业分发或冒充官方产品。
- 若后续需要在公网分发本 zip，请按 Mojang/Microsoft 当时的 Minecraft 资产使用条款确认；如权利方要求移除，
  可删除 `assets/logo/official/` 与 `assets/logo/pickaxe_*.png`，并将 `assets/logo/pickaxe.png`
  替换为用户自行合法取得的官方贴图，加载逻辑（`launcher/branding.py:pickaxe_path`、
  `launcher/gui.py:_pickaxe_photo`）无需改动。

## 替换 / 兜底说明

- `launcher/gui.py:_pickaxe_photo(size)` 优先按请求尺寸加载 `pickaxe_{size}.png`，
  其次 `pickaxe.png`；资源缺失时才回退到纯 Tk 像素兜底 `_draw_pickaxe_photo`（该兜底为程序绘制，
  **不是官方素材**，仅在资源丢失时保证入口可见）。
- `tools/make_pickaxe.py` 为 r4 时期的自制灰阶镐生成脚本，r5 起不再用于生成活动图标
  （其输出已改名为 `pickaxe_selfmade.png`，避免误覆盖官方图）。
