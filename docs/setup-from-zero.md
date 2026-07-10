# 从零配置到运行

这份文档给第一次部署的朋友使用，目标是从空项目目录一路配置到 EasyNVR 能预览、录像、回放。

## 0. 前置条件

需要准备：

- 一台可以运行 Docker Compose 的 NAS、Linux 服务器或软路由。
- 已经在同一局域网内联网的小米摄像头。
- 已安装并能正常访问的 EasyNVR。
- 小米账号能在米家 App 中看到这台摄像头。
- 局域网内不要同时有多个系统长期拉这台小米摄像头。

## 1. 确认摄像头是否值得尝试

先看 [camera-support.md](camera-support.md)。

如果你的型号在 `Supported` 列表里，可以继续。  
如果在 `Not supported` 列表里，不建议继续。  
如果不在列表里，只能实测；go2rtc issue #1982 说明 2020 年之后生产的摄像头大概率可用。

## 2. 获取 NAS / 服务器 IP

在部署机器上执行：

```bash
hostname -I
```

选择 EasyNVR 能访问到的局域网 IP，填入：

```env
NAS_HOST=192.168.1.10
ONVIF_PUBLIC_HOST=192.168.1.10
RTSP_URL=rtsp://192.168.1.10:8554/mi_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=mi_cam
```

## 3. 获取摄像头局域网 IP

推荐方式：

1. 在路由器 DHCP 客户端列表里找摄像头。
2. 在米家 App 设备信息中查看网络信息。
3. 使用局域网扫描工具，例如 `arp-scan`。

拿到后填入：

```env
XIAOMI_LOCAL_IP=192.168.1.50
```

建议在路由器中给摄像头绑定固定 IP，避免重启后 IP 变化。

## 4. 获取小米 user_id

常见方式：

- 从已有 go2rtc 小米配置中复制。
- 从米家相关抓包、登录工具或你已经生成的 go2rtc 配置中获取。

填入：

```env
XIAOMI_USER_ID=123456789
```

注意：`user_id` 不是手机号，也不是米家昵称。

## 5. 获取 DID 和型号

`DID` 是小米设备 ID，`XIAOMI_MODEL` 是设备型号，例如：

```env
XIAOMI_DID=123456789
XIAOMI_MODEL=chuangmi.camera.029a02
```

常见获取方式：

- 从已有 go2rtc `xiaomi://...did=...&model=...` 配置中复制。
- 从米家设备调试信息、Home Assistant 小米集成、miio / python-miio 类工具中查看。
- 如果你已经能在 go2rtc 里添加小米源，go2rtc 日志或配置里通常会出现 `did` 和 `model`。

## 6. 获取 passToken

`XIAOMI_PASS_TOKEN` 是最敏感的字段，格式通常类似：

```env
XIAOMI_PASS_TOKEN=V1:replace_with_your_xiaomi_pass_token
```

推荐来源：

1. 已经能工作的 go2rtc 小米配置：

   ```yaml
   xiaomi:
     "123456789": "V1:replace_with_your_xiaomi_pass_token"
   ```

2. go2rtc 小米源登录流程生成的配置。

不要把真实 token 发给别人，也不要提交到 Git。

## 7. 创建 .env

进入项目目录：

```bash
cd /volume2/Share/xiaomi-easynvr-onvif
cp .env.example .env
```

编辑 `.env`，至少确认这些字段：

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
```

暂时可以把录像目录设为一个存在的空目录，等 EasyNVR 生成真实通道目录后再改：

```env
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/channel_id/profile_1
```

## 8. 启动项目

```bash
docker compose up -d --build
```

查看容器：

```bash
docker compose ps
```

查看日志：

```bash
docker compose logs --tail 80 go2rtc-xiaomi
docker compose logs --tail 80 xiaomi-onvif-ptz-bridge
docker compose logs --tail 80 xiaomi-record-fixer
```

## 9. 验证 go2rtc

打开：

```text
http://NAS_HOST:1984
```

或测试截图：

```bash
curl -o snapshot.jpg "http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam"
```

测试 RTSP：

```bash
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -
```

如果 RTSP 不通，先不要继续添加 EasyNVR，先排查 go2rtc。

## 10. 验证 ONVIF 桥接

```bash
curl -s http://127.0.0.1:18080/health
```

应返回健康信息。然后在 EasyNVR 添加：

| 字段 | 填写 |
| --- | --- |
| 协议 | ONVIF |
| 地址 | `ONVIF_PUBLIC_HOST` |
| 端口 | `ONVIF_HTTP_PORT`，默认 `18080` |
| 用户名/密码 | 可留空；如果 EasyNVR 必填，可任意填写 |

## 11. 设置 EasyNVR 录像

建议：

- 切片：60 秒。
- 只添加一次这台摄像头。
- 不要让其他服务长期拉 `mi_cam` 或 `mi_cam_rec`。

录制一段后，找到通道目录：

```text
easynvr_rec/<channel_id>/profile_1
```

把 `.env` 改成真实路径：

```env
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/<channel_id>/profile_1
```

重新应用修复服务：

```bash
docker compose up -d xiaomi-record-fixer
```

## 12. 验证录像修复

查看日志：

```bash
docker compose logs --tail 120 xiaomi-record-fixer
```

正常会看到：

```text
发现小米音频时间轴异常: ...
已修复: ... video=59.956s audio=60.128s
```

抽样检查录像：

```bash
ffmpeg -hide_banner -i /path/to/easynvr_rec/<channel_id>/profile_1/20260519/example.mp4
```

期望：

- 视频仍是原编码和原分辨率。
- 音频存在，通常为 AAC。
- 时长约 60 秒。

## 13. 分享给别人前

请删除或不要包含：

```text
.env
generated/go2rtc/go2rtc.yaml
state/state.json
records/
```

再按 [security.md](security.md) 检查一次。
