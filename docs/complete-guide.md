# 小米摄像头接入 EasyNVR 完整指南

## 目录

1. [项目介绍](#项目介绍)
2. [系统架构](#系统架构)
3. [前置条件](#前置条件)
4. [安装部署](#安装部署)
5. [配置说明](#配置说明)
6. [EasyNVR 部署](#easynvr-部署)
7. [使用说明](#使用说明)
8. [常见问题](#常见问题)
9. [安全注意事项](#安全注意事项)
10. [镜像构建](#镜像构建)
11. [端口速查](#端口速查)
12. [快速命令参考](#快速命令参考)
13. [复用已有 go2rtc](#复用已有-go2rtc)
14. [go2rtc 配置说明](#go2rtc-配置说明)
15. [免费 NVR 替代方案](#免费-nvr-替代方案)
16. [EasyNVR 配置排查](#easynvr-配置排查)
17. [录像修复 - 扫描历史文件](#录像修复---扫描历史文件)

---

## 项目介绍

### 什么是本项目

本项目是一个**小米摄像头接入 EasyNVR 的解决方案**，通过 Docker Compose 部署，将小米摄像头转换为标准 ONVIF 设备，让 EasyNVR 能够像管理普通摄像头一样管理小米摄像头。

### 为什么需要本项目

部分小米摄像头不直接支持标准 ONVIF/RTSP 协议，常规 NVR 无法直接添加。本项目解决了这个问题：

- 小米摄像头 → go2rtc → RTSP 流 → ONVIF 桥接 → EasyNVR
- 支持云台控制（PTZ）
- 自动修复录像音频时间轴问题

### 核心功能

| 功能 | 说明 |
|------|------|
| 视频流获取 | 从小米摄像头获取 RTSP 视频流 |
| ONVIF 桥接 | 将 RTSP 和 PTZ 控制包装成标准 ONVIF 设备 |
| 云台控制 | 支持上下左右方向控制 |
| 录像修复 | 修复 EasyNVR 录制的 MP4 音频时间轴异常 |
| Docker 部署 | 一键部署，简单易用 |

---

## 系统架构

### 数据流

```
小米摄像头
    ↓
go2rtc-xiaomi (从小米接口获取视频)
    ↓
RTSP 流: rtsp://NAS:8554/mi_cam_rec
    ↓
xiaomi-onvif-ptz-bridge (ONVIF + PTZ 桥接)
    ↓
ONVIF 设备: http://NAS:18080/onvif/device_service
    ↓
EasyNVR (添加 ONVIF 设备并录像)
    ↓
xiaomi-record-fixer (离线修复录像文件)
```

### 服务说明

| 服务 | 镜像 | 功能 |
|------|------|------|
| go2rtc-xiaomi | alexxit/go2rtc:latest | 从小米接口获取视频，输出 RTSP 流 |
| xiaomi-onvif-ptz-bridge | 自定义镜像 | ONVIF 桥接，PTZ 控制转发 |
| xiaomi-record-fixer | 自定义镜像 | 修复录像音频时间轴 |

### 端口说明

| 服务 | 端口 | 用途 |
|------|------|------|
| go2rtc API | 1984 | Web 界面、截图、调试 |
| go2rtc RTSP | 8554 | EasyNVR 拉流来源 |
| go2rtc WebRTC | 8555 | 可选调试 |
| ONVIF 桥接 | 18080 | EasyNVR 添加 ONVIF 设备 |

---

## 前置条件

### 硬件要求

- 一台可以运行 Docker 的设备（NAS、Linux 服务器、Windows/Mac 电脑）
- 小米摄像头（2020 年后生产的型号大概率支持）
- 网络环境：设备和摄像头在同一局域网

### 软件要求

- Docker 和 Docker Compose
- EasyNVR（需要单独部署）

### 小米账号信息

需要准备以下信息：

| 信息 | 说明 | 获取方式 |
|------|------|----------|
| XIAOMI_USER_ID | 小米账号 ID | 米家 App、go2rtc 配置 |
| XIAOMI_PASS_TOKEN | 认证 token | go2rtc 配置，格式 `V1:...` |
| XIAOMI_DID | 摄像头设备 ID | 米家 App、go2rtc 配置 |
| XIAOMI_MODEL | 摄像头型号 | 米家 App、go2rtc 配置 |
| XIAOMI_LOCAL_IP | 摄像头局域网 IP | 路由器、米家 App |

### 摄像头兼容性

支持的型号（示例）：

| 名称 | 型号 |
|------|------|
| Mi 360 Home Security Camera 2K | chuangmi.camera.029a02 |
| Xiaomi Smart Camera C400 | chuangmi.camera.039a04 |
| Xiaomi Smart Camera C200 | chuangmi.camera.046c04 |
| Xiaomi Smart Camera C500 Pro | chuangmi.camera.061a03 |

完整支持列表请参考：https://github.com/AlexxIT/go2rtc/issues/1982

---

## 安装部署

### 方式一：Docker Compose 部署（推荐）

#### 1. 获取项目

```bash
# 克隆项目
git clone <项目地址>
cd xiaomi-easynvr-onvif

# 或者下载项目文件
```

#### 2. 配置环境变量

```bash
# 复制配置模板
cp .env.example .env

# 编辑配置文件
nano .env
```

#### 3. 填写配置

编辑 `.env` 文件，至少填写以下内容：

```env
# 基础配置
TZ=Asia/Shanghai
NAS_HOST=192.168.1.10  # 你的设备 IP

# 小米账号配置
XIAOMI_USER_ID=123456789
XIAOMI_PASS_TOKEN=V1:replace_with_your_xiaomi_pass_token
XIAOMI_REGION=cn
XIAOMI_DID=123456789
XIAOMI_LOCAL_IP=192.168.1.50  # 摄像头 IP
XIAOMI_MODEL=chuangmi.camera.029a02

# ONVIF 配置
ONVIF_PUBLIC_HOST=192.168.1.10
RTSP_URL=rtsp://192.168.1.10:8554/mi_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=mi_cam

# EasyNVR 录像目录（先随便填，后面再改）
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/channel_id/profile_1
```

#### 4. 启动服务

```bash
# 构建并启动
docker compose up -d --build

# 查看状态
docker compose ps

# 查看日志
docker compose logs --tail 80 go2rtc-xiaomi
docker compose logs --tail 80 xiaomi-onvif-ptz-bridge
docker compose logs --tail 80 xiaomi-record-fixer
```

### 方式二：直接运行（不使用 Docker）

#### 1. 安装依赖

```bash
# Debian/Ubuntu
apt update
apt install python3 python3-pip ffmpeg

# Alpine
apk add python3 py3-pip ffmpeg

# macOS
brew install python3 ffmpeg

# 安装 Python 依赖
pip3 install cryptography
```

#### 2. 运行服务

```bash
# 运行 ONVIF 桥接服务
python3 app/app.py

# 运行录像修复服务（另一个终端）
python3 app/record_fixer.py
```

---

## 配置说明

### 环境变量详解

#### 基础配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| TZ | Asia/Shanghai | 时区 |
| NAS_HOST | 192.168.1.10 | 设备 IP 地址 |

#### 小米账号配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| XIAOMI_USER_ID | - | 小米账号 ID |
| XIAOMI_PASS_TOKEN | - | 认证 token，格式 `V1:...` |
| XIAOMI_REGION | cn | 区域，国内为 cn |
| XIAOMI_DID | - | 摄像头设备 ID |
| XIAOMI_LOCAL_IP | - | 摄像头局域网 IP |
| XIAOMI_MODEL | - | 摄像头型号 |

#### go2rtc 配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| GO2RTC_API_PORT | 1984 | API 端口 |
| GO2RTC_RTSP_PORT | 8554 | RTSP 端口 |
| GO2RTC_WEBRTC_PORT | 8555 | WebRTC 端口 |
| GO2RTC_MAIN_STREAM_NAME | mi_cam | 主流名称 |
| GO2RTC_RECORD_STREAM_NAME | mi_cam_rec | 录制流名称 |

#### ONVIF 桥接配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| ONVIF_LISTEN_HOST | 0.0.0.0 | 监听地址 |
| ONVIF_HTTP_PORT | 18080 | HTTP 端口 |
| ONVIF_PUBLIC_HOST | 127.0.0.1 | 公网访问地址 |
| ONVIF_DEVICE_NAME | 小米云台2K版 | 设备名称 |
| RTSP_URL | rtsp://127.0.0.1:8554/mi_cam_rec | RTSP 流地址 |
| SNAPSHOT_URL | http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam | 截图地址 |

#### 录像修复配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| EASYNVR_RECORD_PATH | - | EasyNVR 录像目录 |
| PROCESS_EXISTING | false | 是否处理已有录像 |
| SCAN_INTERVAL_SECONDS | 10 | 扫描间隔（秒） |
| MIN_STABLE_AGE_SECONDS | 45 | 文件稳定时间（秒） |
| MAX_LOOKBACK_HOURS | 12 | 回看时间范围（小时） |

> 详细配置说明请参阅 [录像修复 - 扫描历史文件](#录像修复---扫描历史文件)。

---

## EasyNVR 部署

### 重要说明

**EasyNVR 是商业软件，不是免费开源项目。**

| 项目 | 信息 |
|------|------|
| 官网 | https://www.easynvr.com |
| GitHub | https://github.com/EasyNVR |
| 性质 | 商业软件（付费授权） |
| 免费版 | 5 路免费版（默认发布版本） |
| 开发商 | 安徽旭帆信息科技有限公司 |

### 价格参考

| 接入路数 | 价格 |
|----------|------|
| 150 路以内 | 50 元/路（最高 6000 元） |
| 300 路以内 | 45 元/路（最高 12000 元） |
| 600 路以内 | 40 元/路（最高 20000 元） |
| 1000 路以内 | 35 元/路（最高 30000 元） |
| 2000 路以内 | 30 元/路（最高 50000 元） |

### 授权方式

| 方式 | 说明 | 适用场景 |
|------|------|----------|
| 激活文件 | 绑定机器码，一次性授权 | 内网环境、固定服务器 |
| 联网激活 | 账号密码授权，可更换服务器 | 云服务器、需要灵活部署 |
| 加密狗 | USB 设备，即插即授权 | 物理服务器、不需要互联网 |
| 加密机 | 独立硬件，需联网供电 | 长期运行环境 |

### Docker 部署（推荐）

```bash
# 从官网下载或拉取镜像
# 官网下载地址：https://www.easynvr.com/download.html

# 或使用 Docker 镜像
docker pull easydarwin/easynvr

# 运行容器
docker run -d \
  --name easynvr \
  -p 10000:10000 \
  -p 24888:24888 \
  -p 25544:25544 \
  -p 21935:21935 \
  -v /你的录像路径:/easynvr/record \
  easydarwin/easynvr
```

### Docker Compose 部署

创建 `docker-compose-easynvr.yml`：

```yaml
version: '3'
services:
  easynvr:
    image: easydarwin/easynvr
    container_name: easynvr
    ports:
      - "10000:10000"    # Web 管理界面
      - "24888:24888"    # WebRTC
      - "25544:25544"    # RTSP
      - "21935:21935"    # RTMP
      - "15060:15060"    # GB28181 SIP
      - "30000-30500:30000-30500"  # GB28181 媒体端口
    volumes:
      - /你的录像路径:/easynvr/record
    restart: unless-stopped
```

启动：

```bash
docker compose -f docker-compose-easynvr.yml up -d
```

### 默认端口说明

| 端口 | 用途 |
|------|------|
| 10000 | Web 管理界面 |
| 24888 | WebRTC 拉流 |
| 25544 | RTSP 拉流 |
| 21935 | RTMP 推流 |
| 15060 | GB28181 SIP 端口 |
| 30000-30500 | GB28181 媒体端口 |

### 访问 EasyNVR

```bash
# 浏览器访问（注意端口是 10000，不是 8080）
http://EasyNVR_IP:10000

# 默认账号密码
用户名: admin
密码: admin
```

### 添加小米摄像头

1. 登录 EasyNVR 界面
2. 点击「设备管理」→「添加设备」
3. 填写以下信息：

| 字段 | 值 |
|------|-----|
| 协议 | ONVIF |
| 地址 | 你的设备 IP（如 192.168.1.10） |
| 端口 | 18080（本项目的 ONVIF 桥接端口） |
| 用户名 | 任意值或留空 |
| 密码 | 任意值或留空 |

4. 保存后等待连接成功
5. 在「实时预览」中查看视频

### 服务器硬件推荐配置

| 通道数 | 推荐配置 | 理论带宽 |
|--------|----------|----------|
| 50 路 | 2 核 4G 内存 | 100M |
| 100 路 | 4 核 8G 内存 | 200M |
| 200 路 | 8 核 8G 内存 | 400M |
| 500 路 | 8 核 16G 内存 | 1000M |
| 1000 路 | 8 核 32G 内存 | 1000M |

### 替代方案（如果不想付费）

如果只需要基本的视频查看和录像，可以考虑：

1. **使用 EasyNVR 免费版**（5 路以内）
2. **使用其他免费 NVR 方案**：
   - Frigate（AI 检测）
   - ZoneMinder
   - Shinobi
3. **直接用 go2rtc + 播放器**（不需要 NVR）
   ```bash
   # 直接访问 go2rtc Web 界面
   http://NAS_HOST:1984
   ```

---

## 使用说明

### 查看视频

#### 方式一：go2rtc Web 界面（推荐）

```bash
# 浏览器访问
http://NAS_HOST:1984

# 可以看到实时画面、截图、流信息
```

#### 方式二：截图

```bash
# 保存截图
curl -o snapshot.jpg "http://NAS_HOST:1984/api/frame.jpeg?src=mi_cam"

# 查看截图
open snapshot.jpg  # macOS
xdg-open snapshot.jpg  # Linux
```

#### 方式三：RTSP 流（VLC 播放器）

```bash
# 打开 VLC → 媒体 → 打开网络串流
# 输入地址：
rtsp://NAS_HOST:8554/mi_cam      # 主流
rtsp://NAS_HOST:8554/mi_cam_rec  # 录制流
```

#### 方式四：EasyNVR 界面

```bash
# 访问 EasyNVR
http://EasyNVR_IP:8080

# 在「实时预览」中查看
```

### 操控摄像机（PTZ）

#### 方式一：EasyNVR 界面（推荐）

1. 登录 EasyNVR
2. 进入「实时预览」
3. 选择小米摄像头
4. 使用云台控制按钮（上、下、左、右）

#### 方式二：HTTP 接口

```bash
# 上下左右控制
curl http://NAS_HOST:18080/ptz/up
curl http://NAS_HOST:18080/ptz/down
curl http://NAS_HOST:18080/ptz/left
curl http://NAS_HOST:18080/ptz/right

# 校准云台
curl http://NAS_HOST:18080/ptz/calibrate
```

#### 方式三：健康检查

```bash
# 检查服务状态
curl http://NAS_HOST:18080/health

# 返回示例
{"ok": true, "device": "小米云台2K版", "rtsp": "rtsp://192.168.1.10:8554/mi_cam_rec"}
```

### 录像管理

#### 查看录像

```bash
# EasyNVR 界面
http://EasyNVR_IP:8080
# 进入「录像回放」查看
```

#### 手动修复录像

```bash
# 一次性修复所有录像
docker compose run --rm \
  -e RUN_ONCE=true \
  -e PROCESS_EXISTING=true \
  xiaomi-record-fixer

# 修复指定日期的录像
docker compose run --rm \
  -e RUN_ONCE=true \
  -e TARGET_DATE=20260519 \
  xiaomi-record-fixer

# 强制重新扫描
docker compose run --rm \
  -e RUN_ONCE=true \
  -e FORCE_RESCAN=true \
  xiaomi-record-fixer
```

#### 验证录像

```bash
# 检查录像文件信息
ffmpeg -hide_banner -i /path/to/records/20260519/example.mp4

# 期望输出
Video: hevc, 2304x1296
Audio: aac, 8000 Hz, mono
Duration: 00:01:00
```

---

## 常见问题

### go2rtc 启动失败

**检查日志：**
```bash
docker compose logs --tail 120 go2rtc-xiaomi
```

**常见原因：**
- `.env` 文件不存在
- `XIAOMI_USER_ID` 错误
- `XIAOMI_PASS_TOKEN` 不完整或过期
- `XIAOMI_LOCAL_IP` 无法访问

### RTSP 无画面

**测试命令：**
```bash
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -
```

**排查步骤：**
1. 确认 go2rtc 日志没有认证失败
2. 确认摄像头和设备在同一局域网
3. 确认没有多个系统同时拉小米源流
4. 临时停止 EasyNVR 后再测试

### EasyNVR 添加 ONVIF 失败

**检查服务：**
```bash
curl -s http://127.0.0.1:18080/health
```

**检查端口：**
```bash
ss -ltnp 'sport = :18080'
```

**常见原因：**
- 端口被占用
- 防火墙未放行
- `ONVIF_PUBLIC_HOST` 配置错误

### EasyNVR 有画面但无法 PTZ

**检查日志：**
```bash
docker compose logs --tail 120 xiaomi-onvif-ptz-bridge
```

**常见原因：**
- `XIAOMI_PASS_TOKEN` 已失效
- `XIAOMI_DID` 填错
- `XIAOMI_MODEL` 填错
- 摄像头本地 IP 变化

### 录像播放卡住

**确认配置：**
```env
RTSP_URL=rtsp://<NAS_HOST>:8554/mi_cam_rec
```

**检查修复服务：**
```bash
docker compose logs --tail 120 xiaomi-record-fixer
```

**常见原因：**
- `EASYNVR_RECORD_PATH` 配置错误
- EasyNVR 还没有生成稳定 MP4 文件
- 文件最后修改时间未超过 `MIN_STABLE_AGE_SECONDS`

---

## 安全注意事项

### 敏感信息

以下信息不要分享或提交到 Git：

- 小米账号 `user_id`
- 小米 `passToken`
- 摄像头 `did`
- 局域网 IP 地址
- `.env` 文件
- `generated/go2rtc/go2rtc.yaml`
- `state/state.json`

### 分享前检查

```bash
# 列出所有文件
find . -maxdepth 5 -type f | sort

# 检查敏感关键字
grep -RIn \
  -e 'V1:' \
  -e 'passToken' \
  -e 'XIAOMI_PASS_TOKEN=.*[^example]' \
  -e 'did=' \
  .
```

### 推荐分享内容

```text
app/
docs/
generated/go2rtc/.gitkeep
state/.gitkeep
.env.example
.gitignore
Dockerfile
README.md
docker-compose.yml
```

---

## 镜像构建

### 构建镜像

**方式一：使用 docker compose（推荐）**
```bash
# 构建所有服务
docker compose build

# 构建指定服务
docker compose build xiaomi-onvif-ptz-bridge
```

**方式二：直接使用 docker build**
```bash
# 构建镜像
docker build -t xiaomi-easynvr-onvif:local .

# 查看镜像
docker images | grep xiaomi-easynvr-onvif
```

### 当前 Dockerfile

```dockerfile
FROM python:3.12-alpine

ARG HTTP_PROXY
ARG HTTPS_PROXY

RUN apk add --no-cache ffmpeg
RUN python -m pip install --no-cache-dir cryptography
```

### 优化后的 Dockerfile（多阶段构建）

```dockerfile
# 构建阶段
FROM python:3.12-alpine AS builder
RUN apk add --no-cache ffmpeg
RUN pip install --no-cache-dir cryptography

# 运行阶段
FROM python:3.12-alpine
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/bin/ffmpeg /usr/bin/ffmpeg
```

### 使用自定义镜像

```bash
# 构建并启动
docker compose up -d --build

# 仅构建不启动
docker compose build --no-cache

# 查看构建日志
docker compose build --progress=plain
```

### 导出/导入镜像

```bash
# 导出镜像
docker save xiaomi-easynvr-onvif:local > xiaomi-easynvr-onvif.tar

# 导入镜像
docker load < xiaomi-easynvr-onvif.tar
```

### 查看镜像详情

```bash
# 查看镜像大小
docker images xiaomi-easynvr-onvif:local

# 查看镜像层
docker history xiaomi-easynvr-onvif:local
```

---

## 端口速查

| 服务 | 端口 | 用途 | 访问方式 |
|------|------|------|----------|
| go2rtc API | 1984 | Web 界面、截图 | http://IP:1984 |
| go2rtc RTSP | 8554 | RTSP 流 | rtsp://IP:8554/mi_cam |
| ONVIF 桥接 | 18080 | ONVIF 设备 | http://IP:18080/onvif/device_service |
| EasyNVR | 10000 | NVR 界面 | http://IP:10000 |

---

## 快速命令参考

```bash
# 启动所有服务
docker compose up -d --build

# 查看状态
docker compose ps

# 查看日志
docker compose logs --tail 80 go2rtc-xiaomi
docker compose logs --tail 80 xiaomi-onvif-ptz-bridge
docker compose logs --tail 80 xiaomi-record-fixer

# 停止所有服务
docker compose down

# 重启服务
docker compose restart

# 仅重启录像修复
docker compose restart xiaomi-record-fixer

# 手动修复录像（详细说明请参阅 使用说明 - 录像管理）
docker compose run --rm \
  -e RUN_ONCE=true \
  -e PROCESS_EXISTING=true \
  xiaomi-record-fixer

# 健康检查
curl http://127.0.0.1:18080/health

# 截图
curl -o snapshot.jpg "http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam"

# 测试 RTSP
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -
```

---

## 复用已有 go2rtc

### 场景说明

如果你已经有独立运行的 go2rtc 容器，可以复用它，不需要再启动 `go2rtc-xiaomi` 服务。

### 步骤一：备份原配置

```bash
cp docker-compose.yml docker-compose.yml.bak
```

### 步骤二：修改 docker-compose.yml

```yaml
services:
  xiaomi-onvif-ptz-bridge:
    build:
      context: .
    image: xiaomi-easynvr-onvif:local
    container_name: xiaomi-onvif-ptz-bridge
    network_mode: host
    restart: unless-stopped
    env_file:
      - ${ENV_FILE:-.env}
    environment:
      TZ: ${TZ:-Asia/Shanghai}
      XIAOMI_CONFIG_PATH: /opt/lowkey/dockercompose/go2rtc/go2rtc.yaml  # 指向已有配置
    working_dir: /app
    command: ["python", "-u", "/app/app.py"]
    volumes:
      - ./app/app.py:/app/app.py:ro
      - /opt/lowkey/dockercompose/go2rtc:/config:ro  # 挂载已有 go2rtc 配置

  xiaomi-record-fixer:
    image: xiaomi-easynvr-onvif:local
    container_name: xiaomi-record-fixer
    network_mode: none
    restart: unless-stopped
    env_file:
      - ${ENV_FILE:-.env}
    environment:
      TZ: ${TZ:-Asia/Shanghai}
      EASYNVR_RECORD_DIR: /records
      STATE_DIR: /state
      FFMPEG_PATH: /usr/bin/ffmpeg
    working_dir: /app
    command: ["python", "-u", "/app/record_fixer.py"]
    volumes:
      - ./app/record_fixer.py:/app/record_fixer.py:ro
      - ./state:/state
      - ${EASYNVR_RECORD_PATH}:/records
```

### 步骤三：确保 go2rtc 配置正确

检查 `/opt/lowkey/dockercompose/go2rtc/go2rtc.yaml`，需要包含小米源配置：

```yaml
xiaomi:
  "YOUR_USER_ID": "V1:your_pass_token"

streams:
  mi_cam:
    - "xiaomi://YOUR_USER_ID:cn@CAMERA_LOCAL_IP?did=YOUR_DID&model=YOUR_MODEL&subtype=2"
  mi_cam_rec:
    - "ffmpeg:mi_cam#video=copy#audio=aac#raw=-af aresample=async=1000:first_pts=0"
```

### 步骤四：重启服务

```bash
docker compose up -d --build
```

---

## go2rtc 配置说明

### 流名称一致性

流名称需要在多个地方保持一致：

| 位置 | 配置项 | 示例值 |
|------|--------|--------|
| go2rtc 配置 | streams 部分 | `mi_cam` |
| .env 文件 | GO2RTC_MAIN_STREAM_NAME | `mi_cam` |
| .env 文件 | GO2RTC_RECORD_STREAM_NAME | `mi_cam_rec` |
| .env 文件 | RTSP_URL | `rtsp://IP:8554/mi_cam_rec` |
| .env 文件 | SNAPSHOT_URL | `http://IP:1984/api/frame.jpeg?src=mi_cam` |

### 自定义流名称

如果 go2rtc 中使用了自定义名称（如 `livingroom_cam`），需要同步修改：

```yaml
# go2rtc 配置
streams:
  livingroom_cam: ...
  livingroom_cam_rec: ...
```

```env
# .env 文件
GO2RTC_MAIN_STREAM_NAME=livingroom_cam
GO2RTC_RECORD_STREAM_NAME=livingroom_cam_rec
RTSP_URL=rtsp://192.168.1.10:8554/livingroom_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=livingroom_cam
```

### 完整 go2rtc 配置示例

```yaml
api:
  listen: ":1984"

rtsp:
  listen: ":8554"

webrtc:
  listen: ":8555"

streams:
  # 主流（用于预览）
  mi_cam:
    - "xiaomi://2530978659:cn@192.168.1.50?did=123456789&model=chuangmi.camera.029a02&subtype=2"
  
  # 录制流（用于录像）
  mi_cam_rec:
    - "ffmpeg:mi_cam#video=copy#audio=aac#raw=-af aresample=async=1000:first_pts=0"

xiaomi:
  "2530978659": "V1:your_full_pass_token_here"
```

---

## 免费 NVR 替代方案

如果不想使用 EasyNVR（商业软件），可以考虑以下免费方案：

### 方案一：使用 ffmpeg 直接录制

```bash
# 录制 1 小时
ffmpeg -i rtsp://127.0.0.1:8554/mi_cam_rec \
  -c copy \
  -t 3600 \
  output.mp4

# 持续录制（按小时切片）
ffmpeg -i rtsp://127.0.0.1:8554/mi_cam_rec \
  -c copy \
  -f segment \
  -segment_time 3600 \
  -segment_format mp4 \
  -strftime 1 \
  "/records/%Y%m%d/%H%M%S.mp4"
```

### 方案二：使用 crontab 定时录制

```bash
# 每小时录制一个文件
0 * * * * ffmpeg -i rtsp://127.0.0.1:8554/mi_cam_rec -c copy -t 3600 /records/$(date +\%Y\%m\%d/\%H).mp4
```

### 方案三：使用开源 NVR

| 名称 | 特点 | GitHub |
|------|------|--------|
| **Frigate** | AI 检测、支持 Google Coral | github.com/blakeblackshear/frigate |
| **Shinobi** | 现代化界面、插件丰富 | github.com/ShinobiCCTV/Shinobi |
| **ZoneMinder** | 经典老牌、功能全面 | github.com/ZoneMinder/zoneminder |
| **Viseron** | 支持 AI、轻量级 | github.com/roflcoopter/viseron |

### 方案四：直接使用 go2rtc Web 界面

> 详细使用方法请参阅 [使用说明 - 查看视频](#使用说明)。

---

## EasyNVR 配置排查

### 问题：拉取不到视频

**排查步骤：**

**1. 检查 ONVIF 桥接服务**

```bash
# 检查服务状态
docker compose ps

# 检查健康状态
curl http://127.0.0.1:18080/health

# 检查日志
docker compose logs --tail 50 xiaomi-onvif-ptz-bridge
```

**2. 检查 RTSP 流**

```bash
# 测试 RTSP 流
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -

# 测试截图
curl -o snapshot.jpg "http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam"
```

**3. 检查 go2rtc 配置**

```bash
# 查看 go2rtc 配置
cat /opt/lowkey/dockercompose/go2rtc/go2rtc.yaml

# 确认有 streams 配置
streams:
  mi_cam:
    - "xiaomi://..."
  mi_cam_rec:
    - "ffmpeg:mi_cam#video=copy#audio=aac"
```

**4. 检查网络连通性**

```bash
# 从 EasyNVR 服务器测试能否访问 ONVIF 端口
telnet 192.168.1.10 18080

# 从 EasyNVR 服务器测试能否访问 RTSP 端口
telnet 192.168.1.10 8554
```

**5. EasyNVR 添加设备配置**

> 详细添加步骤请参阅 [添加小米摄像头](#添加小米摄像头)。

### 常见问题及解决

| 问题 | 原因 | 解决 |
|------|------|------|
| ONVIF 添加失败 | 端口不通 | 检查防火墙、端口映射 |
| 有画面但无视频 | RTSP 流问题 | 检查 go2rtc 日志 |
| PTZ 无法控制 | 小米认证问题 | 检查 passToken 是否有效 |
| 录像不工作 | EasyNVR 配置 | 检查录像目录配置 |

### 查看详细日志

```bash
# go2rtc 日志（如果用独立 go2rtc）
docker logs go2rtc --tail 50

# ONVIF 桥接日志
docker compose logs -f xiaomi-onvif-ptz-bridge

# 录像修复日志
docker compose logs -f xiaomi-record-fixer
```

---

## 录像修复 - 扫描历史文件

### 环境变量说明

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `PROCESS_EXISTING` | `false` | 设为 `true` 扫描已存在的历史文件 |
| `RUN_ONCE` | `false` | 设为 `true` 扫描一次后退出 |
| `FORCE_RESCAN` | `false` | 设为 `true` 强制重新扫描（忽略已处理记录） |
| `MAX_LOOKBACK_HOURS` | `12` | 回溯时间（小时），增大可扫描更早的文件 |
| `TARGET_DATE` | 空 | 指定扫描日期，如 `20260612` |
| `TARGET_FILES` | 空 | 指定文件路径，逗号分隔 |

### 行为组合

| PROCESS_EXISTING | RUN_ONCE | 行为 |
|-----------------|----------|------|
| `false` | `false` | 持续运行，只扫新文件 |
| `false` | `true` | 扫一次新文件，退出 |
| `true` | `false` | 持续运行，扫历史+新文件 |
| `true` | `true` | 扫一次所有文件，退出 |

### 扫描历史文件（运行一次后退出）

```bash
docker run --rm \
  -e PROCESS_EXISTING=true \
  -e RUN_ONCE=true \
  -e FORCE_RESCAN=true \
  -e MAX_LOOKBACK_HOURS=8760 \
  -e EASYNVR_RECORD_DIR=/records \
  -e STATE_DIR=/state \
  -e FFMPEG_PATH=/usr/bin/ffmpeg \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/record_fixer.py:/app/record_fixer.py:ro \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/state:/state \
  -v /你的EasyNVR录像目录:/records \
  xiaomi-easynvr-onvif:local python -u /app/record_fixer.py
```

**注意：** 将 `/你的EasyNVR录像目录` 替换为实际路径。

### 扫描指定日期

```bash
docker run --rm \
  -e TARGET_DATE=20260612 \
  -e RUN_ONCE=true \
  -e FORCE_RESCAN=true \
  -e EASYNVR_RECORD_DIR=/records \
  -e STATE_DIR=/state \
  -e FFMPEG_PATH=/usr/bin/ffmpeg \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/record_fixer.py:/app/record_fixer.py:ro \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/state:/state \
  -v /你的EasyNVR录像目录:/records \
  xiaomi-easynvr-onvif:local python -u /app/record_fixer.py
```

### 扫描指定文件

```bash
docker run --rm \
  -e TARGET_FILES="/records/channel_001/profile_1/20260612/10/0001.mp4,/records/channel_001/profile_1/20260612/10/0002.mp4" \
  -e RUN_ONCE=true \
  -e EASYNVR_RECORD_DIR=/records \
  -e STATE_DIR=/state \
  -e FFMPEG_PATH=/usr/bin/ffmpeg \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/record_fixer.py:/app/record_fixer.py:ro \
  -v /opt/lowkey/dockercompose/xiaomi-onvif/state:/state \
  -v /你的EasyNVR录像目录:/records \
  xiaomi-easynvr-onvif:local python -u /app/record_fixer.py
```

### 修改 docker-compose.yml 持续扫描历史

```yaml
xiaomi-record-fixer:
  image: xiaomi-easynvr-onvif:local
  container_name: xiaomi-record-fixer
  network_mode: none
  restart: unless-stopped
  env_file:
    - ${ENV_FILE:-.env}
  environment:
    TZ: ${TZ:-Asia/Shanghai}
    EASYNVR_RECORD_DIR: /records
    STATE_DIR: /state
    FFMPEG_PATH: /usr/bin/ffmpeg
    PROCESS_EXISTING: "true"      # 启用扫描历史文件
    MAX_LOOKBACK_HOURS: "8760"    # 回溯1年
  volumes:
    - /opt/lowkey/dockercompose/xiaomi-onvif/record_fixer.py:/app/record_fixer.py:ro
    - /opt/lowkey/dockercompose/xiaomi-onvif/state:/state
    - ${EASYNVR_RECORD_PATH}:/records
```

### 查找 EasyNVR 录像目录

```bash
# 查找 EasyNVR 录像目录
docker exec easynvr find / -name "*.mp4" -type f 2>/dev/null | head -5

# 查看容器内目录结构
docker exec easynvr ls -la /easynvr/record/

# 常见录像目录结构
# /easynvr/record/channel_001/profile_1/20260612/10/0001.mp4
```

### 常见问题

| 问题 | 原因 | 解决 |
|------|------|------|
| `invalid spec: :/records` | `EASYNVR_RECORD_PATH` 未设置 | 用实际路径替换 `${EASYNVR_RECORD_PATH}` |
| 扫描不到文件 | 路径错误 | 检查录像目录路径是否正确 |
| 权限不足 | 容器用户无读取权限 | 检查目录权限 |
