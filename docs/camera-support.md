# 小米摄像头支持性说明

本项目依赖 go2rtc 的 `xiaomi://` 源。不是所有小米摄像头都支持。

查证来源：

- GitHub: <https://github.com/AlexxIT/go2rtc/issues/1982>
- 标题：Known Xiaomi cameras
- 查证时间：2026-05-19

## 上游结论

go2rtc issue #1982 中说明：

- 支持列表从 go2rtc `v1.9.13` 加入，在 `v1.9.14` 有改进。
- 如果摄像头不在列表里，没人能提前保证可用，只能实际测试。
- 2020 年之后生产的摄像头大概率可用。
- 如果摄像头完全不可用，应到 go2rtc 新开 issue，而不是在支持列表里追问。

## 已明确支持的常见型号示例

以下只是摘录，完整列表请看上游 issue。

| 名称 | 年份 | 型号 |
| --- | --- | --- |
| Mi 360 Home Security Camera 2K Pro | 2020 | `chuangmi.camera.021a04` |
| Mi 360 Home Security Camera 2K | 2020 | `chuangmi.camera.029a02` |
| Xiaomi Smart Camera 2 PTZ Version | 2023 | `chuangmi.camera.039c01` |
| Xiaomi Smart Camera C400 | 2022 / 2024 | `chuangmi.camera.039a04` / `chuangmi.camera.039c04` |
| Xiaomi Smart Camera C200 | 2023 | `chuangmi.camera.046c04` |
| Xiaomi Smart Camera C500 Pro | 2024 | `chuangmi.camera.061a03` |
| Xiaomi Smart Camera 3 PTZ Version | 2023 | `chuangmi.camera.069a01` |
| Mi Camera 2K | 2021 | `isa.camera.hlc7` |
| Xiaomi Smart Camera C300 | 2022 | `xiaomi.camera.c01a01` |

## 有限支持的旧型号

上游把部分 2017-2019 年机型列为 `Limited support`，这类摄像头可能使用旧协议、TUTK、旧固件或质量档位受限。部署时需要预期更高排障成本。

示例：

| 名称 | 年份 | 型号 |
| --- | --- | --- |
| Mijia Smart Camera PTZ Version | 2017 | `chuangmi.camera.v2` |
| Mijia Xiaobai Smart Camera | 2017 | `chuangmi.camera.xiaobai` |
| Xiaomi Dafang 1080p | 2017 | `isa.camera.df3` |
| Xiaofang Smart Camera | 2017 / 2018 | `isa.camera.isc5` / `isa.camera.isc5c1` |

## 已明确不支持的型号

上游 `Not supported` 中列出的型号不建议继续尝试：

| 名称 | 年份 | 型号 |
| --- | --- | --- |
| Xiaomi XiaoBai Smart Camera Enhanced Edition | 2018 | `chuangmi.camera.v6` |
| Xiaomi Loock CatY | 2018 | `loock.cateye.v01` |

## 如何判断自己的型号

优先级从高到低：

1. 米家 App 设备信息、设备详情、网关/调试信息。
2. 你已有的 go2rtc `xiaomi://...model=...` 配置。
3. Home Assistant 小米集成或 miio 工具列出的设备信息。
4. 路由器设备名只能辅助判断，不能替代 `model`。

## 实测流程

1. 先填好 `.env`。
2. 启动 `go2rtc-xiaomi`。
3. 打开 `http://NAS_HOST:1984`。
4. 测试 `mi_cam` 是否能预览。
5. 测试 `mi_cam_rec` 是否能被 ffmpeg 拉取。
6. 只有 go2rtc 测试通过后，再添加 EasyNVR。

如果 go2rtc 阶段就不通，ONVIF 和 EasyNVR 后续一定也不会通。
