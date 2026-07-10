#!/usr/bin/env python3
"""修正小米通道 EasyNVR 录像中的音频时间轴。"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


RECORD_DIR = Path(os.environ.get("EASYNVR_RECORD_DIR", "/records"))
STATE_DIR = Path(os.environ.get("STATE_DIR", "/state"))
LOG_DIR = Path(os.environ.get("LOG_DIR", "/app/logs"))
FFMPEG_PATH = os.environ.get("FFMPEG_PATH", "/tools/ffmpeg")
SCAN_INTERVAL_SECONDS = int(os.environ.get("SCAN_INTERVAL_SECONDS", "10"))
MIN_STABLE_AGE_SECONDS = int(os.environ.get("MIN_STABLE_AGE_SECONDS", "45"))
MAX_LOOKBACK_HOURS = int(os.environ.get("MAX_LOOKBACK_HOURS", "12"))
PROCESS_EXISTING = os.environ.get("PROCESS_EXISTING", "false").lower() == "true"
RUN_ONCE = os.environ.get("RUN_ONCE", "false").lower() == "true"
FORCE_RESCAN = os.environ.get("FORCE_RESCAN", "false").lower() == "true"
TARGET_DATE = os.environ.get("TARGET_DATE", "").strip()
TARGET_FILES = [
    item.strip()
    for item in os.environ.get("TARGET_FILES", "").split(",")
    if item.strip()
]
STATE_FILE = STATE_DIR / "state.json"
MAX_TRACKED_FILES = int(os.environ.get("MAX_TRACKED_FILES", "2000"))
KEEP_TRACKED_FILES = int(os.environ.get("KEEP_TRACKED_FILES", "1000"))


@dataclass
class Track:
    track_id: int
    handler: str
    timescale: int
    duration: int
    sample_count: int

    @property
    def seconds(self) -> float:
        if self.timescale <= 0:
            return 0.0
        return self.duration / self.timescale


@dataclass
class FileAnalysis:
    should_fix: bool
    sample_rate: int
    reason: str
    video: Track | None
    audio: Track | None


_log_file = None


def _get_log_file():
    global _log_file
    if _log_file is None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        _log_file = open(LOG_DIR / "fixer.log", "a", encoding="utf-8")
    return _log_file


def log(message: str) -> None:
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{timestamp} {message}"
    print(line, flush=True)
    _get_log_file().write(line + "\n")
    _get_log_file().flush()


def read_u32(data: bytes, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def read_u64(data: bytes, offset: int) -> int:
    return struct.unpack_from(">Q", data, offset)[0]


def iter_boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    cursor = start
    while cursor + 8 <= end:
        size = read_u32(data, cursor)
        box_type = data[cursor + 4:cursor + 8]
        header_size = 8
        if size == 1:
            if cursor + 16 > end:
                return
            size = read_u64(data, cursor + 8)
            header_size = 16
        elif size == 0:
            size = end - cursor
        if size < header_size or cursor + size > end:
            return
        yield box_type, cursor + header_size, cursor + size
        cursor += size


def find_child(data: bytes, start: int, end: int, target: bytes) -> tuple[int, int] | None:
    for box_type, content_start, content_end in iter_boxes(data, start, end):
        if box_type == target:
            return content_start, content_end
    return None


def parse_mdhd(data: bytes, start: int, end: int) -> tuple[int, int]:
    if start + 20 > end:
        return 0, 0
    version = data[start]
    if version == 1 and start + 32 <= end:
        return read_u32(data, start + 20), read_u64(data, start + 24)
    return read_u32(data, start + 12), read_u32(data, start + 16)


def parse_tkhd_id(data: bytes, start: int, end: int) -> int:
    if start + 20 > end:
        return 0
    version = data[start]
    offset = start + 20 if version == 1 else start + 12
    if offset + 4 > end:
        return 0
    return read_u32(data, offset)


def parse_track(data: bytes, start: int, end: int) -> Track | None:
    tkhd = find_child(data, start, end, b"tkhd")
    mdia = find_child(data, start, end, b"mdia")
    if not tkhd or not mdia:
        return None
    track_id = parse_tkhd_id(data, tkhd[0], tkhd[1])
    mdia_start, mdia_end = mdia
    mdhd = find_child(data, mdia_start, mdia_end, b"mdhd")
    hdlr = find_child(data, mdia_start, mdia_end, b"hdlr")
    minf = find_child(data, mdia_start, mdia_end, b"minf")
    if not mdhd or not hdlr or not minf:
        return None
    timescale, duration = parse_mdhd(data, mdhd[0], mdhd[1])
    handler = data[hdlr[0] + 8:hdlr[0] + 12].decode("ascii", errors="ignore")
    stbl = find_child(data, minf[0], minf[1], b"stbl")
    stsz = find_child(data, stbl[0], stbl[1], b"stsz") if stbl else None
    sample_count = read_u32(data, stsz[0] + 8) if stsz and stsz[0] + 12 <= stsz[1] else 0
    return Track(
        track_id=track_id,
        handler=handler,
        timescale=timescale,
        duration=duration,
        sample_count=sample_count,
    )


def parse_tfhd(data: bytes, start: int, end: int) -> tuple[int, int]:
    if start + 8 > end:
        return 0, 0
    flags = int.from_bytes(data[start + 1:start + 4], "big")
    cursor = start + 4
    track_id = read_u32(data, cursor)
    cursor += 4
    if flags & 0x000001:
        cursor += 8
    if flags & 0x000002:
        cursor += 4
    default_sample_duration = 0
    if flags & 0x000008 and cursor + 4 <= end:
        default_sample_duration = read_u32(data, cursor)
    return track_id, default_sample_duration


def parse_trun(data: bytes, start: int, end: int, default_duration: int) -> tuple[int, int]:
    if start + 8 > end:
        return 0, 0
    flags = int.from_bytes(data[start + 1:start + 4], "big")
    sample_count = read_u32(data, start + 4)
    cursor = start + 8
    if flags & 0x000001:
        cursor += 4
    if flags & 0x000004:
        cursor += 4
    duration_sum = 0
    has_sample_duration = bool(flags & 0x000100)
    for _ in range(sample_count):
        if cursor >= end:
            break
        if has_sample_duration:
            duration_sum += read_u32(data, cursor)
            cursor += 4
        elif default_duration:
            duration_sum += default_duration
        if flags & 0x000200:
            cursor += 4
        if flags & 0x000400:
            cursor += 4
        if flags & 0x000800:
            cursor += 4
    return sample_count, duration_sum


def apply_fragment_stats(data: bytes, tracks: list[Track]) -> None:
    by_id = {track.track_id: track for track in tracks if track.track_id}
    duration_by_id = {track_id: 0 for track_id in by_id}
    samples_by_id = {track_id: 0 for track_id in by_id}
    for box_type, content_start, content_end in iter_boxes(data, 0, len(data)):
        if box_type != b"moof":
            continue
        for child_type, child_start, child_end in iter_boxes(data, content_start, content_end):
            if child_type != b"traf":
                continue
            track_id = 0
            default_duration = 0
            truns: list[tuple[int, int]] = []
            for traf_type, traf_start, traf_end in iter_boxes(data, child_start, child_end):
                if traf_type == b"tfhd":
                    track_id, default_duration = parse_tfhd(data, traf_start, traf_end)
                elif traf_type == b"trun":
                    truns.append((traf_start, traf_end))
            if track_id not in by_id:
                continue
            for trun_start, trun_end in truns:
                sample_count, duration_sum = parse_trun(data, trun_start, trun_end, default_duration)
                samples_by_id[track_id] += sample_count
                duration_by_id[track_id] += duration_sum
    for track in tracks:
        if samples_by_id.get(track.track_id, 0) > 0:
            track.sample_count = samples_by_id[track.track_id]
        if duration_by_id.get(track.track_id, 0) > 0:
            track.duration = duration_by_id[track.track_id]


def parse_tracks(path: Path) -> list[Track]:
    data = path.read_bytes()
    moov = find_child(data, 0, len(data), b"moov")
    if not moov:
        return []
    tracks: list[Track] = []
    for box_type, content_start, content_end in iter_boxes(data, moov[0], moov[1]):
        if box_type != b"trak":
            continue
        track = parse_track(data, content_start, content_end)
        if track:
            tracks.append(track)
    apply_fragment_stats(data, tracks)
    return tracks


def analyze_tracks(tracks: list[Track]) -> FileAnalysis:
    video = next((track for track in tracks if track.handler == "vide"), None)
    audio = next((track for track in tracks if track.handler == "soun"), None)
    if not video or not audio or video.seconds <= 0 or audio.sample_count <= 0:
        return FileAnalysis(
            should_fix=False,
            sample_rate=8000,
            reason="缺少有效音视频轨",
            video=video,
            audio=audio,
        )
    audio_frame_seconds = 1024 / audio.timescale if audio.timescale > 0 else 0.128
    expected_audio_frames = max(1.0, video.seconds / audio_frame_seconds)
    sample_ratio = audio.sample_count / expected_audio_frames
    duration_ratio = audio.seconds / video.seconds if video.seconds > 0 else 0.0
    reason = (
        f"video={video.seconds:.3f}s audio={audio.seconds:.3f}s "
        f"audio_samples={audio.sample_count} expected={expected_audio_frames:.1f}"
    )
    sample_rate = audio.timescale if audio.timescale in (8000, 16000) else 8000
    if duration_ratio > 1.35 or sample_ratio > 1.45:
        return FileAnalysis(True, sample_rate, reason, video, audio)
    return FileAnalysis(False, audio.timescale if audio.timescale > 0 else 8000, reason, video, audio)


def analyze_file(path: Path) -> FileAnalysis:
    return analyze_tracks(parse_tracks(path))


def load_state() -> dict:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not STATE_FILE.exists():
        return {
            "skip_before_epoch": time.time() if not PROCESS_EXISTING else 0,
            "processed": {},
            "failed": {},
        }
    state = json.loads(STATE_FILE.read_text())
    state.setdefault("processed", {})
    state.setdefault("failed", {})
    return state


def save_state(state: dict) -> None:
    temp_path = STATE_FILE.with_suffix(".tmp")
    temp_path.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True))
    temp_path.replace(STATE_FILE)


def signature(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_size}:{int(stat.st_mtime)}"


def mark_failed(state: dict, key: str, current_signature: str, stage: str, reason: str) -> None:
    failed: dict[str, dict[str, str | int]] = state.setdefault("failed", {})
    failed[key] = {
        "signature": current_signature,
        "stage": stage,
        "reason": reason[:500],
        "failed_at": int(time.time()),
    }


def is_failed_signature(state: dict, key: str, current_signature: str) -> bool:
    failed_entry = state.setdefault("failed", {}).get(key)
    if isinstance(failed_entry, str):
        return failed_entry == current_signature
    if isinstance(failed_entry, dict):
        return failed_entry.get("signature") == current_signature
    return False


def forget_failed(state: dict, key: str) -> None:
    state.setdefault("failed", {}).pop(key, None)


def is_stable(path: Path, now: float) -> bool:
    try:
        stat = path.stat()
    except OSError:
        return False
    return now - stat.st_mtime >= MIN_STABLE_AGE_SECONDS and stat.st_size > 0


def needs_fix(path: Path) -> tuple[bool, int, str]:
    analysis = analyze_file(path)
    return analysis.should_fix, analysis.sample_rate, analysis.reason


def validate_fixed(path: Path) -> tuple[bool, str]:
    tracks = parse_tracks(path)
    video = next((track for track in tracks if track.handler == "vide"), None)
    audio = next((track for track in tracks if track.handler == "soun"), None)
    if not video or not audio:
        return False, "输出文件缺少音频或视频"
    if not (video.seconds * 0.85 <= audio.seconds <= video.seconds * 1.15):
        return False, f"输出音视频时长不匹配: video={video.seconds:.3f}s audio={audio.seconds:.3f}s"
    if audio.sample_count <= 0:
        return False, "输出音频包数为空"
    return True, f"video={video.seconds:.3f}s audio={audio.seconds:.3f}s"


def fix_file(path: Path, analysis: FileAnalysis) -> tuple[bool, str]:
    temp_path = path.with_name(f".{path.name}.xiaomi-fix.tmp.mp4")
    try:
        if temp_path.exists():
            temp_path.unlink()
        video = analysis.video
        audio = analysis.audio
        if not video or not audio or video.seconds <= 0:
            reason = "缺少有效音视频轨"
            log(f"修复失败: {path.name}; {reason}")
            return False, reason
        audio_frame_seconds = 1024 / audio.timescale if audio.timescale > 0 else 0.128
        expected_audio_frames = max(1.0, video.seconds / audio_frame_seconds)
        sample_ratio = audio.sample_count / expected_audio_frames if expected_audio_frames else 0.0
        audio_prefix = "aselect=not(mod(n\\,2))," if sample_ratio > 1.45 else ""
        filter_graph = (
            f"{audio_prefix}asetpts=N/SR/TB,"
            f"apad=whole_dur={video.seconds:.3f},"
            f"atrim=duration={video.seconds:.3f},"
            "aresample=async=1000:first_pts=0"
        )
        command = [
            FFMPEG_PATH, "-hide_banner", "-y", "-v", "error",
            "-i", str(path),
            "-map", "0:v:0", "-map", "0:a:0",
            "-c:v", "copy",
            "-af", filter_graph,
            "-c:a", "aac", "-ar", str(analysis.sample_rate), "-ac", "1",
            "-movflags", "+faststart",
            str(temp_path),
        ]
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            reason = "ffmpeg 超时"
            log(f"修复失败: {path.name}; {reason}")
            temp_path.unlink(missing_ok=True)
            return False, reason
        if result.returncode != 0:
            reason = result.stderr.strip() or f"ffmpeg 退出码 {result.returncode}"
            log(f"修复失败: {path.name}; {reason}")
            temp_path.unlink(missing_ok=True)
            return False, reason
        ok, reason = validate_fixed(temp_path)
        if not ok:
            log(f"修复输出未通过校验: {path.name}; {reason}")
            temp_path.unlink(missing_ok=True)
            return False, reason
        temp_path.replace(path)
        log(f"已修复: {path.name}; {reason}")
        return True, reason
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        log(f"修复异常: {path.name}; {reason}")
        temp_path.unlink(missing_ok=True)
        return False, reason


def iter_record_files() -> Iterator[Path]:
    if TARGET_FILES:
        for item in TARGET_FILES:
            path = Path(item)
            if not path.is_absolute():
                path = RECORD_DIR / item
            yield path
        return
    if TARGET_DATE:
        yield from sorted((RECORD_DIR / TARGET_DATE).glob("*.mp4"))
        return
    yield from sorted(RECORD_DIR.glob("*/*.mp4"))


def scan_once(state: dict, ignore_skip_before: bool = False) -> dict[str, int]:
    now = time.time()
    explicit_targets = bool(TARGET_DATE or TARGET_FILES)
    if ignore_skip_before or explicit_targets:
        cutoff = 0.0
    else:
        state_cutoff = float(state.get("skip_before_epoch", 0))
        cutoff = max(state_cutoff, now - MAX_LOOKBACK_HOURS * 3600)
    processed: dict[str, str] = state.setdefault("processed", {})
    failed: dict[str, dict[str, str | int]] = state.setdefault("failed", {})
    stats = {"scanned": 0, "fixed": 0, "skipped": 0, "failed": 0}
    for path in iter_record_files():
        if path.name.startswith("."):
            continue
        try:
            path_mtime = path.stat().st_mtime
        except OSError:
            continue
        if path_mtime < cutoff or not is_stable(path, now):
            continue
        stats["scanned"] += 1
        key = str(path)
        try:
            current_signature = signature(path)
        except OSError:
            continue
        if not FORCE_RESCAN and processed.get(key) == current_signature:
            stats["skipped"] += 1
            continue
        if not FORCE_RESCAN and is_failed_signature(state, key, current_signature):
            stats["skipped"] += 1
            continue
        try:
            analysis = analyze_file(path)
        except Exception as exc:
            log(f"分析失败: {path.name}; {exc}")
            mark_failed(state, key, current_signature, "analyze", f"{type(exc).__name__}: {exc}")
            stats["failed"] += 1
            continue
        if analysis.should_fix:
            log(f"发现小米音频时间轴异常: {path.name}; {analysis.reason}")
            fixed, fix_reason = fix_file(path, analysis)
            if fixed:
                processed[key] = signature(path)
                forget_failed(state, key)
                stats["fixed"] += 1
            else:
                mark_failed(state, key, current_signature, "fix", fix_reason)
                stats["failed"] += 1
        else:
            log(f"跳过正常文件: {path.name}; {analysis.reason}")
            processed[key] = current_signature
            forget_failed(state, key)
            stats["skipped"] += 1
    if len(processed) > MAX_TRACKED_FILES:
        state["processed"] = dict(list(processed.items())[-KEEP_TRACKED_FILES:])
    if len(failed) > MAX_TRACKED_FILES:
        state["failed"] = dict(list(failed.items())[-KEEP_TRACKED_FILES:])
    save_state(state)
    return stats


def main() -> int:
    if not Path(FFMPEG_PATH).exists():
        log(f"找不到 ffmpeg: {FFMPEG_PATH}")
        return 1
    state = load_state()
    log(
        "启动小米录像修复服务: "
        f"record_dir={RECORD_DIR} process_existing={PROCESS_EXISTING} "
        f"run_once={RUN_ONCE} target_date={TARGET_DATE or '*'} "
        f"target_files={len(TARGET_FILES)}"
    )
    if RUN_ONCE:
        stats = scan_once(state, ignore_skip_before=PROCESS_EXISTING)
        log(
            "一次性扫描完成: "
            f"scanned={stats['scanned']} fixed={stats['fixed']} "
            f"skipped={stats['skipped']} failed={stats['failed']}"
        )
        return 0 if stats["failed"] == 0 else 2
    while True:
        scan_once(state)
        time.sleep(SCAN_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        sys.exit(0)
