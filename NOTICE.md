# 来源与授权状态

PULSE 基于 [yszyszysz233/2.4G-battery-viewer](https://github.com/yszyszysz233/2.4G-battery-viewer) 修改，保留上游 Git 提交、原作者署名和原有源码。原版说明保存在 [docs/UPSTREAM_README.md](docs/UPSTREAM_README.md)。

原项目是 PULSE 的代码基础；卓威研究项目与 OpenRazer 属于协议研究参考。具体贡献范围和基线提交见 [参考项目与来源](docs/REFERENCES.md)。

本仓库维护者为 [SHISGAY114514](https://github.com/SHISGAY114514)。新增工作包括圆角桌面面板、同进程后台常驻与托盘恢复、自启动设置、漫步者 G5 MAX 状态读取、卓威多系列固件电量灯映射与型号设置、可复核的离线研究脚本及相关测试。各型号证据与限制见[支持矩阵](docs/ZOWIE_SUPPORT.md)。

## 项目许可证：MIT

本仓库版本的项目源码和随附文档统一按根目录的 [MIT 许可证](LICENSE) 发布，允许使用、复制、修改、合并、发布、分发、再许可及商用，须保留版权和许可声明，且不提供担保。

授权依据记录：2026-10-20，维护者 SHISGAY114514 明确确认，已取得原项目作者 yszyszysz233 的授权，可以将原有代码按 MIT 开源。本仓库依据该确认，将先前仅覆盖 PULSE 新增贡献的 MIT 条款扩展为本仓库项目的统一许可证。

原作者 yszyszysz233、维护者 SHISGAY114514 及 PULSE 贡献者的署名保留在 `LICENSE`、本说明及 Git 历史中。依赖项和第三方材料若有各自许可证，仍适用其原有条款。

## Pillow 运行依赖

液态玻璃界面使用 Pillow 生成图片。Pillow 按 MIT-CMU 许可证发布，保留 PIL / Pillow 作者的版权声明；其二进制分发中附带的库各自适用原有许可证。

[第三方许可全文](docs/THIRD_PARTY_LICENSES.txt) 完整保留 Pillow 12.3.0 官方安装包的 `licenses/LICENSE`，包含 Pillow 和附带库的声明，随源码、独立 EXE 与便携 ZIP 分发。构建时还将实际安装的 Pillow 分发元数据及其许可目录收入 EXE，保留该次构建使用版本的完整许可。

## 设备外观素材

`assets/devices/zowie-u2-ew.png` 参照卓威官方 U2-EW 顶视图生成，按对称外壳修正轮廓。产品设计、品牌名称与标识的权利归 BenQ / ZOWIE。[设备图片说明](docs/DEVICE_ARTWORK.md)

`assets/devices/zowie-ec2-dw.png` 依据卓威官方 EC2-DW 产品外观，通过图像工具制作适合本界面的材质与灯光表现。它是经过风格化处理的设备示意图，非新增官方摄影素材；产品设计、品牌名称及标识的权利仍归 BenQ / ZOWIE。参考链接与制作提示见 [设备图片说明](docs/DEVICE_ARTWORK.md)。

## 协议研究参考

- [yleshchuk/zowie-battery](https://github.com/yleshchuk/zowie-battery)：EC-CW 系列的协议说明；该项目声明 GPL-3.0-or-later。PULSE 没有复制其运行代码或通用电压曲线。
- [0Mercy/U2-dw-battery-monitor](https://github.com/0Mercy/U2-dw-battery-monitor)：DW 系列只读电压命令、缓存行为等研究。PULSE 的协议模块独立实现，没有复制其运行代码、校准文件或百分比算法；采用相同的已公开互斥量名称以协调共同使用接口的工具。
- [openrazer/openrazer](https://github.com/openrazer/openrazer)：雷蛇型号 USB ID、报文结构、电量与充电查询等公开协议事实；该项目声明 GPL-2.0-or-later。PULSE 的 `razer_proto.py` 独立实现，没有复制其 GPL 运行代码。

卓威、ZOWIE、BenQ、漫步者、Edifier、HECATE、Razer 等名称和商标归各自权利人所有。本项目为非官方工具。

本轮还参考 alexfrih/mchose-linux、JKWTCN/BatteryMonitor、arutkowski00/mchose-hid-bridge、seerge/g-helper、pwr-Solaar/Solaar 的公开协议事实；RK 固件研究参考 thebabush/nuphy-air75-reversing、shubh-3011/rk-keyboard-software-research 和 rnayabed/rangoli 的研究线索。PULSE 独立实现协议与离线验证脚本，不复制这些项目的运行代码，不将第三方代码改标为 MIT。来源链接和范围见 [键盘支持说明](docs/KEYBOARD_SUPPORT.md)及 [RK 研究报告](docs/RK_R98_RESEARCH.md)。官方固件与更新器不随仓库分发。


v1.0.0 新增 ASUS 鼠标、VGN MouseEnc / Weisheng、AULA / AJAZZ 协议实现参考 BatteryMonitor 与 G-Helper 的协议事实，具体固定提交及字段见 docs/PROTOCOLS.md。新模块为独立 Python 实现，没有复制参考项目运行代码；第三方项目代码仍按各自许可证分发。
