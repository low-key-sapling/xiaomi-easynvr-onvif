# 项目背景

## 为什么需要这条链路

部分小米摄像头本身不直接提供标准 ONVIF / RTSP 接入，常规 NVR 无法像添加海康、大华、ONVIF 摄像头一样直接添加它们。go2rtc 支持从小米接口读取摄像头视频流，但 EasyNVR 更适合通过 ONVIF 管理设备、拉取 RTSP 录像。

本项目把这些能力串起来：

```text
小米摄像头
  ↓
go2rtc 通过 xiaomi:// 获取视频流
  ↓
go2rtc 输出 RTSP: rtsp://NAS:8554/mi_cam_rec
  ↓
ONVIF 桥接服务把 RTSP 和 PTZ 包装成 ONVIF 设备
  ↓
EasyNVR 添加 ONVIF 设备并录像
  ↓
录像修复服务离线处理 EasyNVR 录制出的 MP4
```

## 每个服务负责什么

| 服务 | 作用 |
| --- | --- |
| `go2rtc-xiaomi` | 从小米接口获取视频，并输出 `mi_cam` 和 `mi_cam_rec` 两个 go2rtc 流 |
| `xiaomi-onvif-ptz-bridge` | 对 EasyNVR 暴露 ONVIF 设备能力，并把 PTZ 命令转成小米 `set_motor` |
| `xiaomi-record-fixer` | 扫描 EasyNVR 录像目录，修复小米 MP4 的音频时间轴 |
| EasyNVR | 外部系统，负责添加 ONVIF 设备、录像、回放 |

## 为什么默认流名叫 mi_cam

不同朋友的摄像头不一定是 2K 型号，也不一定型号名里带 `2k`。所以分享版统一使用通用流名：

- `mi_cam`：go2rtc 从小米源获取的主流。
- `mi_cam_rec`：给 EasyNVR 使用的录制流，视频复制，音频整理为 AAC。

## 为什么要保留录像修复服务

实际测试中，小米源流经 go2rtc / EasyNVR 后，部分 MP4 会出现音频时间轴异常，表现为：

- EasyNVR 页面显示约 2 倍时长。
- 播放到 1 分钟附近卡住。
- 重新打开后才能继续播放下一段。

修复服务只处理已经落盘的录像文件：

- 不新增实时拉流。
- 视频轨使用 `copy`，保留原编码和分辨率。
- 音频重整为 AAC，保留声音。
- 对断裂片段做失败签名记录，避免反复抛异常。

## 为什么不打包 EasyNVR

EasyNVR 的部署方式、授权、镜像来源、录像目录和 NAS App 环境差异较大。为了降低分享复杂度，本项目只打包小米接入链路，EasyNVR 作为外部依赖，通过文档指导手动添加 ONVIF 设备。

## 关键风险

- 小米摄像头支持情况依赖 go2rtc 的 `xiaomi://` 源，不是所有型号都支持。
- 多路同时拉取小米源流可能导致卡顿，建议 EasyNVR 只拉 `mi_cam_rec`。
- `.env` 包含账号和 token，不要分享。
- go2rtc API 默认在局域网可访问，建议只在可信内网部署。
