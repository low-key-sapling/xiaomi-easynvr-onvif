from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


def load_record_fixer_module():
    module_path = Path(__file__).resolve().parents[1] / "app" / "record_fixer.py"
    spec = importlib.util.spec_from_file_location("xiaomi_record_fixer", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RecordFixerLogicTests(unittest.TestCase):
    def test_ignore_skip_before_scans_files_older_than_lookback_window(self) -> None:
        module = load_record_fixer_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            record_dir = Path(tmpdir)
            module.LOG_DIR = record_dir / "logs"
            module._log_file = None
            day_dir = record_dir / "20260710"
            day_dir.mkdir()
            target = day_dir / "old.mp4"
            target.write_bytes(b"old")
            old_time = time.time() - (13 * 3600)
            target.touch()
            target.chmod(0o644)
            import os

            os.utime(target, (old_time, old_time))

            state = {"skip_before_epoch": time.time(), "processed": {}, "failed": {}}
            with mock.patch.object(module, "MAX_LOOKBACK_HOURS", 12), \
                mock.patch.object(module, "iter_record_files", return_value=iter([target])), \
                mock.patch.object(module, "needs_fix", return_value=(False, 8000, "ok")), \
                mock.patch.object(module, "save_state"):
                stats = module.scan_once(state, ignore_skip_before=True)

            self.assertEqual(stats["scanned"], 1)
            self.assertEqual(stats["skipped"], 1)

    def test_scan_once_reuses_source_analysis_for_fix_path(self) -> None:
        module = load_record_fixer_module()
        with tempfile.TemporaryDirectory() as tmpdir:
            record_dir = Path(tmpdir)
            module.LOG_DIR = record_dir / "logs"
            module._log_file = None
            day_dir = record_dir / "20260710"
            day_dir.mkdir()
            target = day_dir / "needs-fix.mp4"
            target.write_bytes(b"source")

            video = module.Track(track_id=1, handler="vide", timescale=1000, duration=60000, sample_count=100)
            audio = module.Track(track_id=2, handler="soun", timescale=8000, duration=90000, sample_count=900)

            def fake_run(command, text, capture_output, timeout):
                Path(command[-1]).write_bytes(b"fixed")
                return subprocess.CompletedProcess(command, 0, "", "")

            state = {"skip_before_epoch": 0, "processed": {}, "failed": {}}
            with mock.patch.object(module, "iter_record_files", return_value=iter([target])), \
                mock.patch.object(module, "is_stable", return_value=True), \
                mock.patch.object(module, "parse_tracks", return_value=[video, audio]) as parse_tracks, \
                mock.patch.object(module, "validate_fixed", return_value=(True, "ok")), \
                mock.patch.object(module, "save_state"), \
                mock.patch.object(module.subprocess, "run", side_effect=fake_run):
                stats = module.scan_once(state, ignore_skip_before=True)

            self.assertEqual(stats["fixed"], 1)
            self.assertEqual(parse_tracks.call_count, 1)


if __name__ == "__main__":
    unittest.main()
