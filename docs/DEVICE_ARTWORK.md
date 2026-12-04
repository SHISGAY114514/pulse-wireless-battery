# 卓威专属设备图片

## U2-EW

`assets/devices/zowie-u2-ew.png` 为透明底俯视图。按官方顶视图校正机身两侧的收腰、按键和尾部轮廓，左侧保留两枚侧键。EW 接收器报告配对型号为 U2-EW 时，面板加载这张图。[U2-EW 官方顶视图](https://image.benq.com/is/image/benqco/01-u2-ew-top?fmt=png-alpha&wid=1000)

## EC2-DW

文件：`assets/devices/zowie-ec2-dw.png`，实际输出为 1254 × 1254 RGBA。图片通过内置 imagegen 工具制作，保留真实 EC2-DW 的非对称黑色机身、滚轮、侧键和红色标识，使用柔和银色高光与淡冰青环境反光衔接 PULSE 玻璃界面。背景为实际 alpha 透明，未使用白底或棋盘格代替透明。

## 外观参考

- [卓威 EC2-DW 官方产品页](https://zowie.benq.com/en-us/mouse/ec2-dw.html)
- [官方 EC2-DW 顶视图](https://image.benq.com/is/image/benqco/ec2-dw-top?fmt=png-alpha&wid=1600)
- [官方 EC2-DW 左后方视图](https://image.benq.com/is/image/benqco/ec2-dw-back-left-45?fmt=png-alpha&wid=1600)

参考核对日期：2026-11-11。官方原图仅作为制作参考，仓库保存处理后的 UI 素材。品牌标识与产品外观权利仍归原权利人，处理后的图片不表示官方背书。

## 匹配与加载

只有 `Reading.kind == "mouse"`、`Reading.protocol == "zowie"` 且生效的 `Reading.model == "EC2-DW"` 同时成立时显示专属图。共用接收器 VID/PID 和固件不能单独鉴别具体鼠标型号，沿用应用已有的按接收器型号配置。未选择型号、EC1/EC3、EC2-CW、EC2-DW Glossy 或其它鼠标均不误用本黑色素材。

通过模块相对路径读取内置资源，兼容源码和 PyInstaller 单文件 EXE。源图只加载一次，按长边等比缩放并居中；使用预乘 alpha 与 LANCZOS 保留柔和边缘，源图和显示图缓存有内存上限。素材缺失或损坏时回退通用插画，不影响设备读取与卡片显示。

## 制作提示

第一轮使用官方顶视图为外观目标、侧视图为结构参考，原有 UI 插画仅作为光照风格参考；以下为制作提示：

> Use case: style-transfer / product-mockup. Create ONE production-ready high-resolution transparent PNG device artwork for the PULSE liquid-glass desktop battery dashboard. Image 1 is the exact ZOWIE EC2-DW product top-view edit target and geometry/identity reference. Image 2 is a supporting official view of the SAME EC2-DW to clarify its true asymmetric shell and left side buttons. Image 3 is ONLY the existing UI illustration/style reference; do NOT reproduce its generic mouse geometry, invented button seam, amber indicator, or pale shell. Preserve the REAL EC2-DW: matte graphite BLACK ergonomic asymmetric shell, precise long center split and narrow wheel bridge, ribbed dark wheel, two left thumb buttons, actual red ZOWIE mark near the rear. Keep all original product features and proportions. Restyle only studio lighting/material presentation to sit naturally in an airy silver-white and ice-mint liquid glass UI: refined satin graphite surface, very soft silver highlights along curved edges, extremely subtle ice-cyan reflected edge light, clean soft ambient shading, understated translucent contact shadow. This must look like the real black EC2-DW, not a generic mouse and not a transparent/glass mouse. Composition: a single top-down mouse rotated about 16 degrees clockwise (nose pointing upper-right, heel lower-left), full body comfortably inside a SQUARE 1536 x 1536 canvas with roughly 12% clear margins. Mouse has about 78% canvas height. No background plane or scene, no receiver or cable, no text labels/caption, no badge, no decorative rings, no border, no extra graphics. Output true alpha transparency including corners and around the soft shadow, not a white or checkerboard backdrop. Exceptionally clean antialiased silhouette suitable for display at 190-260 pixels, fine detail and smooth shading, no harsh glowing outline. Product correctness has priority over stylization.

第二轮清理外部光晕，保留鼠标本体与反光：

> Precise object edit / clean background extraction. Keep this exact EC2-DW mouse artwork pixel-faithful in identity: same shape, proportions, matte graphite shell, soft silver highlights, subtle cyan reflected highlights ONLY ON THE PHYSICAL SHELL, same red ZOWIE logo, buttons, ribbed wheel, center split, camera and diagonal rotation. Change ONLY the pixels OUTSIDE the physical mouse silhouette: remove ALL surrounding glow, ALL broad cyan/grey halo under the heel, ALL white/cyan flecks outside the top and left edges, and ALL cast shadow. Outside the physical product must be fully alpha-transparent, not black, white, or checkerboard. A precise professional product cutout with a smooth antialiased boundary, NO jagged fringe, NO semitransparent debris. No shadow at all. Do not invent or modify product details. Square high resolution PNG, preserve comfortable existing framing.
