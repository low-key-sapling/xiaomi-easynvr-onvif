# External go2rtc Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align Compose, env template, README, and Docker build context around the supported deployment model that reuses an existing external `go2rtc` instance.

**Architecture:** Keep the runtime architecture unchanged: one ONVIF bridge service and one recording fixer service, both built from the local Python image. Normalize host-path handling at the Compose layer, remove stale env variables and docs from the old integrated `go2rtc` mode, and add a `.dockerignore` to keep sensitive runtime artifacts out of the Docker build context.

**Tech Stack:** Docker Compose, Dockerfile, Markdown documentation, Python 3.12 syntax verification

## Global Constraints

- Keep `docker-compose.yml` focused on the external `go2rtc` deployment model only.
- Do not modify Python runtime behavior unless required for path/config consistency.
- Do not remove `docker-compose.yml.bak`; keep it as historical reference.
- Do not add new dependencies or services.
- Verification must include `docker compose --env-file .env.example config` and `python3 -m py_compile app/app.py app/record_fixer.py`.

---

### Task 1: Normalize Compose host-path handling

**Files:**
- Modify: `docker-compose.yml`

**Interfaces:**
- Consumes: `.env.example` variables `TZ`, `GO2RTC_CONFIG_DIR`, `EASYNVR_RECORD_PATH`
- Produces: a rendered Compose config where the bridge reads `/config/go2rtc.yaml` and no `/opt/lowkey/...` host path remains

- [ ] **Step 1: Confirm current bad render before editing**

Run: `ENV_FILE=.env.example docker compose --env-file .env.example config`
Expected: PASS, but rendered config still contains `/opt/lowkey/...` and `XIAOMI_CONFIG_PATH` pointing to a host path.

- [ ] **Step 2: Update the bridge environment and volume mapping**

Edit `docker-compose.yml` so that:

```yaml
services:
  xiaomi-onvif-ptz-bridge:
    environment:
      TZ: ${TZ:-Asia/Shanghai}
      XIAOMI_CONFIG_PATH: /config/go2rtc.yaml
    volumes:
      - ${GO2RTC_CONFIG_DIR}:/config:ro
      - ./logs/bridge:/app/logs
```

- [ ] **Step 3: Keep fixer service wiring unchanged except for env-template compatibility**

Ensure `xiaomi-record-fixer` still renders with:

```yaml
    environment:
      TZ: ${TZ:-Asia/Shanghai}
      EASYNVR_RECORD_DIR: /records
      STATE_DIR: /state
      FFMPEG_PATH: /usr/bin/ffmpeg
```

- [ ] **Step 4: Re-run Compose render after edit**

Run: `ENV_FILE=.env.example docker compose --env-file .env.example config`
Expected: PASS, bridge now uses `/config/go2rtc.yaml`, and no `/opt/lowkey/...` host path appears.

### Task 2: Reduce the env template to the active runtime model

**Files:**
- Modify: `.env.example`

**Interfaces:**
- Consumes: actual env usage from `docker-compose.yml`, `app/app.py`, `app/record_fixer.py`
- Produces: a minimal env template for the external `go2rtc` deployment path

- [ ] **Step 1: Keep only active variables**

Retain variables used by the bridge and fixer:

```env
TZ=Asia/Shanghai
GO2RTC_CONFIG_DIR=/path/to/go2rtc/config
XIAOMI_USER_ID=123456789
XIAOMI_PASS_TOKEN=V1:replace_with_your_xiaomi_pass_token
XIAOMI_DID=123456789
XIAOMI_LOCAL_IP=192.168.1.50
XIAOMI_MODEL=chuangmi.camera.029a02
XIAOMI_USER_AGENT=MiHome/8.0
ONVIF_LISTEN_HOST=0.0.0.0
ONVIF_HTTP_PORT=18080
ONVIF_PUBLIC_HOST=192.168.1.10
ONVIF_DEVICE_NAME=小米云台2K版
ONVIF_SERIAL=xiaomi-camera-001
ONVIF_PROFILE_TOKEN=profile_1
RTSP_URL=rtsp://192.168.1.10:8554/livingroom_cam_rec
SNAPSHOT_URL=http://192.168.1.10:1984/api/frame.jpeg?src=livingroom_cam
PTZ_ASYNC=true
MIIO_TIMEOUT=5
LOG_LEVEL=INFO
EASYNVR_RECORD_PATH=/path/to/easynvr_rec/channel_id/profile_1
PROCESS_EXISTING=false
SCAN_INTERVAL_SECONDS=10
MIN_STABLE_AGE_SECONDS=45
MAX_LOOKBACK_HOURS=12
MAX_TRACKED_FILES=2000
KEEP_TRACKED_FILES=1000
```

- [ ] **Step 2: Remove stale variables from the old integrated model**

Delete these from `.env.example`:

```env
NAS_HOST=
XIAOMI_REGION=
XIAOMI_MAIN_SUBTYPE=
GO2RTC_API_PORT=
GO2RTC_RTSP_PORT=
GO2RTC_WEBRTC_PORT=
GO2RTC_MAIN_STREAM_NAME=
GO2RTC_RECORD_STREAM_NAME=
```

- [ ] **Step 3: Add comments for required host paths**

Document that `GO2RTC_CONFIG_DIR` must point to the host directory containing `go2rtc.yaml`.

- [ ] **Step 4: Re-render Compose with the updated template**

Run: `ENV_FILE=.env.example docker compose --env-file .env.example config`
Expected: PASS with no missing variable errors.

### Task 3: Rewrite README around the external go2rtc workflow

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: updated Compose model and env template
- Produces: a README that documents only the supported external `go2rtc` deployment path

- [ ] **Step 1: Update the project description and directory tree**

Replace the old architecture description so README states:

```text
external go2rtc -> RTSP/HTTP snapshot
this project -> ONVIF PTZ bridge + EasyNVR record fixer
```

Remove references to generated local `go2rtc` config directories that are no longer part of the active workflow.

- [ ] **Step 2: Rewrite quick start**

Ensure quick start explicitly tells the user to:

1. prepare an already running external `go2rtc`
2. copy `.env.example` to `.env`
3. set `GO2RTC_CONFIG_DIR` and `EASYNVR_RECORD_PATH`
4. run `docker compose up -d --build`

- [ ] **Step 3: Remove stale log and validation references**

Delete references to:

```text
docker compose logs --tail 80 go2rtc-xiaomi
generated/go2rtc/go2rtc.yaml
```

Keep validation commands focused on:

```bash
curl -s http://127.0.0.1:18080/health
ffmpeg -hide_banner -t 5 -i rtsp://127.0.0.1:8554/livingroom_cam_rec -f null -
```

- [ ] **Step 4: Align share/safety guidance**

Keep `.env` and runtime state/log artifacts out of shared material. Remove warnings tied only to the old generated local `go2rtc` config.

### Task 4: Add Docker build-context exclusions

**Files:**
- Create: `.dockerignore`

**Interfaces:**
- Consumes: repository runtime-artifact layout
- Produces: a Docker build context that excludes sensitive or irrelevant local files

- [ ] **Step 1: Create `.dockerignore` with active exclusions**

Add:

```text
.git
.env
logs/
state/
generated/
__pycache__/
*.pyc
```

- [ ] **Step 2: Keep source needed for the image build**

Do not exclude:

```text
app/
Dockerfile
```

### Task 5: Run final verification

**Files:**
- Verify: `docker-compose.yml`
- Verify: `.env.example`
- Verify: `README.md`
- Verify: `.dockerignore`
- Verify: `app/app.py`
- Verify: `app/record_fixer.py`

**Interfaces:**
- Consumes: all changes from Tasks 1-4
- Produces: fresh evidence that config rendering and Python syntax still pass

- [ ] **Step 1: Render Compose from the template**

Run: `ENV_FILE=.env.example docker compose --env-file .env.example config`
Expected: PASS, no `/opt/lowkey/...`, bridge env includes `XIAOMI_CONFIG_PATH: /config/go2rtc.yaml`.

- [ ] **Step 2: Compile Python entrypoints**

Run: `python3 -m py_compile app/app.py app/record_fixer.py`
Expected: PASS with exit code 0.

- [ ] **Step 3: Review diff**

Run: `git diff -- docker-compose.yml .env.example README.md .dockerignore`
Expected: only cleanup changes aligned to the external `go2rtc` model.
