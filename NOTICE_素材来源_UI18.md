# UI18 素材来源与合规说明

## 1. 总体边界

- 本包不包含 PCL、HMCL、Prism Launcher、官方启动器的专有 Logo、截图、图标、界面素材或布局资源。
- 用户提供的参考截图只用于理解信息层级（总进度、阶段列表、目标目录、剩余文件等），未复制其图片、字体组合、配色、卡片位置或品牌素材。
- 本启动器不内置 Minecraft 游戏本体、版本 jar、资源文件、模组或整合包；这些文件由用户在安装时从官方源或对应数据源下载。

## 2. 草方块 / 版本图标

UI18 左下角下载中心入口和版本卡片优先使用 Minecraft 官方贴图：

1. **本机资源优先**：运行时读取用户当前游戏目录中的官方资源，例如：
   - `assets/minecraft/textures/block/grass_block_top.png`
   - `assets/minecraft/textures/block/grass_block_side.png`
   - `versions/<版本号>/<版本号>.jar` 内的同名贴图
2. **本机缺失时运行时联网缓存**：`launcher/mc_icons.py` 可从 Mojang 官方版本清单和资产索引获取官方启动器图标：
   - 版本清单：`https://launchermeta.mojang.com/mc/game/version_manifest_v2.json`
   - 资产索引中的 `icons/icon_128x128.png`
   - 贴图对象地址：`https://resources.download.minecraft.net/<hash 前两位>/<hash>`
3. 下载结果只写入运行时缓存目录 `cache/official_icons/`，**不打入本 zip**。
4. 若本机没有 Minecraft 资源、网络不可用或图片解码失败，界面退化为通用下载符号/文字，不使用手绘图片冒充官方素材。

说明：Mojang 官方素材的再分发授权未在本包内逐项确认，因此当前实现采用“本机读取 + 运行时官方 CDN 缓存”，而不是把官方图标直接打包进 zip。Windows 实机若要求完全离线显示官方草方块，需要本机已有 Minecraft 资源，或由用户自行确认缓存素材的使用范围。

## 2.1 加载器选择弹窗图标

加载器选择弹窗与版本设置页的加载器图标统一由 `launcher/loader_icons.py` 映射；原版（无加载器）不再使用草方块，优先读取本机 Minecraft 的泥土/石头等原版语义贴图。

| 加载器 | 运行时图标来源 | 来源页/项目站 | 许可与打包边界 |
|---|---|---|---|
| 原版（无加载器） | 本机 Minecraft 资源中的 `dirt` / `stone` / `box` 贴图 | `https://launchermeta.mojang.com/mc/game/version_manifest_v2.json` | 版权归 Mojang/Microsoft；不打包游戏素材，只在运行时读取本机资源。 |
| Fabric | `https://avatars.githubusercontent.com/u/21025855?v=4` | `https://github.com/FabricMC`；`https://fabricmc.net/` | GitHub 组织公开头像，图标版权归 FabricMC；仅运行时缓存到 `cache/loader_icons/`，不内置再分发。 |
| Forge | `https://avatars.githubusercontent.com/u/1390178?v=4` | `https://github.com/MinecraftForge`；`https://files.minecraftforge.net/` | GitHub 组织公开头像，图标版权归 MinecraftForge/Forge 项目；仅运行时缓存，不内置再分发。 |
| NeoForge | `https://avatars.githubusercontent.com/u/138629134?v=4` | `https://github.com/neoforged`；`https://neoforged.net/` | GitHub 组织公开头像，图标版权归 NeoForged 项目；仅运行时缓存，不内置再分发。 |
| Quilt | `https://avatars.githubusercontent.com/u/78571508?v=4` | `https://github.com/QuiltMC`；`https://quiltmc.org/en/` | GitHub 组织公开头像，图标版权归 QuiltMC 项目；仅运行时缓存，不内置再分发。 |

- 远程图标下载后会用 Pillow 做解码校验，失败响应或损坏图片不会写入缓存。
- 网络不可用、图片解码失败或首次启动尚未下载完成时，GUI 使用各加载器独立品牌色 + 首字母占位；原版使用自绘泥土像素块，不回退成草方块。
- GitHub 组织头像属于公开可访问的项目标识，但不等同于已确认可随本 zip 再分发的开源图标资产；因此本包采用运行时官方来源缓存。若后续需要离线内置，应取得项目方明确授权或替换为许可明确的 SVG/PNG。
- 未复制 PCL、HMCL、Prism Launcher 等第三方启动器的专有图标。

## 2.2 原版图标的官方贴图运行时兜底（UI18.1.1）

本机没有 Minecraft 资源时，原版（无加载器）图标改用 Mojang 官方 `client.jar` 内的单张贴图，模块为 `launcher/official_assets.py`：

1. 先读官方版本清单 `https://launchermeta.mojang.com/mc/game/version_manifest_v2.json`，取最新正式版；
2. 读该版本的版本 JSON，取 `downloads.client.url`（`https://piston-data.mojang.com/.../client.jar`）；
3. 用 HTTP Range 分段读取 jar 的 zip 中央目录（尾部 EOCD + 分块扫描 + 单条本地头 + 单条压缩数据），**只取目标条目**，不整包下载几十 MB 的客户端 jar：
   - `client.jar` 内条目 `assets/minecraft/textures/block/dirt.png`（首选）
   - `client.jar` 内条目 `assets/minecraft/textures/block/stone.png`（兜底）
4. 取到后校验 PNG 魔数与条目 CRC，写入运行时缓存 `cache/official_icons/block_<名称>_<hash12>.png`。

边界说明：

- 这些贴图**不打入本 zip**，只在用户机器上运行时下载并缓存；缓存 key 按贴图名 + 来源分区，泥土与石头互不覆盖。
- 贴图版权归 Mojang/Microsoft；本包不主张对官方贴图的权利，也不再分发。若后续需要离线内置，应取得明确授权。
- 本机已有 `assets/` 或版本 jar 时优先读本机贴图，不发起任何网络请求。
- 网络失败、条目缺失或 CRC 校验失败时抛异常，界面保留自绘泥土像素块占位（不使用草方块），不阻塞启动；同一进程内失败过的贴图不会反复联网重试。
- 实测（2026-12-22，最新正式版 26.4.1 的 client.jar，42,629,497 字节）：`dirt.png` 197 字节、`stone.png` 约 200 字节，两者均为 16×16 官方贴图；分段读取只传输中央目录与目标条目，不下载整包。

## 2.3 r7.1 版本分组内置官方方块图标

按用户明确要求，r7.1 版本下载页四类分组不再使用程序手绘近似方块，改为从 Mojang 官方 26.4.1 `client.jar` 提取的原版贴图派生，并内置到 `assets/logo/`：

| 分组 | 包内主图标 | 官方 jar 条目 | 原始尺寸 |
|---|---|---|---|
| 正式版 release / 最新版本卡片 | `grass_block.png` | `assets/minecraft/textures/block/grass_block_side.png` | 16×16 |
| 预览版 snapshot / rc / pre-release | `command_block.png` | `assets/minecraft/textures/block/command_block_front.png` | 16×64 动画条，静态取首帧 16×16 |
| 远古版 old | `cobblestone.png` | `assets/minecraft/textures/block/cobblestone.png` | 16×16 |
| 愚人节版 april_fools | `gold_block.png` | `assets/minecraft/textures/block/gold_block.png` | 16×16 |
| 其他/未知类型兜底 | `stone_block.png` | `assets/minecraft/textures/block/stone.png` | 16×16 |

- 官方 `client.jar`：`https://piston-data.mojang.com/v1/objects/c51ee711a01fe08367403248f57ab6be85b372ac/client.jar`，大小 42,629,497 字节，SHA-1 `c51ee711a01fe08367403248f57ab6be85b372ac`；版本 JSON：`https://piston-meta.mojang.com/v1/packages/2e78ccd27d8b41f8450ba452a9d47689ee544578/26.4.1.json`。
- 每个贴图的原始 SHA-1/SHA-256、包内 64/34/58px 派生 PNG 的字节数与 SHA-256 记录在 `assets/logo/official_block_sources.json`。
- 派生图仅做等比缩放/居中裁方，不重绘材质；命令方块官方源为 16×64 动画条，当前静态图标明确取第 0 帧（顶部 16×16 正面）。
- 这些方块贴图版权归 Mojang/Microsoft；本包仅在 Qingyao 启动器版本列表中作为图标使用，不主张对官方素材的权利。若公开发布、再分发或用于商业用途，需自行确认 Mojang/Microsoft 的素材使用授权。

## 2.4 r7.2 版本图标立体方块视角

r7.2 在 r7.1 官方材质映射不变的前提下，把五类版本图标从单张正面/平面贴图改为可见顶面、左面、右面的等距方块视角：

- **官方现成图标核查**：26.4.1 `client.jar` 内可找到 `assets/minecraft/models/block/*.json`、`assets/minecraft/items/*.json` 与 `assets/minecraft/textures/block/*.png`，但未找到 `assets/minecraft/textures/item/grass_block.png`、`command_block.png`、`cobblestone.png`、`gold_block.png`、`stone_block.png` 这类可直接使用的方块物品栏图标；26.4.1 资产索引（5404 个对象）也未命中上述方块贴图键。因此 r7.2 没有冒充“官方现成立体图标”。
- **最小可行合成方式**：`tools/make_r72_isometric_icons.py` 从官方 `client.jar` 提取模型引用的顶面/正面/侧面贴图，只做几何等距拼接、三面明暗系数和方形缩放；不重绘像素材质，不使用程序手绘纹理。
- **草方块顶面**：官方 `grass_block_top.png` 为 16×16 灰度贴图，生成器从官方 `grass_block_side.png` 顶部绿色像素取样平均色 `[113,174,70]` 后乘色，模拟官方物品模型运行时的草色 tint；该颜色来自官方贴图，不是凭空绘制。
- **命令方块**：`command_block_front.png` / `command_block_side.png` / `command_block_back.png` 均为 16×64 动画条；静态图标取第 0 帧 `crop((0, 0, 16, 16))`，不把 16×64 动画条压扁。
- **输出**：`assets/logo/` 下保留 r7.1 文件名映射，每类输出 64×64、34×34、58×58 三档方形 RGBA PNG；四角透明，主体居中，无拉伸、裁切或黑边。34px 用于版本条目 Canvas，58px 用于最新版本卡片，64px 用于清单/放大检查。
- **可追溯性**：`assets/logo/official_block_sources.json` 记录 `rendering.mode=isometric_geometric_composite`、`no_hand_drawn_material=true`、client.jar URL/SHA-1/SHA-256/大小、源 jar 条目与原始 SHA-256、三面 source_faces、命令方块首帧框、草色取样、输出文件尺寸与 SHA-256。
- **边界**：这是“基于官方贴图的几何合成图”，不是 Mojang 官方发布的现成等距物品图标；官方贴图版权仍归 Mojang/Microsoft，公开发布或商用前需自行确认授权。

## 3. 资源中心图标

- 模组、整合包、数据包、资源包、光影包卡片图标来自 Modrinth 项目公开返回的 `icon_url`。
- 图标仅在运行时下载并缓存到 `cache/resource_icons/`，不内置第三方项目图标。
- 模组、整合包、资源包等作品的版权、许可证和分发权限归原作者所有；安装行为遵循对应项目页面和版本文件声明。
- 地图和皮肤分类当前只提供本地文件管理，不伪造在线数据源。

## 4. 背景与界面视觉

- 默认背景预设 `bamboo_mist` 由 `launcher/gui.py` 使用 Pillow 在运行时生成低饱和竹雾渐变和柔和几何色块，不包含第三方图片。
- r7.2 清理了内置预设中会在空白滚动区形成等距竖条/短横段的全高矩形、竖线和网格硬线，改为低对比大尺度柔和椭圆/多边形；预设缓存文件名升级为 `{key}_r72clean.png`，旧 `{key}.png` 保留但不再读取。该修复只处理内置预设，不修改用户自定义背景图片内容。
- 自定义背景图由用户自行选择本地文件；启动器只负责显示、遮罩、模糊、饱和度和缩放处理。
- 界面配色、卡片、按钮、进度条、滚动条和弹窗均为 Python + tkinter/ttk 样式实现，未复制其他启动器的专有界面素材。
- 字体优先使用系统已安装的中文字体（如 Microsoft YaHei UI），本包不打包字体文件。

## 4.1 品牌头像 logo（用户本人皮肤）

`assets/logo/logo_head3d.png`（512×512，透明底）、`assets/logo/logo_head3d.ico`（16/24/32/48/64/128/256）
与 `assets/logo/skin.png`（源皮肤，128×128）来自**用户本人的 Minecraft 皮肤**：

* 皮肤贴图来源：LittleSkin 公开皮肤文件
  `https://littleskin.cn/textures/b1438153e34a744397df0cb24f416d1defac409a3178f16d9d76587927949a67`
* 对应离线/正版账户：`GroveBamboo`
* 账户 UUID：`134e9fdf9765463f976296ca9ed0716d`
* 处理方式：**在本地用正交投影脚本按皮肤贴图渲染 3D 头**（正面/左侧/顶面 + 帽子层，
  yaw 26° / pitch 16°），最近邻像素映射，不插值、不重绘；居中放进 512×512 透明画布，约占画布 52%；
  **没有加圆角/描边/投影/发光/渐变底**。
* 明确说明：**不是第三方截图**，也不是从别人作品里抠下来的图；全部像素来自上面这份皮肤文件。
* 生成脚本：`tools/make_head3d.py`（角度、占比、偏移都在脚本里，可复跑）。
* 旧的平铺头像 `logo_head.png` / `logo_head.ico` 与 `tools/make_logo_head.py` 仍留在包里作历史备选，界面已不再引用。

使用范围与限制：

* 只在本启动器里作为**程序图标/品牌标识**使用（窗口与任务栏图标、导航品牌区、启动页/关于署名、
  PyInstaller `icon=` 与安装包图标）。
* 该皮肤贴图是用户自己上传/使用的皮肤资产；**不包含** Mojang/Microsoft 的官方图标、字体或其他启动器
  （PCL2 / HMCL / Prism / KAMUCL 等）的素材。
* 若之后更换皮肤，重跑 `tools/make_head3d.py` 即可（输入 `assets/logo/skin.png`）。

## 5. 开源依赖

本项目使用 Python 标准库及以下可选/第三方依赖：

- `requests`：网络请求与官方清单/Modrinth 数据访问。
- `Pillow`：背景生成、图片缩放和图标解码。
- `minecraft-launcher-lib`：Minecraft 版本、加载器和资源安装（Windows 实机由 `run.bat` 安装）。
- `tkinterdnd2`：可选拖拽导入增强；未安装时仍可通过按钮选择文件或文件夹。

依赖许可证以各自官方仓库和包内许可证为准。

## 6. 数据与隐私

- 配置、下载任务、缓存和日志默认保存在启动器工程目录或用户配置目录中；本包不内置用户账号、令牌、下载记录或个人文件。
- 微软设备码登录使用 Microsoft 官方设备授权端点；启动器不内置他人 Azure `client_id`，也不保存密码。
