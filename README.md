# 小米摄像头接入 EasyNVR

本项目只负责两件事：

1. `xiaomi-onvif-ptz-bridge`：把已有 `go2rtc` 输出的 RTSP 和截图地址封装成 ONVIF 设备，供 EasyNVR 接入并调用 PTZ。
2. `xiaomi-record-fixer`：离线修复 EasyNVR 录制出的 MP4 音频时间轴。

本项目**不负责启动 `go2rtc`**。你需要先有一个已经运行的外部 `go2rtc`，并且它的配置目录中已经存在 `go2rtc.yaml`。

## 架构

```text
外部 go2rtc -> RTSP / snapshot
                 |
                 v
xiaomi-onvif-ptz-bridge -> ONVIF -> EasyNVR
                 |
                 v
        xiaomi-record-fixer -> 修复 EasyNVR 录像文件
```

## 目录

```text
xiaomi-easynvr-onvif/
├── app/
│   ├── app.py
│   └── record_fixer.py
├── docs/
├── state/
├── Dockerfile
├── docker-compose.yml
├── docker-compose.yml.bak
└── .env.example
```

`docker-compose.yml.bak` 仅作为历史参考，主入口是 `docker-compose.yml`。

`docs/` 目录下的部分长文档仍保留历史方案说明；如果与当前仓库配置冲突，以 `docker-compose.yml`、`.env.example` 和本 README 为准。

## 前提

开始前请确认：

- 外部 `go2rtc` 已经在运行。
- 外部 `go2rtc` 的配置目录中有 `go2rtc.yaml`。
- `go2rtc` 已经能输出你要给 EasyNVR 使用的 RTSP 流和截图地址。
- EasyNVR 已经安装在其他机器或同机环境中。

当前桥接服务默认依赖这些外部资源：

- RTSP：`RTSP_URL`
- 截图：`SNAPSHOT_URL`
- 小米账号 token：
  - 优先使用环境变量 `XIAOMI_PASS_TOKEN`
  - 如果未设置，则从 `/config/go2rtc.yaml` 中按 `XIAOMI_USER_ID` 查找

## 快速开始

复制环境变量模板：

```bash
cp .env.example .env
```

编辑 `.env`，至少确认这些字段：

```env
GO2RTC_CONFIG_DIR=/path/to/go2rtc/config
XIAOMI_USER_ID=123456789
XIAOMI_PASS_TOKEN=V1:replace_with_your_xiaomi_pass_token
XIAOMI_DID=123456789
XIAOMI_LOCAL_IP=192.168.1.50
XIAOMI_MODEL=chuangmi.camera.029a02
ONVIF_PUBLIC_HOST=192.168.1.10
RTSP_URL=rtsp://192.168.1.10:8554/livingroom_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=livingroom_cam
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/channel_id/profile_1
```

说明：

- `GO2RTC_CONFIG_DIR` 必须是宿主机上的目录，且目录中包含 `go2rtc.yaml`。
- `RTSP_URL` 和 `SNAPSHOT_URL` 应该指向外部 `go2rtc` 实际可访问的地址。
- `EASYNVR_RECORD_PATH` 是 EasyNVR 某个通道下的 `profile_1` 目录。

启动：

```bash
docker compose up -d --build
```

查看服务状态：

```bash
docker compose ps
docker compose logs --tail 80 xiaomi-onvif-ptz-bridge
docker compose logs --tail 80 xiaomi-record-fixer
```

如果只是校验模板，而还没有创建 `.env`：

```bash
ENV_FILE=.env.example docker compose --env-file .env.example config
```

## Compose 服务

主 Compose 只包含两个服务：

- `xiaomi-onvif-ptz-bridge`
- `xiaomi-record-fixer`

其中：

- 桥接服务使用 host 网络，向 EasyNVR 提供 ONVIF 能力。
- 修复服务不联网，只处理挂载进来的录像目录。

## ONVIF 接入 EasyNVR

在 EasyNVR 中手动添加设备：

| 字段 | 值 |
| --- | --- |
| 协议 | ONVIF |
| 地址 | `.env` 中的 `ONVIF_PUBLIC_HOST` |
| 端口 | `.env` 中的 `ONVIF_HTTP_PORT`，默认 `18080` |
| 用户名/密码 | 当前桥接服务不校验，可留空；如果 EasyNVR 必填，可随意填写 |

添加后先确认：

- EasyNVR 可以预览画面。
- 云台控制可以左、右、上、下移动。
- EasyNVR 能正常生成录像文件。

确认通道目录后，把 `.env` 中的 `EASYNVR_RECORD_PATH` 指向对应的 `profile_1` 目录。

如果只想重启录像修复服务：

```bash
docker compose up -d xiaomi-record-fixer
```

## 录像修复

`xiaomi-record-fixer` 用来处理 EasyNVR 录制的 MP4 文件，目标是修正音频时间轴异常。

常见现象：

- 页面显示视频时长接近实际两倍。
- 播放约 1 分钟后卡住。
- 需要重新打开录像才能继续播放下一段。

默认策略：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PROCESS_EXISTING` | `false` | 是否处理服务启动前已有录像 |
| `SCAN_INTERVAL_SECONDS` | `10` | 扫描间隔 |
| `MIN_STABLE_AGE_SECONDS` | `45` | 文件最后修改超过该时间才处理 |
| `MAX_LOOKBACK_HOURS` | `12` | 常驻模式只回看最近多少小时 |

如果要一次性补修历史录像：

```bash
docker compose run --rm \
  -e RUN_ONCE=true \
  -e PROCESS_EXISTING=true \
  xiaomi-record-fixer
```

## 验证

桥接健康检查：

```bash
curl -s http://127.0.0.1:18080/health
```

RTSP 拉流测试：

```bash
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/livingroom_cam_rec -f null -
```

录像文件校验：

```bash
ffmpeg -hide_banner -i /path/to/easynvr_rec/channel_id/profile_1/20260519/example.mp4
```

期望看到类似：

```text
Video: hevc, 2304x1296
Audio: aac, 8000 Hz, mono
Duration: 00:01:00
```

## 日志与状态

两个容器都使用 Docker `json-file` 滚动日志：

```yaml
max-size: "10m"
max-file: "3"
```

本地目录用途：

- `./logs/bridge`：桥接服务日志
- `./logs/fixer`：录像修复服务日志
- `./state`：录像修复状态文件

## 停止与更新

停止：

```bash
docker compose down
```

重新构建并启动：

```bash
docker compose up -d --build
```

## 分享前检查

分享仓库或打包项目之前，请确认：

- 没有 `.env`
- 没有 `logs/`
- 没有 `state/state.json`
- 没有任何真实的小米账号、passToken、DID、内网 IP
