# External go2rtc Cleanup Design

## Context

The repository has already moved toward reusing an existing external `go2rtc`
instance, but the primary deployment files still contain leftovers from the old
integrated setup:

- `docker-compose.yml` hardcodes a host path under `/opt/lowkey/...`
- `XIAOMI_CONFIG_PATH` points to a host path instead of the container path
- `.env.example` still exposes variables that are not used in the current
  runtime path
- `README.md` still documents an internal `go2rtc-xiaomi` service that no
  longer exists in the active Compose file
- there is no `.dockerignore`, so sensitive or noisy runtime files can still be
  sent in the Docker build context

The user confirmed that the supported deployment model should be: reuse an
already running external `go2rtc` instance.

## Goal

Make the repository internally consistent around the external `go2rtc` model so
that Compose, environment variables, and documentation all describe the same
deployment path.

## Non-Goals

- Reintroducing an internal `go2rtc-xiaomi` service
- Changing the Python bridge or fixer behavior
- Adding new dependencies or new runtime services
- Removing `docker-compose.yml.bak`; it remains a historical reference

## Design

### 1. Compose model

`docker-compose.yml` remains a two-service stack:

- `xiaomi-onvif-ptz-bridge`
- `xiaomi-record-fixer`

The ONVIF bridge will always read the Xiaomi token file from the container path
`/config/go2rtc.yaml`. The host location of that file will be provided by a
single env variable and mounted read-only into `/config`.

The fixer service continues to mount the EasyNVR recording directory into
`/records` and the local state directory into `/state`.

### 2. Environment model

`.env.example` should only contain variables required by the current active
runtime path:

- bridge runtime settings
- Xiaomi credentials or identifiers used by the bridge
- host path for the external `go2rtc` config directory
- EasyNVR recording path
- fixer tuning parameters

Variables that only made sense for the old integrated `go2rtc` setup will be
removed from the primary template, including:

- `NAS_HOST`
- `XIAOMI_REGION`
- `XIAOMI_MAIN_SUBTYPE`
- `GO2RTC_API_PORT`
- `GO2RTC_RTSP_PORT`
- `GO2RTC_WEBRTC_PORT`
- `GO2RTC_MAIN_STREAM_NAME`
- `GO2RTC_RECORD_STREAM_NAME`

### 3. Documentation model

`README.md` becomes the authoritative deployment guide for the external
`go2rtc` workflow. It will explicitly state that this repository does not start
`go2rtc`; the user must already have it running and must provide a config
directory containing `go2rtc.yaml`.

The README will be updated so that:

- the project description matches the current architecture
- the directory tree matches the current repository
- quick start only references the active services
- logs, validation commands, and sharing guidance no longer mention
  `go2rtc-xiaomi` or generated local `go2rtc` config files

### 4. Build context hygiene

Add a `.dockerignore` so Docker does not send sensitive or irrelevant local
artifacts into the build context. It should at least exclude:

- `.env`
- `logs/`
- `state/`
- `generated/`
- `.git/`
- Python cache files

## Validation

The cleanup is complete when all of the following are true:

1. `docker compose --env-file .env.example config` succeeds.
2. The rendered Compose output no longer contains `/opt/lowkey/...`.
3. The bridge service uses container path `/config/go2rtc.yaml`.
4. `.env.example` and `README.md` describe the same external `go2rtc` model.
5. `python3 -m py_compile app/app.py app/record_fixer.py` succeeds.
