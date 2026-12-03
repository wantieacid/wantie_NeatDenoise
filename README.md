# wantie_NeatDenoise 一键降噪

选中视频 Read，点 **一键降噪输出**，插件会把成片写到原片旁的 `Denoised` 文件夹，并自动载入 Nuke。

[下载 wantie_NeatDenoise v1.0.0 安装包（ZIP）](https://github.com/wantieacid/wantie_NeatDenoise/releases/download/v1.0.0/wantie_NeatDenoise-v1.0.0.zip)

实测环境为 Windows、Nuke 16.0v5、Neat Video v4 OpenFX、FFmpeg。

## 使用方法

在节点图中选中视频 Read，按 **Tab** 搜索 **wantie_NeatDenoise**，回车创建节点。也可以从节点菜单的 **wantie → wantie_NeatDenoise** 创建。打开节点面板，点 **一键降噪输出**。

输出完成后，插件会在降噪节点的右下方自动创建并选中成片 Read。它按输出时的时间轴起始帧播放。再次输出同一素材会更新已有的成片 Read。如果 Windows 锁住正在预览的旧文件，会将新文件保存为 `_v002` 等后续版本，并将 Read 切到新文件。

节点已经接好本机可用的 Neat Video Reduce Noise 和 Write。把 Viewer 接在节点下方可以预览实时降噪，也可以选中自动载入的 Read 按 **1** 查看硬盘上的成片。点 **调整 Neat 降噪** 可以针对当前镜头取样或修改强度。设置随 Nuke 工程保存。

举例来说，输出 `镜头/A001.mov` 和 `镜头/A002.mov` 时，会得到 `镜头/Denoised/A001_denoised.mov` 和 `镜头/Denoised/A002_denoised.mov`。再次输出同名文件时会提示是否替换。

输出使用 Read 的首尾帧与素材帧率，支持裁剪范围和整数时间轴偏移。节点匹配源容器、视频编码、编码档次、尺寸和像素格式，转存原音轨。裁剪 Read 时会按画面区间裁剪音频，并以源音频编码输出。降噪后画面需要重新编码，文件大小和实际码率可能变化。成片通过规格校验后才放到目标文件名。

本机配套环境为 Windows、Nuke 16.0v5、Neat Video v4 OpenFX 及 FFmpeg（含 ffprobe）。实测包括 ProRes 4444 MOV 和 H.264 MP4。其他编码取决于 Read 的解码能力及可用编码器。部分编码会在输出目录临时写入 16 位图像序列，完成后自动清理。当前支持单画面轨、逐行、固定帧率视频。字幕、章节及相机专用附加数据不在复制范围内。

首次使用时，若 Neat 尚未建立噪声配置，可在 **调整 Neat 降噪 → Prepare Profile → Auto Profile** 中为该节点建立配置并应用。

## 切换版本或指定安装路径

打开节点面板里的 **Neat 版本与路径…**。也可以从 Nuke 顶部菜单 **wantie → Neat 版本与路径…** 打开。默认按版本从高到低尝试本机的 Reduce Noise。下拉列表显示检测到的版本和位置，可固定使用其中一个。选中已有降噪节点再打开设置，可以切换这个节点；新建的节点也会使用保存的选择。

自定义安装位置可点 **选择插件文件…** 指向 Neat 的 `.ofx`，或点 **选择目录…** 指向对应的 `.ofx.bundle` 或仅含一个 Neat 版本的安装目录，再点 **确定**。新加入的路径会于下次启动 Nuke 时加载。要将已有节点切到新路径对应的版本，重启后再打开该节点的设置并点 **确定**。跨大版本切换后，在新版 Neat 面板里确认或重新建立噪声配置。

## 在另一台 Windows 电脑上安装

1. 安装与 Nuke 兼容的 Neat Video **OpenFX**，并让 FFmpeg 的 `ffmpeg` 和 `ffprobe` 可从 PATH 运行。本插件在 Nuke 16.0v5、Neat Video v4 上完成实机验证。
2. 从本页上方下载插件 ZIP，解压后把整个 `wantie_NeatDenoise` 文件夹放到用户目录的 `.nuke` 下。
3. 在 `.nuke/init.py` 中加入下面两行。如果文件不存在，可以新建。

```python
if nuke.NUKE_VERSION_MAJOR >= 16:
    nuke.pluginAddPath('./wantie_NeatDenoise')
```

4. 重启 Nuke，选中 Read，按 Tab 搜索 **wantie_NeatDenoise**。另一台机器的版本和路径可在它自己的设置面板中选择。

## 作者与反馈

作者：wantie（完铁）  
微信：WanTieAcid  
邮箱：[2476797695@qq.com](mailto:2476797695@qq.com)

遇到问题时，可以在 [GitHub Issues](https://github.com/wantieacid/wantie_NeatDenoise/issues) 留下 Nuke 版本、操作步骤和报错信息。

## 自愿赞助

如果这个插件帮你省下了时间，欢迎扫码支持后续维护。

| 支付宝收款码 | 微信支付收款码 |
| --- | --- |
| <img src="docs/sponsor/alipay.jpg" alt="完铁的支付宝收款码" width="240"> | <img src="docs/sponsor/wechat-pay.jpg" alt="完铁的微信支付收款码" width="240"> |
