"""Build the production controller with a simulated clock, API link and radio."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class FirmwareTests(unittest.TestCase):
    def test_controller(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            # firmware_test.cpp provides just the SDK symbols the controller uses.
            for name in (
                "esphome/core/defines.h",
                "esphome/core/component.h",
                "esphome/core/hal.h",
                "esphome/core/helpers.h",
                "esphome/core/log.h",
                "esphome/components/api/api_server.h",
                "esp_bt.h",
                "esp_bt_main.h",
                "esp_err.h",
                "esp_gap_ble_api.h",
            ):
                header = Path(tmp, name)
                header.parent.mkdir(exist_ok=True, parents=True)
                header.touch()
            binary = Path(tmp, "firmware_test")
            subprocess.run(
                [
                    os.environ.get("CXX", "c++"), "-std=c++17", "-Wall", "-Wextra",
                    "-I", tmp, "-I", root / "components/kc450_train",
                    root / "tests/firmware_test.cpp", "-o", binary,
                ],
                check=True,
            )
            subprocess.run([binary], check=True)
