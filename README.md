# 小米摄像头接入 EasyNVR 项目链

本项目把一台小米摄像头整理成可分享、可复用的 Docker Compose 项目链：

1. `go2rtc-xiaomi` 从小米接口导出 RTSP。
2. `xiaomi-onvif-ptz-bridge` 把 RTSP 和 PTZ 控制桥接成 ONVIF。
3. EasyNVR 通过 ONVIF 添加摄像头并录像。
4. `xiaomi-record-fixer` 离线修复 EasyNVR 录制出的 MP4 音频时间轴。

EasyNVR 本体不包含在本项目里。请先在 NAS、服务器或其他机器上安装并运行 EasyNVR。

## 重要原则

- 不要让多个系统同时拉小米源流。小米 RTSP 是通过 go2rtc 从小米接口导出的，多路拉流容易导致卡顿。
- EasyNVR 只添加 ONVIF 设备，最终只拉 `mi_cam_rec` 这一条录制流。
- 录像修复服务是离线文件处理，`network_mode: none`，不会再拉摄像头实时流。
- `.env` 里有小米账号、DID、passToken、内网 IP 等敏感信息，不要分享。

## 目录说明

```text
xiaomi-easynvr-onvif/
├── app/
│   ├── app.py                 # ONVIF + PTZ 桥接服务
│   └── record_fixer.py        # EasyNVR 录像修复服务
├── docs/
│   ├── project-background.md  # 项目背景、链路设计和边界
│   ├── setup-from-zero.md     # 从获取参数到运行成功的完整教程
│   ├── camera-support.md      # 小米摄像头支持性查证
│   ├── easynvr.md             # EasyNVR 接入教程
│   ├── security.md            # 脱敏与分享检查清单
│   └── troubleshooting.md     # 常见问题排查
├── generated/go2rtc/          # 运行时生成 go2rtc.yaml，包含敏感 token
├── state/                     # 录像修复状态文件
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── .gitignore
```

## 准备信息

如果是第一次部署，建议先按 [docs/setup-from-zero.md](docs/setup-from-zero.md) 一步一步做。  
如果还不确定摄像头型号是否支持，先看 [docs/camera-support.md](docs/camera-support.md)。

请先准备以下信息：

- NAS 或服务器 IP：例如 `192.168.1.10`
- 小米摄像头局域网 IP：例如 `192.168.1.50`
- 小米账号 `user_id`
- 小米摄像头 `did`
- 小米摄像头型号：例如 `chuangmi.camera.029a02`
- go2rtc Xiaomi `passToken`：形如 `V1:...`
- EasyNVR 中该摄像头的录像目录

`passToken` 可以从你已有的 go2rtc 小米配置里复制，格式通常类似：

```yaml
xiaomi:
  "123456789": "V1:replace_with_your_xiaomi_pass_token"
```

## 快速开始

进入项目目录：

```bash
cd /volume2/Share/xiaomi-easynvr-onvif
```

复制环境变量模板：

```bash
cp .env.example .env
```

编辑 `.env`，至少改这些字段：

```env
NAS_HOST=192.168.1.10
XIAOMI_USER_ID=123456789
XIAOMI_PASS_TOKEN=V1:replace_with_your_xiaomi_pass_token
XIAOMI_REGION=cn
XIAOMI_DID=123456789
XIAOMI_LOCAL_IP=192.168.1.50
XIAOMI_MODEL=chuangmi.camera.029a02
ONVIF_PUBLIC_HOST=192.168.1.10
RTSP_URL=rtsp://192.168.1.10:8554/mi_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=mi_cam
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/channel_id/profile_1
```

首次启动：

```bash
docker compose up -d --build
```

查看状态：

```bash
docker compose ps
docker compose logs --tail 80 go2rtc-xiaomi
docker compose logs --tail 80 xiaomi-onvif-ptz-bridge
docker compose logs --tail 80 xiaomi-record-fixer
```

如果只是想用模板校验 compose 文件，而还没有创建 `.env`，可以执行：

```bash
ENV_FILE=.env.example docker compose --env-file .env.example config
```

## 运行端口

默认端口如下：

| 服务 | 端口 | 用途 |
| --- | --- | --- |
| go2rtc API | `1984` | 截图、调试、Web 页面 |
| go2rtc RTSP | `8554` | EasyNVR 最终拉流来源 |
| go2rtc WebRTC | `8555` | 可选调试 |
| ONVIF 桥接 | `18080` | EasyNVR 添加 ONVIF 设备 |

如果这些端口已被占用，请在 `.env` 中修改对应端口，并同步修改 `RTSP_URL`、`SNAPSHOT_URL`。

## EasyNVR 添加方式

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
- 录像能生成到 EasyNVR 的通道目录。

通道目录通常类似：

```text
/path/to/easynvr_rec/<channel_id>/profile_1
```

确认目录后，把 `.env` 的 `EASYNVR_RECORD_PATH` 改成这个 `profile_1` 目录，然后重启录像修复服务：

```bash
docker compose up -d xiaomi-record-fixer
```

## 录像修复逻辑

小米流经 go2rtc 和 EasyNVR 录制后，可能出现音频时间轴异常，表现为：

- EasyNVR 页面显示的视频时长约为实际两倍。
- 播放到约 1 分钟后卡住。
- 需要重新打开录像才能继续播放下一段。

`xiaomi-record-fixer` 会扫描 EasyNVR 的 MP4 文件，稳定后再处理：

- 视频轨保持复制，不改变 HEVC 编码和分辨率。
- 音频重新整理为 AAC。
- 保留音频，修正音频时间轴。
- 断裂片段修复失败时记录签名，不会反复抛异常或刷日志。

默认策略：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PROCESS_EXISTING` | `false` | 是否处理服务启动前已有录像 |
| `SCAN_INTERVAL_SECONDS` | `10` | 扫描间隔 |
| `MIN_STABLE_AGE_SECONDS` | `45` | 文件最后修改超过该时间才处理 |
| `MAX_LOOKBACK_HOURS` | `12` | 常驻模式只回看最近多少小时 |

如果要一次性补修历史录像，可以临时执行：

```bash
docker compose run --rm \
  -e RUN_ONCE=true \
  -e PROCESS_EXISTING=true \
  xiaomi-record-fixer
```

## 验证命令

健康检查：

```bash
curl -s http://127.0.0.1:18080/health
```

go2rtc 截图：

```bash
curl -o snapshot.jpg "http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam"
```

RTSP 拉流测试：

```bash
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -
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

## 日志窗口

三个服务都使用 Docker `json-file` 滚动日志：

```yaml
max-size: "10m"
max-file: "3"
```

每个容器最多保留约 30MB 日志，避免长期运行后日志文件无限增长。

## 停止和更新

停止：

```bash
docker compose down
```

重新构建并启动：

```bash
docker compose up -d --build
```

仅重启录像修复：

```bash
docker compose restart xiaomi-record-fixer
```

## 分享前检查

分享给朋友前，请确认：

- 没有 `.env` 文件。
- 没有 `generated/go2rtc/go2rtc.yaml`。
- 没有 `state/state.json`。
- 没有真实录像文件。
- 文档中没有你的真实 IP、user_id、did、passToken。

可以执行：

```bash
find . -maxdepth 4 -type f | sort
```

再按 `docs/security.md` 做一次检查。
