# UI18 无头回归测试

这些脚本用于在不依赖 Windows 实机和真实 Minecraft 下载的情况下，验证 UI18 的界面状态、目录策略和既有 UI15/UI16/UI17 回归点。

## 运行方式

### Windows

```bat
py -3 tests\test_ui18_download_dir_visual.py
py -3 tests\test_ui17_home_drag.py
py -3 tests\test_ui15_install_flow.py
py -3 tests\test_ui15_ms_dialog.py
py -3 tests\test_ui16_device_code_protocol.py
py -3 tests\test_ui16_ms_device_code_gui.py
```

### Linux 无头环境

需要 Xvfb 或可用 DISPLAY：

```bash
DISPLAY=:99.0 python3 tests/test_ui18_download_dir_visual.py
DISPLAY=:99.0 python3 tests/test_ui17_home_drag.py
```

## 覆盖范围

- `test_ui18_download_dir_visual.py`：D 盘专属目录默认值/回退、其他启动器目录风险检测、配置持久化、下载面板阶段分组、进度数字边界、取消/重试/成功/失败/空状态、左下角入口、切页后任务条、版本来源路径显示。
- `test_ui17_home_drag.py`：UI17 首页渲染、切页、拖拽事件分流和 `tkinterdnd2` 可用/不可用分支。
- `test_ui15_install_flow.py`：UI15 安装顺序（版本条目 → 加载器 → 目录确认 → 下载）。
- `test_ui15_ms_dialog.py`：UI15 微软登录弹窗和高级设置兼容。
- `test_ui16_device_code_protocol.py`：UI16 设备码端点、scope、token 交换和刷新令牌协议。
- `test_ui16_ms_device_code_gui.py`：UI16 设备码 GUI 状态与旧授权码兼容入口。

## 说明

- 测试会使用临时配置目录和 mock 消息框，不写入用户真实 `config.json`。
- `minecraft-launcher-lib` 未安装时，GUI 测试仍可验证界面和回调结构；真实安装、下载、启动和 D 盘写入仍需 Windows 实机验证。
- `logs/` 保存最近一次云端无头运行日志；日志中的环境路径为云端 Linux 路径，不代表 Windows 路径。
