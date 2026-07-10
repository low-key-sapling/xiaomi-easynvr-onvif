# EasyNVR 接入教程

本项目不打包 EasyNVR。请先安装并启动 EasyNVR，然后把本项目暴露出的 ONVIF 设备添加进去。

## 1. 启动项目链

先确认 `.env` 已配置：

```bash
cd /volume2/Share/xiaomi-easynvr-onvif
cp .env.example .env
```

编辑 `.env` 后启动：

```bash
docker compose up -d --build
```

确认服务状态：

```bash
docker compose ps
```

需要看到：

- `xiaomi-go2rtc` 运行中。
- `xiaomi-onvif-ptz-bridge` 运行中。
- `xiaomi-record-fixer` 运行中。

## 2. 检查 ONVIF 桥接

本机检查：

```bash
curl -s http://127.0.0.1:18080/health
```

局域网其他机器检查：

```bash
curl -s http://<NAS_HOST>:18080/health
```

如果访问失败，请检查：

- `.env` 中 `ONVIF_HTTP_PORT` 是否被占用。
- 防火墙是否放行该端口。
- Docker 是否允许 `network_mode: host`。

## 3. EasyNVR 添加设备

在 EasyNVR 后台手动添加：

| 字段 | 填写 |
| --- | --- |
| 协议 | ONVIF |
| IP / 地址 | `.env` 的 `ONVIF_PUBLIC_HOST` |
| 端口 | `.env` 的 `ONVIF_HTTP_PORT` |
| 用户名 | 任意值或留空 |
| 密码 | 任意值或留空 |

添加后 EasyNVR 会通过 ONVIF 请求 `GetStreamUri`，桥接服务会返回：

```text
rtsp://<NAS_HOST>:8554/mi_cam_rec
```

## 4. 录像设置

建议：

- 录像切片：60 秒。
- 只保留一条小米摄像头流。
- 不要在 EasyNVR 里重复添加同一台小米摄像头。
- 不要同时让其他 NVR、播放器长期拉 `mi_cam` 或 `mi_cam_rec`。

## 5. 找到录像目录

EasyNVR 录制一段视频后，找到对应通道目录。常见结构：

```text
easynvr_rec/
└── <channel_id>/
    └── profile_1/
        └── 20260519/
            ├── 20260519090036-60000.mp4
            └── 20260519090136-60000.mp4
```

把 `profile_1` 的绝对路径填入 `.env`：

```env
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/<channel_id>/profile_1
```

然后应用：

```bash
docker compose up -d xiaomi-record-fixer
```

## 6. 验证录像修复

查看修复日志：

```bash
docker compose logs --tail 80 xiaomi-record-fixer
```

正常会看到：

```text
发现小米音频时间轴异常: ...
已修复: ... video=59.956s audio=60.128s
```

抽样校验 MP4：

```bash
ffmpeg -hide_banner -i /path/to/easynvr_rec/<channel_id>/profile_1/20260519/example.mp4
```

应保留：

- 视频：HEVC，原分辨率。
- 音频：AAC。
- 时长：约 60 秒。

## 7. 推荐部署拓扑

```text
小米摄像头
  ↓
go2rtc-xiaomi
  ├─ RTSP: rtsp://NAS:8554/mi_cam_rec
  └─ Snapshot: http://NAS:1984/api/frame.jpeg?src=mi_cam
  ↓
xiaomi-onvif-ptz-bridge
  └─ ONVIF: http://NAS:18080/onvif/device_service
  ↓
EasyNVR
  ↓
xiaomi-record-fixer 离线修复录像文件
```
