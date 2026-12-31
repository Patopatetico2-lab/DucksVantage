"""Regression tests for D3cold fail-closed guards, battery mutual exclusion, and atomic settings."""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from core import backend as backend_mod
from core.settings import SettingsManager


def _make_stub_backend():
    """Creates a minimal HardwareBackend instance without probing real host hardware."""
    hw = backend_mod.HardwareBackend.__new__(backend_mod.HardwareBackend)
    hw.paths = MagicMock()
    hw.paths.nvidia_drm_card = None
    hw.paths.igpu_drm_card = None
    hw.paths.nvidia_pci_power_control = None
    hw.paths.conservation_mode = None
    hw.paths.charge_end_threshold = None
    hw.paths.rapid_charge = None
    hw.paths.charge_types = None
    hw.features = MagicMock()
    hw.features.rapid_charge = True
    hw.settings = MagicMock()
    hw.settings.get.return_value = 80
    hw._nvml_initialized = False
    hw.nvidia_available = False
    return hw


class TestD3ColdSafety(unittest.TestCase):
    def test_is_nvidia_suspended_fail_closed_when_unreadable(self):
        hw = _make_stub_backend()
        with tempfile.TemporaryDirectory() as tmp:
            rt_dir = os.path.join(tmp, "device", "power")
            os.makedirs(rt_dir)
            rt_file = os.path.join(rt_dir, "runtime_status")
            with open(rt_file, "w", encoding="utf-8") as f:
                f.write("suspended\n")
            hw.paths.nvidia_drm_card = tmp

            self.assertTrue(hw._is_nvidia_suspended())

            with patch.object(hw, "_read_file_text", return_value=None):
                self.assertTrue(hw._is_nvidia_suspended())

            with patch.object(hw, "_read_file_text", return_value="active"):
                self.assertFalse(hw._is_nvidia_suspended())

    def test_scan_gpus_skips_nvml_init_when_d3cold_and_supports_card10(self):
        hw = _make_stub_backend()
        with tempfile.TemporaryDirectory() as tmp:
            card12 = os.path.join(tmp, "card12")
            dev_pwr = os.path.join(card12, "device", "power")
            os.makedirs(dev_pwr)
            with open(os.path.join(card12, "device", "uevent"), "w", encoding="utf-8") as f:
                f.write("DRIVER=nvidia\nPCI_ID=10DE:25A0\n")
            with open(os.path.join(dev_pwr, "runtime_status"), "w", encoding="utf-8") as f:
                f.write("suspended\n")

            fake_nvml = MagicMock()
            with (
                patch.object(backend_mod, "HAS_PYNVML", True),
                patch.object(backend_mod, "pynvml", fake_nvml),
                patch.object(backend_mod.glob, "glob", return_value=[card12]),
            ):
                hw._scan_gpus()

            self.assertEqual(hw.paths.nvidia_drm_card, card12)
            fake_nvml.nvmlInit.assert_not_called()
            self.assertFalse(hw._nvml_initialized)


class TestBatteryMutualExclusion(unittest.TestCase):
    def test_set_conservation_mode_aborts_if_rapid_charge_disable_fails(self):
        hw = _make_stub_backend()
        hw.paths.conservation_mode = "/sys/fake/conservation_mode"
        with (
            patch.object(os.path, "exists", return_value=True),
            patch.object(hw, "get_rapid_charge", return_value=True),
            patch.object(hw, "set_rapid_charge", return_value=(False, "permission denied")),
            patch("core.mixins.telemetry_battery.PermissionsManager.write_sysfs_value") as mock_write,
        ):
            ok, msg = hw.set_conservation_mode(True, allow_elevation=False)
            self.assertFalse(ok)
            self.assertIn("permission denied", msg)
            mock_write.assert_not_called()

    def test_set_rapid_charge_resets_thinkpad_threshold_and_aborts_on_failure(self):
        hw = _make_stub_backend()
        hw.paths.conservation_mode = None
        hw.paths.charge_end_threshold = "/sys/fake/charge_control_end_threshold"
        hw.paths.rapid_charge = "/sys/fake/rapid_charge"
        with (
            patch.object(os.path, "exists", return_value=True),
            patch.object(hw, "get_conservation_mode", return_value=True),
            patch.object(hw, "set_charge_stop_threshold", return_value=(False, "denied")) as mock_thr,
            patch("core.mixins.telemetry_battery.PermissionsManager.write_sysfs_value") as mock_write,
        ):
            ok, msg = hw.set_rapid_charge(True, allow_elevation=False)
            self.assertFalse(ok)
            self.assertIn("denied", msg)
            mock_thr.assert_called_once_with(100, allow_elevation=False)
            mock_write.assert_not_called()


class TestSettingsSafety(unittest.TestCase):
    def test_corrupt_json_creates_backup_and_export_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = os.path.join(tmp, "settings.json")
            with open(cfg_file, "w", encoding="utf-8") as f:
                f.write("{invalid json")

            with (
                patch("core.settings.CONFIG_DIR", tmp),
                patch("core.settings.CONFIG_FILE", cfg_file),
                patch("core.settings.LEGACY_CONFIG_FILE", os.path.join(tmp, "missing.json")),
            ):
                mgr = SettingsManager()
                self.assertTrue(os.path.isfile(f"{cfg_file}.corrupt"))

                dst = os.path.join(tmp, "backup.json")
                ok, _ = mgr.export_to_file(dst)
                self.assertTrue(ok)
                with open(dst, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.assertIsInstance(data, dict)


if __name__ == "__main__":
    unittest.main()
