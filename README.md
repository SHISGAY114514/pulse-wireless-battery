# PULSE · 无线设备电量

[![License: MIT](https://img.shields.io/badge/License-MIT-2ea44f.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D4.svg)
![Python: 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)
[![Upstream](https://img.shields.io/badge/Upstream-2.4G--battery--viewer-5865F2.svg)](https://github.com/yszyszysz233/2.4G-battery-viewer)

一个轻量的 Windows 外设电量面板：**动态发现鼠标、键盘和耳机**，按设备协议显示百分比、电压或原生档位。采用浅银与冰青色的液态玻璃界面，支持热插拔、动态托盘和可选的开机自启动。[协议支持范围](docs/DEVICE_SUPPORT.md)与[键盘适配说明](docs/KEYBOARD_SUPPORT.md)明确区分实测、实验性适配与暂不支持的设备。

**原项目：[yszyszysz233/2.4G-battery-viewer](https://github.com/yszyszysz233/2.4G-battery-viewer)**。PULSE 是在该项目基础上开发的适配版本，保留原作者源码、署名和 Git 历史。

[快速开始](#快速开始) · [支持设备](#当前支持) · [项目来源](#项目来源与改动) · [协议说明](docs/PROTOCOLS.md) · [参与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md)

**v1.3.0** 在后台启动时按需加载面板。托盘用蓝色鼠标、紫色耳机区分设备，确认正在充电时显示黄色闪电。正常使用无需安装驱动，也无需管理员权限。详见[后台开销与兼容性验证](docs/OPTIMIZATION.md)。

## 项目来源与改动

| 来源 | 对本项目的贡献 |
|---|---|
| [yszyszysz233/2.4G-battery-viewer](https://github.com/yszyszysz233/2.4G-battery-viewer) · 原项目 | Windows HID 访问、原版电量读取与设备调试工具、托盘及系统集成基础、原有 ATK / DARKRIM 协议实现 |
| PULSE · 本仓库 | 新版面板、同进程托盘常驻、单实例与自启动、动态设备发现、G5 MAX / 卓威 / 雷蛇适配、标准 HID 电量读取及相关测试 |
| [0Mercy/U2-dw-battery-monitor](https://github.com/0Mercy/U2-dw-battery-monitor) · 协议研究参考 | DW 接收器只读查询、电压缓存行为与分档研究方法 |
| [yleshchuk/zowie-battery](https://github.com/yleshchuk/zowie-battery) · 协议研究参考 | EC-CW 电量查询的调查线索与型号差异参考 |
| [openrazer/openrazer](https://github.com/openrazer/openrazer) · 协议研究参考 | 雷蛇型号 USB ID、报文结构及电量 / 充电只读查询 |

后三项为研究参考，协议模块独立实现；未复制其运行代码或校准数据。PULSE 分别分析 EC-DW、FK、ZA13、S2、U2DW、早期 U2 固件，区分实机验证和离线验证，详见[卓威支持矩阵与证据](docs/ZOWIE_SUPPORT.md)。完整来源说明、基线提交和授权信息见 [参考项目与来源](docs/REFERENCES.md)及 [NOTICE](NOTICE.md)。[原项目 README](docs/UPSTREAM_README.md)作为原文保留。

## 功能概览

- 浅银玻璃卡片、柔和光晕、冰青色高光与半透明层次；Pillow 缓存应用内背景折射和设备插图，详见[界面设计](docs/UI_DESIGN.md)。
- 悬停高光、点击反馈、切页过渡与同步进度动效；收起到托盘后停止界面动画。
- 一处查看鼠标、键盘和耳机状态，手动刷新或按设定间隔自动查询。
- V9 Turbo+ 开启自动同步后持续监听接收器的电量上报。耳机后开机、离开底座或开始充电时，有效报告可直接更新面板与托盘。主动查询失败的耳机单独低频重试。
- 按 Windows 物理设备合并 HID 集合，卡片、计数和托盘随设备增删；三张卡片同屏，更多设备分页。
- 关闭面板后继续在后台运行，点击托盘可恢复已有窗口。
- 支持开机自启动、单实例启动和彻底退出。
- 首次未取得电量时显示不可用。开启自动同步后，V9 Turbo+ 按最近一次报告正常显示百分比和充电状态，连续 90 秒没有有效上报会灰显旧值并撤掉充电标记。收到休眠报告后清空电量，拔出接收器后移除卡片。迈从鼠标休眠的旧值仍限时灰显并标注“非当前值”。
- 运行时使用 Python、tkinter、Windows API 与 Pillow；便携版已包含所需依赖。

## 当前支持

| 设备 | 接口 | 显示内容 | 验证范围 |
|---|---|---|---|
| 迈从 A7 Ultra | `5253:1020` 接收器 / `5253:0011` 有线 | 直接百分比、充电状态，休眠缓存明确标注 | 已实机验证有线与纯 2.4G |
| 迈从 V9 Turbo+ 耳机 | `3837:600A` 2.4G 接收器 | 设备百分比、充电状态，未取得电量时定向恢复查询 | 已实机读取；恢复调度经过故障注入验证 |
| RK R98 | `25A7:FA70` 接收器 / `258A:00C1` 本体 | 已发现，电量未取得 | 官方候选固件已解码，尚无实机电压标定，见[研究报告](docs/RK_R98_RESEARCH.md) |
| ROG / Razer / MCHOSE / DAREU 键盘 | 只尝试已列身份和协议 | 按实际回复显示；无有效回复则不可用 | 公开协议适配，尚未逐型号实测，见[键盘支持矩阵](docs/KEYBOARD_SUPPORT.md) |
| Logitech HID++ | 收录的接收器 / 匹配厂商集合 | 直接百分比、原生粗档或电压，多槽设备分开显示 | 协议适配，无本机设备验证 |
| 雷蛇 DeathAdder V3 Pro | `1532:00B7` 2.4G 接收器 | 电量百分比、充电状态 | 已实机读取；同协议其他已收录 PID 尚未逐型号实测 |
| ASUS ROG / TUF 鼠标 | 29 个明确 USB 身份 | 原生百分比或粗档，不把粗档乘成百分比 | 公开协议适配，未在本机实测 |
| VGN / VXE MouseEnc 鼠标 | 33 个明确 USB 身份 | 在线检查后读取原生百分比及可用电压 | 公开协议适配，未在本机实测 |
| VGN / ATK Weisheng 键盘 | `320F:5055/5088`、`373B:1028/1029` | 原生百分比、可识别充电状态 | 公开协议适配，未在本机实测 |
| AULA / AJAZZ 接收器键盘 | `0C45:FEF8/FEF9/FEFA/FEFC/FEFD/FEFE` | GET_DEVICE_INFO 电量 | 公开协议适配，未在本机实测 |
| DARKRIM 方案耳机 | `3654`，匹配 FF02:0002 / 65 字节集合 | 校验 CRC 与 TLV 后读取电量 | 上游已有路径接入面板，本机未实测 |
| 标准 HID 电池设备 | 描述符声明的 Feature / Input 电池字段 | 按逻辑范围读取电量百分比 | 通用读取路径，设备仍须实际提供对应字段 |
| 漫步者 / HECATE G5 MAX | `35BB:A00B` 2.4G 接收器 | 设备返回的百分比、充电状态 | 已实机验证纯 2.4G 读取 |
| 漫步者 / HECATE G5 MAX | `35BB:A211` USB 有线 | 设备返回的百分比、充电状态 | 已实机验证，界面区分有线连接 |
| 卓威 ZOWIE EC2-DW | `04A5:800A` 2.4G 接收器 | 接收器缓存电压及高/中/低档 | 接收器固件 `8511`、实机鼠标固件 `2524` |
| 卓威 ZOWIE U2-EW | `04A5:8020` 2.4G 接收器 | 自动识别、专属顶视图、设备原生百分比与充电状态 | 接收器 `8812`、鼠标 `2814` 已实机读取 |
| EC1/2/3-DW、FK2-DW、ZA13-DW、S2-DW、U2-DW | `04A5:800A`，接收器 `8507 / 8511` | 分系列电压与档位 | 鼠标固件 `2524 / 2526` 已离线验证；其余型号未实机验证 |
| 上述七款 Glossy 版 | 同上 | 分系列电压与档位 | 仅 `2526`，官网下载共用镜像，离线验证 |
| 早期 U2 + ER2-80 4K 接收器 | 同上 | U2 电压与档位 | 仅 `2511` 鼠标固件，离线验证 |
| FK1-DW、ZA12-DW | `04A5:800A` | 仅读取电压，不显示档位 | 缺少对应型号固件 |
| EC1/2/3-CW | `04A5:8006` | 实验性电压查询，不显示档位 | Windows 未实机验证，缺少固件映射 |

U2 原装 `8008` 接收器暂不读取。DW 接收器 `8507` 已离线核对，`8511` 已实机验证。DW 电量档位依赖已验证的固件映射。U2-EW 直接读取设备提供的百分比。其他厂商的适配范围见[协议支持说明](docs/DEVICE_SUPPORT.md)。

**DW 鼠标首次使用请到“偏好设置 → 卓威鼠标型号”选择实际型号。** DW 共用接收器 USB ID，无法据此自动识别；新安装默认仅读电压。U2-EW 会自动识别。完整型号、版本、阈值和缺口见[支持矩阵](docs/ZOWIE_SUPPORT.md)。

## 快速开始

Windows 10/11、64 位 Python 3.10+，包含 tkinter；开发验证使用 Python 3.12。源码版需安装 Pillow，用于缓存玻璃材质和设备插图。

```powershell
git clone https://github.com/SHISGAY114514/pulse-wireless-battery.git
cd pulse-wireless-battery
python -m pip install -r requirements.txt
python pulse_app.py
```

不需要安装厂商应用或运行固件更新器。接收器须连接电脑，设备须开机；G5 MAX 无线读取需切到 2.4G 模式。

可在 [GitHub Releases](https://github.com/SHISGAY114514/pulse-wireless-battery/releases/latest) 下载 Windows x64 便携版，解压后运行 `PULSE.exe`。发布页同时提供 SHA256 校验文件；也可按下方步骤自行打包。

## 界面和后台

- 关闭面板仅隐藏窗口并停止界面动画，后台继续按设定间隔查询。
- 左键托盘图标恢复同一面板；重复启动也会恢复已有实例。
- 右键托盘可打开面板、刷新、切换开机自启动或彻底退出。
- 在偏好设置中调整自动刷新及间隔，自启动默认关闭。
- 设置保存在 `%LOCALAPPDATA%/PULSE/settings.json`，自启动使用 Windows 启动文件夹快捷方式。
- 托盘图标上方是蓝色鼠标或紫色耳机，下方显示电量。数字沿用高电量绿色、中电量黄色、低电量红色。悬停可查看类别、设备名和读数。键盘使用键盘徽章，卓威档位显示为 H、M 或 L。
- 设备明确报告充电时，托盘图标加黄色闪电，卡片显示闪电和“正在充电”。V9 Turbo+ 可通过主动上报更新，U2-EW 随电量查询更新。只有设备明确报告充满才标注“已充满”。休眠、过期、充电状态未知和只提供缓存电压的 DW 接收器均不亮闪电。
- `Ctrl+R` 刷新，`Ctrl+,` 打开偏好设置。

## 卓威档位与更新时间

下表是 EC-DW 的保守显示规则，依据固件阈值及本机观察；不是设备直接返回的档位字节，也不是完整放电校准结果。

| 首次读取的电压 | 显示档位 |
|---|---|
| ≤3.75 V | 低档 |
| 3.76–3.89 V | 中档 |
| ≥3.90 V | 高档 |

边界加入缓冲，避免标签来回跳动：低→中需 ≥3.77 V，中→低需 ≤3.74 V；中→高需 ≥3.90 V，高→中需 ≤3.88 V。断开或读取失败后清除缓冲并重判。高档不代表 100%。

FK、ZA13、S2、U2DW 和早期 U2 固件采用不同阈值，首次显示为 ≤3.73 V 低、3.74–3.80 V 中、≥3.81 V 高。应用按所选型号和已核对固件启用规则；详情会显示量化边界的灯档歧义和验证范围。[固件证据与复核方法](docs/ZOWIE_SUPPORT.md)包含 11 个镜像哈希及离线执行脚本。

**软件默认每 60 秒查询一次，不代表鼠标每 60 秒上报一次。** 电脑读取的是接收器缓存，界面更新时间是查询时间，实际采样时间未知；查询不能强制鼠标重新采样。固件实际无线电压上报周期尚未确定。鼠标版本为零、前后不一致或读取失败时隐藏电压和档位。

更多命令格式、缓存行为和固件分析边界见 [协议说明](docs/PROTOCOLS.md)。

## 命令行

```powershell
python pulse_app.py --once
python pulse_app.py --list-zowie-models
python pulse_app.py --zowie-model EC2-DW --once
python pulse_app.py --json
python pulse_app.py --background
python pulse_app.py --show
python pulse_app.py --hide
python pulse_app.py --refresh
python pulse_app.py --status
python pulse_app.py --autostart on
python pulse_app.py --autostart off
python pulse_app.py --quit
```

便携版是无控制台窗口的程序。使用 `PULSE.exe --status-file status.json` 可读取常驻状态，不会向设备发出查询。`PULSE.exe --once --json-file readings.json` 会直接查询设备，文件包含设备信息，分享前请检查。自动化刷新可先记下 `scan_id`，发送 `--refresh` 后等待序号变化、`reading` 和 `scan_failed` 均为假。判断本轮是否收到新的耳机电量时检查 `headset_fresh`。

`my_devices.py` 是兼容入口，`app.py` 保留上游完整 HID 调试界面。常规使用请使用 PULSE 入口。

## 开发验证与打包

不依赖已连接设备的协议、异常、档位及状态测试：

```powershell
python -m unittest discover -v
```

有接收器且耳机、鼠标可读时，退出已有 PULSE 后，可做常驻生命周期验收：

```powershell
python test_resident_lifecycle.py
```

它验证后台启动、连续托盘恢复/隐藏、重复启动、隐藏后的实际读取和完全退出。自启动快捷方式测试使用临时目录，不改动真实自启动项。

开发打包使用 PyInstaller，运行程序本身不需要此依赖：

```powershell
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm PULSE.spec
# 构建结果：dist/PULSE.exe
python test_resident_lifecycle.py dist/PULSE.exe
python -O tools/package_release.py
```

## 源码结构

电量引擎已拆分为数据模型、通用读取、设备适配和轮询会话，详见 [架构与扩展方法](docs/ARCHITECTURE.md)。不同接收器默认并发读取，卓威各接收器独立维护档位缓冲。

| 文件 | 用途 |
|---|---|
| `pulse_app.py` | GUI / CLI 入口 |
| `modern_ui.py` | 浅银液态玻璃桌面面板、交互动画及设置、详情弹窗 |
| `device_discovery.py` | 适配器注册表、并发轮询与状态清理 |
| `readings.py` / `device_identity.py` | 共享数据模型与物理设备身份 |
| `standard_hid.py` / `device_adapters.py` | 通用电池字段与协议结果转换 |
| `receiver_protocols.py` / `aula_proto.py` | ASUS、VGN / ATK、AULA / AJAZZ 适配 |
| `hid_transport.py` | 按物理设备串行化查询 |
| `razer_proto.py` | 雷蛇电量与充电状态只读协议 |
| `mchose_proto.py` | 迈从鼠标状态查询与接口白名单 |
| `mchose_headset_proto.py` | 迈从 V9 Turbo+ 耳机独立电量协议（3837:600A） |
| `keyboard_proto.py` | 已知无线键盘协议与 RK 研究边界 |
| `logitech_proto.py` | HID++ 只读电池特征及多槽设备 |
| `zowie_profiles.py` | 按型号、固件区分的电量灯映射及验证范围 |
| `resident_app.py` | 单实例、后台常驻及原生托盘线程 |
| `device_service.py` | 面板、托盘与命令行共享的设备读取 |
| `edifier_proto.py` | G5 MAX 状态查询 |
| `zowie_proto.py` | EC2-DW 只读电压查询及显示分档 |
| `zowie_u2_diagnostic.py` | 初代 U2 / 8008 独立缓存诊断；[用法与未解决限制](docs/U2_8008_INVESTIGATION.md)，不改变自动显示 |
| `hid_win.py` | Windows HID 访问 |
| `tray_common.py` | 配置、自启动及 IPC |
| `test_devices.py` | 无硬件协议与状态测试 |

不发布官方固件、更新器、原始抓包、设备清单、个人设置或开发环境依赖。

## 参与贡献与反馈

欢迎通过 [Issues](https://github.com/SHISGAY114514/pulse-wireless-battery/issues/new/choose) 反馈问题、提出功能建议或提交新设备的支持请求。设备型号、连接方式、VID/PID 与固件版本有助于复现；日志请先移除用户名、序列号和设备实例路径。

贡献流程及验证要求见 [CONTRIBUTING.md](CONTRIBUTING.md)，已知协议限制见 [docs/PROTOCOLS.md](docs/PROTOCOLS.md)。

## 许可证与致谢

本项目统一采用 [MIT 许可证](LICENSE)，允许修改、商用及再分发，须保留版权和许可声明。原作者与维护者署名、授权记录及第三方说明见 [NOTICE](NOTICE.md)。

- [yszyszysz233/2.4G-battery-viewer](https://github.com/yszyszysz233/2.4G-battery-viewer)：原项目与 Windows HID 基础。
- [yleshchuk/zowie-battery](https://github.com/yleshchuk/zowie-battery)：EC-CW 协议研究参考。
- [0Mercy/U2-dw-battery-monitor](https://github.com/0Mercy/U2-dw-battery-monitor)：DW 只读电压协议及缓存研究参考。
- [openrazer/openrazer](https://github.com/openrazer/openrazer)：雷蛇报文及电量查询协议参考。

本项目为非官方工具，设备名称及商标归各自权利人所有。来源与授权说明见 [NOTICE](NOTICE.md)。
