# 常见问题排查

## go2rtc 启动失败

查看日志：

```bash
docker compose logs --tail 120 go2rtc-xiaomi
```

重点检查：

- `.env` 是否存在。
- `XIAOMI_USER_ID` 是否正确。
- `XIAOMI_PASS_TOKEN` 是否完整，通常以 `V1:` 开头。
- `XIAOMI_REGION` 是否正确，国内账号通常是 `cn`。
- `XIAOMI_LOCAL_IP` 是否能从 NAS 访问。

## RTSP 无画面

测试：

```bash
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/mi_cam_rec -f null -
```

如果失败：

- 确认 go2rtc 日志没有认证失败。
- 确认摄像头和 NAS 在同一局域网。
- 确认没有多个系统同时拉小米源流。
- 临时停止 EasyNVR 后再测试，排除多路拉流导致的卡顿。

## EasyNVR 添加 ONVIF 失败

检查 ONVIF 服务：

```bash
curl -s http://127.0.0.1:18080/health
```

检查监听端口：

```bash
ss -ltnp 'sport = :18080'
```

如果 EasyNVR 和本项目不在同一台机器：

- `.env` 的 `ONVIF_PUBLIC_HOST` 必须填写 EasyNVR 能访问到的 IP。
- 防火墙必须放行 `ONVIF_HTTP_PORT`。

## EasyNVR 有画面但无法 PTZ

检查桥接日志：

```bash
docker compose logs --tail 120 xiaomi-onvif-ptz-bridge
```

常见原因：

- `XIAOMI_PASS_TOKEN` 已失效。
- `XIAOMI_DID` 填错。
- `XIAOMI_MODEL` 填错。
- 摄像头本地 IP 变化。

可以给摄像头在路由器中绑定固定 IP。

## 录像仍然播放到 1 分钟卡住

先确认 EasyNVR 使用的是录制流：

```env
RTSP_URL=rtsp://<NAS_HOST>:8554/mi_cam_rec
```

再确认录像修复服务挂载到正确目录：

```bash
docker compose logs --tail 120 xiaomi-record-fixer
```

如果日志一直没有扫描文件：

- `EASYNVR_RECORD_PATH` 可能不是该摄像头的 `profile_1` 目录。
- EasyNVR 还没有生成稳定 MP4 文件。
- 文件最后修改时间未超过 `MIN_STABLE_AGE_SECONDS`。

## 断裂片段反复失败

新版 `record_fixer.py` 会记录失败片段签名：

- 同一个文件大小和修改时间不会反复重试。
- 文件被 EasyNVR 继续写入或人工替换后，签名变化，会重新尝试。

状态文件位置：

```text
state/state.json
```

如果你想强制重新扫描，可以临时执行：

```bash
docker compose run --rm \
  -e RUN_ONCE=true \
  -e PROCESS_EXISTING=true \
  -e FORCE_RESCAN=true \
  xiaomi-record-fixer
```

## 日志文件过大

本项目的三个容器都设置了 Docker 日志滚动：

```yaml
max-size: "10m"
max-file: "3"
```

如果仍然看到宿主机日志占用异常，检查是否存在旧容器遗留日志：

```bash
docker ps -a
docker inspect <container_name> --format '{{.LogPath}}'
```

确认后再清理旧容器。
