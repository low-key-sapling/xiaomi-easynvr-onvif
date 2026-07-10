# 脱敏与分享检查

分享本项目时，必须确认没有包含个人账号、内网拓扑和录像数据。

## 敏感信息清单

以下内容都属于敏感信息：

- 小米账号 `user_id`
- 小米 `passToken`
- 摄像头 `did`
- 摄像头局域网 IP
- NAS / 服务器局域网 IP
- EasyNVR 真实通道 ID
- EasyNVR 真实录像目录
- 任何真实录像文件
- `generated/go2rtc/go2rtc.yaml`
- `state/state.json`

## 不要分享的文件

这些文件不应出现在分享包中：

```text
.env
generated/go2rtc/go2rtc.yaml
state/state.json
records/
*.log
```

项目已通过 `.gitignore` 忽略这些内容，但压缩分享前仍建议人工检查。

## 分享前检查命令

列出所有文件：

```bash
find . -maxdepth 5 -type f | sort
```

检查常见敏感关键字：

```bash
grep -RIn \
  -e 'V1:' \
  -e 'passToken' \
  -e 'XIAOMI_PASS_TOKEN=.*[^example]' \
  -e 'did=' \
  -e 'easynvr_rec/.*/profile_1' \
  .
```

如果命令输出包含真实值，请先删除或替换后再分享。

## 推荐分享方式

推荐分享这些内容：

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

不推荐直接分享当前运行中的工作目录压缩包，除非已经确认没有 `.env` 和运行时生成文件。

## 接收方需要自己填写

朋友拿到项目后，需要自己复制并填写：

```bash
cp .env.example .env
```

每个人的 `.env` 都应只保存在自己的机器上，不应回传给你，也不应提交到 Git 仓库。
