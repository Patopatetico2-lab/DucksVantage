"""Testes dedicados ao controle real de velocidade máxima via fan_fullspeed (legion / legion_laptop)."""

import os
import tempfile
import unittest
from unittest.mock import patch

from core.backend import HardwareBackend
from core.permissions import UDEV_RULE_CONTENT, PermissionsManager


class TestFanFullspeed(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cfg_file = os.path.join(self.tmpdir.name, "settings.json")
        self._p_cfg_dir = patch("core.settings.CONFIG_DIR", self.tmpdir.name)
        self._p_cfg_file = patch("core.settings.CONFIG_FILE", self.cfg_file)
        self._p_cfg_dir.start()
        self._p_cfg_file.start()
        self.backend = HardwareBackend(skip_scan=True)

    def tearDown(self):
        self.backend.close()
        self._p_cfg_file.stop()
        self._p_cfg_dir.stop()
        self.tmpdir.cleanup()

    def test_discovers_legion_driver_fan_fullspeed_and_never_touches_fan_mode(self):
        """Detecta /sys/bus/platform/drivers/legion/*/fan_fullspeed, escreve 1/0 e ignora ideapad fan_mode."""
        with tempfile.TemporaryDirectory() as td:
            legion_dev = os.path.join(td, "legion", "PNP0C09:00")
            vpc_dev = os.path.join(td, "ideapad_acpi", "VPC2004:00")
            os.makedirs(legion_dev)
            os.makedirs(vpc_dev)
            fs_path = os.path.join(legion_dev, "fan_fullspeed")
            fm_path = os.path.join(vpc_dev, "fan_mode")
            with open(fs_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")
            with open(fm_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")

            self.backend._fan_fullspeed_path = None
            self.backend.paths.fan_mode = None
            self.backend.paths.ideapad_dir = None
            self.backend.paths.hwmon_pwm1 = None
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            def fake_glob(pattern):
                if pattern == "/sys/bus/platform/drivers/ideapad_acpi/VPC*":
                    return [vpc_dev]
                if pattern == "/sys/bus/platform/drivers/legion/*":
                    return [legion_dev]
                return []

            with patch("core.backend.glob.glob", side_effect=fake_glob), \
                 patch.object(self.backend, "_scan_hwmon", return_value=None):
                self.backend.scan_hardware()

            self.assertEqual(self.backend._fan_fullspeed_path, fs_path)
            self.assertTrue(self.backend.features.fan_control)
            self.assertTrue(self.backend.has_binary_fan_boost())

            ok_on, msg_on = self.backend.apply_cooling_preset("max", allow_elevation=False)
            self.assertTrue(ok_on)
            self.assertIn("fan_fullspeed", msg_on)
            with open(fs_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "1")
            with open(fm_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "0")

            ok_off, _ = self.backend.apply_cooling_preset("auto", allow_elevation=False)
            self.assertTrue(ok_off)
            with open(fs_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "0")
            with open(fm_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "0")

    def test_without_fan_fullspeed_turbo_is_unavailable_and_fan_mode_never_written(self):
        """Com apenas ideapad_acpi/fan_mode (sem fan_fullspeed nem PWM), Turbo fica indisponível e fan_mode nunca recebe 2."""
        with tempfile.TemporaryDirectory() as td:
            vpc_dev = os.path.join(td, "ideapad_acpi", "VPC2004:00")
            os.makedirs(vpc_dev)
            fm_path = os.path.join(vpc_dev, "fan_mode")
            pp_path = os.path.join(td, "profile")
            pp_choices = os.path.join(td, "choices")
            with open(fm_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")
            with open(pp_path, "w", encoding="utf-8") as fh:
                fh.write("balanced\n")
            with open(pp_choices, "w", encoding="utf-8") as fh:
                fh.write("low-power balanced performance max-power\n")

            self.backend._fan_fullspeed_path = None
            self.backend.paths.fan_mode = None
            self.backend.paths.ideapad_dir = None
            self.backend.paths.hwmon_pwm1 = None
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            def fake_glob(pattern):
                if pattern == "/sys/bus/platform/drivers/ideapad_acpi/VPC*":
                    return [vpc_dev]
                return []

            with patch("core.backend.glob.glob", side_effect=fake_glob), \
                 patch.object(self.backend, "_scan_hwmon", return_value=None):
                self.backend.scan_hardware()

            self.backend.features.platform_profile = True
            self.backend.features.max_power_profile = True
            self.backend.paths.platform_profile = pp_path
            self.backend.paths.platform_profile_choices = pp_choices
            self.backend._platform_profile_paths = [pp_path]

            self.assertIsNone(self.backend._fan_fullspeed_path)
            self.assertFalse(self.backend.features.fan_control)
            self.assertFalse(self.backend.has_binary_fan_boost())

            ok_m, msg_m = self.backend.set_manual_fan_speed(True, 100, allow_elevation=False)
            self.assertFalse(ok_m)
            self.assertIn("fan_fullspeed", msg_m)
            self.assertIn("legion_laptop", msg_m)

            ok_p, msg_p = self.backend.apply_cooling_preset("max", allow_elevation=False)
            self.assertFalse(ok_p)
            self.assertIn("fan_fullspeed", msg_p)
            self.assertIn("legion_laptop", msg_p)

            ok_pf, msg_pf = self.backend.set_profile_fan_mode("performance", "max", apply_if_active=False)
            self.assertFalse(ok_pf)
            self.assertIn("fan_fullspeed", msg_pf)

            with open(fm_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "0")
            with open(pp_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "balanced")

    def test_ui_disables_turbo_and_explains_reason_without_fan_fullspeed(self):
        """PerformanceTab desabilita o botão Turbo Máximo, explica o motivo e oculta 'max' nos combos de perfil."""
        from core.qt_compat import QApplication
        from ui.tabs.performance_tab import PerformanceTab

        _app = QApplication.instance() or QApplication(["ducksvantage", "-platform", "offscreen"])

        self.backend.features.platform_profile = True
        self.backend.features.fan_control = False
        self.backend._fan_fullspeed_path = None
        self.backend._hwmon_pwm_nodes = []
        self.backend._hwmon_fan_targets = []
        self.backend.paths.hwmon_pwm1 = None

        tab = PerformanceTab(self.backend)
        try:
            tab.set_advanced_mode(False)
            max_btn = tab.cooling_mode_buttons["max"]
            self.assertFalse(max_btn.isHidden())
            self.assertFalse(max_btn.isEnabled())
            self.assertFalse(tab.lbl_turbo_unavailable_hint.isHidden())
            self.assertIn("fan_fullspeed", tab.lbl_turbo_unavailable_hint.text())
            self.assertIn("legion_laptop", tab.lbl_turbo_unavailable_hint.text())
            for cb in tab.profile_fan_combos.values():
                self.assertEqual(cb.findData("max"), -1)
        finally:
            tab.close()

    def test_udev_rules_and_permissions_include_legion_fan_fullspeed(self):
        """As regras udev (packaging + runtime) liberam escrita em legion/*/fan_fullspeed e legion_laptop/*/fan_fullspeed."""
        rules_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "packaging",
            "99-ducksvantage.rules",
        )
        with open(rules_path, encoding="utf-8") as fh:
            pkg_rules = fh.read()

        for text in (pkg_rules, UDEV_RULE_CONTENT):
            self.assertIn("/sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed", text)
            self.assertIn("/sys/devices/platform/ducksvantage_fan/fan_fullspeed", text)
            self.assertIn("/sys/bus/platform/drivers/legion/*/fan_fullspeed", text)
            self.assertIn("/sys/bus/platform/drivers/legion_laptop/*/fan_fullspeed", text)

        install_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "packaging",
            "ducksvantage.install",
        )
        with open(install_path, encoding="utf-8") as fh:
            install_script = fh.read()
        self.assertIn("/sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed", install_script)
        self.assertIn("/sys/devices/platform/ducksvantage_fan/fan_fullspeed", install_script)

        with patch("core.permissions.shutil.which", return_value="/usr/bin/pkexec"), \
             patch("core.permissions.subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stderr = ""
            ok, _ = PermissionsManager.install_udev_rules()
        self.assertTrue(ok)
        called_cmd = " ".join(str(a) for a in mock_run.call_args[0][0])
        self.assertIn("/sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed", called_cmd)
        self.assertIn("/sys/bus/platform/drivers/legion/*/fan_fullspeed", called_cmd)
        self.assertIn("/sys/bus/platform/drivers/legion_laptop/*/fan_fullspeed", called_cmd)


    def test_slow_fan_fullspeed_read_is_cached_without_blocking_polling(self):
        """Se o driver EC bloquear >= 50 ms em fan_fullspeed ou >= 100 ms em outro nó /sys, o backend usa cache e não relê no polling."""
        with tempfile.TemporaryDirectory() as td:
            fs_path = os.path.join(td, "fan_fullspeed")
            with open(fs_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")

            self.backend._fan_fullspeed_path = fs_path
            self.backend._last_fan_fullspeed = 0
            self.backend._fan_fullspeed_is_slow = False

            calls = {"n": 0}

            def slow_read(_path, default=-1):
                calls["n"] += 1
                return 0

            with patch.object(self.backend, "_read_file_int", side_effect=slow_read), \
                 patch("core.backend.time.monotonic", side_effect=[10.0, 11.3]):
                val = self.backend._read_fan_fullspeed_state()

            self.assertEqual(val, 0)
            self.assertTrue(self.backend._fan_fullspeed_is_slow)
            self.assertEqual(calls["n"], 1)

            orig_int = self.backend._read_file_int

            def fail_if_fs(path, default=0):
                if path == fs_path:
                    raise AssertionError("Não deve reler fan_fullspeed lento")
                return orig_int(path, default=default)

            with patch.object(self.backend, "_read_file_int", side_effect=fail_if_fs):
                self.assertEqual(self.backend._read_fan_fullspeed_state(), 0)
                self.assertEqual(self.backend.get_active_cooling_preset(), "auto")
                self.backend.fast_poll_changes()

            # Também valida cache automático em _read_file_text para nós /sys/ lentos (ex.: kbd_backlight)
            slow_led = "/sys/class/leds/platform::kbd_backlight/brightness"
            self.backend._slow_sysfs_cache = {slow_led: "1"}
            with patch("builtins.open", side_effect=AssertionError("Não deve abrir nó /sys/ em cache")), \
                 patch("core.backend.os.path.exists", return_value=True):
                self.assertEqual(self.backend._read_file_text(slow_led), "1")

    def test_fan_fullspeed_switches_to_custom_and_restores_previous_profile(self):
        """Com 'custom' disponível, Turbo Máximo ativa 'custom' antes de fan_fullspeed=1 e restaura ao desligar."""
        with tempfile.TemporaryDirectory() as td:
            pp_dir = os.path.join(td, "sys", "class", "platform-profile", "platform-profile-0")
            vpc_dev = os.path.join(td, "ideapad_acpi", "VPC2004:00")
            os.makedirs(pp_dir)
            os.makedirs(vpc_dev)
            pp_path = os.path.join(pp_dir, "profile")
            pp_choices = os.path.join(pp_dir, "choices")
            fs_path = os.path.join(td, "fan_fullspeed")
            fm_path = os.path.join(vpc_dev, "fan_mode")
            with open(pp_path, "w", encoding="utf-8") as fh:
                fh.write("balanced\n")
            with open(pp_choices, "w", encoding="utf-8") as fh:
                fh.write("low-power balanced performance max-power custom\n")
            with open(fs_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")
            with open(fm_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")

            self.backend._fan_fullspeed_path = fs_path
            self.backend._last_fan_fullspeed = 0
            self.backend._fan_fullspeed_is_slow = True
            self.backend._slow_sysfs_cache = {fs_path: "0"}
            self.backend.features.fan_control = True
            self.backend.features.platform_profile = True
            self.backend.paths.platform_profile = pp_path
            self.backend.paths.platform_profile_choices = pp_choices
            self.backend._platform_profile_paths = [pp_path]
            self.backend._last_profile_by_path = {pp_path: "balanced"}
            self.backend.paths.fan_mode = fm_path
            self.backend.paths.hwmon_pwm1 = None
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            write_order = []
            orig_write = __import__("core.permissions", fromlist=["PermissionsManager"]).PermissionsManager.write_sysfs_value

            def track_write(path, value, allow_elevation=True):
                write_order.append((path, value))
                return orig_write(path, value, allow_elevation=allow_elevation)

            with patch("core.backend.PermissionsManager.write_sysfs_value", side_effect=track_write), \
                 patch("core.mixins.cpu_thermal.PermissionsManager.write_sysfs_value", side_effect=track_write), \
                 patch.object(self.backend, "_sync_cpu_epp_for_profile", return_value=True), \
                 patch.object(self.backend, "_sync_power_profiles_daemon", return_value=True):
                ok_on, msg_on = self.backend.apply_cooling_preset("max", allow_elevation=False)
                self.assertTrue(ok_on)
                self.assertIn("fan_fullspeed", msg_on)
                self.assertIn("Custom", msg_on)
                self.assertEqual(write_order, [(pp_path, "custom"), (fs_path, "1")])
                self.assertEqual(self.backend._read_file_text(fs_path), "1")
                self.assertEqual(self.backend._last_fan_fullspeed, 1)
                self.assertEqual(self.backend.settings.get("pre_turbo_platform_profile"), "balanced")
                self.assertEqual(self.backend.get_active_cooling_preset(), "max")
                with open(pp_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "custom")
                with open(fm_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "0")

                write_order.clear()
                ok_off, _ = self.backend.apply_cooling_preset("auto", allow_elevation=False)
                self.assertTrue(ok_off)
                self.assertEqual(write_order, [(fs_path, "0"), (pp_path, "balanced")])
                self.assertEqual(self.backend._read_file_text(fs_path), "0")
                self.assertEqual(self.backend._last_fan_fullspeed, 0)
                self.assertIsNone(self.backend.settings.get("pre_turbo_platform_profile"))
                with open(pp_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "balanced")
                with open(fm_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "0")

    def test_fan_fullspeed_works_without_custom_in_choices(self):
        """Sem 'custom' nas opções do platform_profile, fan_fullspeed=1 funciona direto sem alterar o perfil."""
        with tempfile.TemporaryDirectory() as td:
            pp_path = os.path.join(td, "profile")
            pp_choices = os.path.join(td, "choices")
            fs_path = os.path.join(td, "fan_fullspeed")
            with open(pp_path, "w", encoding="utf-8") as fh:
                fh.write("balanced\n")
            with open(pp_choices, "w", encoding="utf-8") as fh:
                fh.write("low-power balanced performance\n")
            with open(fs_path, "w", encoding="utf-8") as fh:
                fh.write("0\n")

            self.backend._fan_fullspeed_path = fs_path
            self.backend._last_fan_fullspeed = 0
            self.backend._slow_sysfs_cache = {}
            self.backend.features.fan_control = True
            self.backend.features.platform_profile = True
            self.backend.paths.platform_profile = pp_path
            self.backend.paths.platform_profile_choices = pp_choices
            self.backend._platform_profile_paths = [pp_path]
            self.backend._last_profile_by_path = {pp_path: "balanced"}
            self.backend.paths.hwmon_pwm1 = None
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            ok_on, msg_on = self.backend.apply_cooling_preset("max", allow_elevation=False)
            self.assertTrue(ok_on)
            self.assertIn("fan_fullspeed", msg_on)
            with open(pp_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "balanced")
            with open(fs_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "1")
            self.assertIsNone(self.backend.settings.get("pre_turbo_platform_profile"))

            ok_off, _ = self.backend.apply_cooling_preset("auto", allow_elevation=False)
            self.assertTrue(ok_off)
            with open(fs_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "0")
            with open(pp_path, encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "balanced")


    def test_slow_sysfs_cache_invalidates_on_permissions_write(self):
        """Escritas via PermissionsManager invalidam imediatamente entradas antigas de _slow_sysfs_cache."""
        with tempfile.TemporaryDirectory() as td:
            led_path = os.path.join(td, "brightness")
            with open(led_path, "w", encoding="utf-8") as fh:
                fh.write("1\n")

            self.backend._slow_sysfs_cache = {led_path: ("1", 0)}
            ok, _ = PermissionsManager.write_sysfs_value(led_path, "2", allow_elevation=False)
            self.assertTrue(ok)

            with patch("builtins.open", side_effect=AssertionError("Não deve reabrir nó em cache")):
                self.assertEqual(self.backend._read_file_text(led_path), "2")
                self.assertEqual(self.backend._read_file_text(led_path), "2")

    def test_packaging_scripts_synced_and_no_hidraw_0666(self):
        """Todos os scripts de packaging e udev incluem camera_power + legion fan_fullspeed e não usam chmod 0666 /dev/hidraw."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rel_files = [
            "packaging/99-ducksvantage.rules",
            "core/permissions.py",
            "packaging/ducksvantage.install",
            "packaging/aur/ducksvantage.install",
            "packaging/ducksvantage.spec",
            "packaging/debian/postinst",
            "setup_udev.sh",
        ]
        for rel in rel_files:
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("camera_power", content, f"{rel} sem camera_power")
            self.assertIn("/sys/bus/platform/drivers/ducksvantage_fan/*/fan_fullspeed", content, f"{rel} sem ducksvantage_fan/*/fan_fullspeed")
            self.assertIn("/sys/bus/platform/drivers/legion/*/fan_fullspeed", content, f"{rel} sem legion/*/fan_fullspeed")
            self.assertNotIn('chmod 0666 "/dev/', content, f"{rel} ainda faz chmod 0666 em /dev/")
            self.assertNotIn("chmod 0666 /dev/hidraw", content, f"{rel} ainda faz chmod 0666 em /dev/hidraw")

    def test_wifi_pkexec_command_uses_shlex_quote(self):
        """set_network_power_saving usa shlex.quote ao montar comando para pkexec sh -c."""
        with tempfile.TemporaryDirectory() as td:
            pm_path = os.path.join(td, "control")
            with open(pm_path, "w", encoding="utf-8") as fh:
                fh.write("auto\n")
            os.chmod(pm_path, 0o444)
            fake_iface = "wlan0;touch"
            def _fake_run(cmd, **_kwargs):
                m = unittest.mock.MagicMock()
                m.returncode = 0 if cmd[0] == "pkexec" else 1
                m.stderr = ""
                m.stdout = ""
                return m

            with patch.object(self.backend, "_discover_wifi_interface", return_value=fake_iface), \
                 patch("core.mixins.telemetry_battery.shutil.which", side_effect=lambda cmd: f"/usr/bin/{cmd}" if cmd in ("iw", "pkexec") else None), \
                 patch("core.mixins.telemetry_battery.subprocess.run", side_effect=_fake_run) as mock_run:
                self.backend.set_wifi_power_saving(True, allow_elevation=True)
            pkexec_calls = [c for c in mock_run.call_args_list if c[0][0][0] == "pkexec"]
            self.assertTrue(pkexec_calls)
            cmd_str = pkexec_calls[-1][0][0][3]
            self.assertIn("'wlan0;touch'", cmd_str)

    def test_i18n_has_no_duplicate_keys(self):
        """EN_US em core/i18n.py não deve conter chaves duplicadas."""
        import ast

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "core", "i18n.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        dups = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict) and len(node.value.keys) > 100:
                seen = set()
                for k in node.value.keys:
                    if isinstance(k, ast.Constant):
                        if k.value in seen:
                            dups.append(k.value)
                        seen.add(k.value)
        self.assertEqual(dups, [])

    def test_prefers_ducksvantage_fan_driver_over_legion_and_never_touches_fan_mode(self):
        """Prefere ducksvantage_fan sobre legion/*/fan_fullspeed, usa custom/restaura e nunca escreve fan_mode."""
        with tempfile.TemporaryDirectory() as td:
            dv_dev = os.path.join(td, "ducksvantage_fan", "ducksvantage_fan")
            legion_dev = os.path.join(td, "legion", "legion")
            vpc_dev = os.path.join(td, "ideapad_acpi", "VPC2004:00")
            pp_dir = os.path.join(td, "sys", "class", "platform-profile", "platform-profile-0")
            os.makedirs(dv_dev)
            os.makedirs(legion_dev)
            os.makedirs(vpc_dev)
            os.makedirs(pp_dir)

            dv_fs = os.path.join(dv_dev, "fan_fullspeed")
            legion_fs = os.path.join(legion_dev, "fan_fullspeed")
            fm_path = os.path.join(vpc_dev, "fan_mode")
            pp_path = os.path.join(pp_dir, "profile")
            pp_choices = os.path.join(pp_dir, "choices")
            for p, content in (
                (dv_fs, "0\n"),
                (legion_fs, "0\n"),
                (fm_path, "133\n"),
                (pp_path, "balanced\n"),
                (pp_choices, "low-power balanced performance max-power custom\n"),
            ):
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(content)

            self.backend._fan_fullspeed_path = None
            self.backend.paths.fan_mode = None
            self.backend.paths.ideapad_dir = None
            self.backend.paths.hwmon_pwm1 = None
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            def fake_glob(pattern):
                if pattern == "/sys/bus/platform/drivers/ducksvantage_fan/*":
                    return [dv_dev]
                if pattern == "/sys/bus/platform/drivers/legion/*":
                    return [legion_dev]
                if pattern == "/sys/bus/platform/drivers/ideapad_acpi/VPC*":
                    return [vpc_dev]
                return []

            with patch("core.backend.glob.glob", side_effect=fake_glob), \
                 patch.object(self.backend, "_scan_hwmon", return_value=None):
                self.backend.scan_hardware()

            self.assertEqual(self.backend._fan_fullspeed_path, dv_fs)
            self.assertTrue(self.backend.features.fan_control)

            self.backend.features.platform_profile = True
            self.backend.paths.platform_profile = pp_path
            self.backend.paths.platform_profile_choices = pp_choices
            self.backend._platform_profile_paths = [pp_path]
            self.backend._last_profile_by_path = {pp_path: "balanced"}

            with patch.object(self.backend, "_sync_cpu_epp_for_profile", return_value=True), \
                 patch.object(self.backend, "_sync_power_profiles_daemon", return_value=True):
                ok_on, _ = self.backend.apply_cooling_preset("max", allow_elevation=False)
                self.assertTrue(ok_on)
                with open(pp_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "custom")
                with open(dv_fs, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "1")
                with open(legion_fs, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "0")
                with open(fm_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "133")

                ok_off, _ = self.backend.apply_cooling_preset("auto", allow_elevation=False)
                self.assertTrue(ok_off)
                with open(dv_fs, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "0")
                with open(pp_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "balanced")
                with open(fm_path, encoding="utf-8") as fh:
                    self.assertEqual(fh.read().strip(), "133")

    def test_wmi_other_einval_attributes_are_gated_cleanly(self):
        """Atributos lenovo-wmi-other que retornam EINVAL na leitura são desativados na detecção."""
        import errno

        with tempfile.TemporaryDirectory() as td:
            attrs_dir = os.path.join(td, "lenovo-wmi-other-0", "attributes")
            cpu_cur = os.path.join(attrs_dir, "cpu_temp", "current_value")
            gpu_cur = os.path.join(attrs_dir, "gpu_temp", "current_value")
            os.makedirs(os.path.dirname(cpu_cur))
            os.makedirs(os.path.dirname(gpu_cur))
            with open(cpu_cur, "w", encoding="utf-8") as fh:
                fh.write("94\n")
            with open(gpu_cur, "w", encoding="utf-8") as fh:
                fh.write("87\n")

            orig_open = open

            def fake_open(path, *args, **kwargs):
                if path in (cpu_cur, gpu_cur):
                    raise OSError(errno.EINVAL, "Invalid argument")
                return orig_open(path, *args, **kwargs)

            def fake_glob(pattern):
                if pattern == "/sys/class/firmware-attributes/lenovo-wmi-other-*/attributes":
                    return [attrs_dir]
                return []

            with patch("core.backend.glob.glob", side_effect=fake_glob), \
                 patch("builtins.open", side_effect=fake_open), \
                 patch.object(self.backend, "_scan_hwmon", return_value=None):
                self.backend.scan_hardware()

            self.assertFalse(self.backend.features.wmi_cpu_temp)
            self.assertFalse(self.backend.features.wmi_gpu_temp)
            self.assertFalse(self.backend.features.wmi_gpu_ac_offset)
            self.assertFalse(self.backend.features.wmi_custom_power)


if __name__ == "__main__":
    unittest.main()
