from __future__ import annotations

import importlib.util
import sys
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


def load_app_module():
    module_path = Path(__file__).resolve().parents[1] / "app" / "app.py"
    spec = importlib.util.spec_from_file_location("xiaomi_onvif_app", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class BlockingPtzClient:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self._release = threading.Event()
        self._first_started = threading.Event()

    def move(self, direction: str):
        self.calls.append(direction)
        if len(self.calls) == 1:
            self._first_started.set()
            self._release.wait(timeout=2)
        return {"direction": direction}

    def wait_first_started(self) -> None:
        if not self._first_started.wait(timeout=2):
            raise AssertionError("first async PTZ move did not start")

    def release(self) -> None:
        self._release.set()


class AppLogicTests(unittest.TestCase):
    def test_detect_action_prefers_fragment_suffix_in_soapaction(self) -> None:
        module = load_app_module()
        root = ET.Element("Envelope")
        action = module.detect_action(
            root,
            '"http://www.onvif.org/ver20/ptz/wsdl#ContinuousMove"',
        )
        self.assertEqual(action, "ContinuousMove")

    def test_async_ptz_coalesces_pending_requests(self) -> None:
        module = load_app_module()
        original_ptz_async = module.CONFIG["ptz_async"]
        self.addCleanup(module.CONFIG.__setitem__, "ptz_async", original_ptz_async)
        module.CONFIG["ptz_async"] = True

        client = BlockingPtzClient()
        service = module.OnvifService(client)

        service._move("left", "test")
        client.wait_first_started()
        service._move("right", "test")
        service._move("up", "test")
        client.release()

        deadline = time.time() + 2
        while time.time() < deadline and len(client.calls) < 2:
            time.sleep(0.02)

        self.assertEqual(client.calls, ["left", "up"])


if __name__ == "__main__":
    unittest.main()
