"""
Testes de regressão das correções da auditoria de usabilidade, segurança e UX do Ducksvantage.
Cobre:
  1. Segurança UDEV (nunca MODE="0644" em teclados; rejeição de regras legadas inseguras).
  2. Padrões seguros (Alt+R e Ctrl+Alt+E desativados por padrão, AltGr isolado, AC='balanced', locale).
  3. Confirmação obrigatória antes de encerrar apps em "Liberar GPU p/ Economia".
  4. Banner de permissões no Dashboard e ausência de "D3cold" em notebooks sem GPU dedicada.
  5. Rótulo visível no switch da GPU e exibição imediata do Power Limit NVIDIA após acordar a GPU.
  6. Seletor de cor única no RGB em Modo Básico e selo amigável.
  7. Validação/normalização de Horário Silencioso (HH:MM) e feedback visual.
  8. Cache curto de psutil.cpu_percent e aspas em caminhos com espaço no Autostart.
  9. Re-verificação assíncrona encadeada sem corrida de QThread no Diagnóstico.
  10. Atualização de cores dos medidores circulares ao trocar tema e ativação de instância via D-Bus.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.backend import HardwareBackend
from core.key_mapper import MODIFIER_EVDEV_MAP
from core.models import BatteryInfo, CPUMetrics, FanMetrics, GPUMetrics, RAMMetrics
from core.permissions import PermissionsManager, UDEV_RULE_CONTENT
from core.qt_compat import QApplication, QColor, QMessageBox
from core.settings import DEFAULT_KEY_MAPPINGS, DEFAULT_SETTINGS, detect_system_language
from ui.theme_tokens import apply_theme

_app = QApplication.instance() or QApplication([])


class TestAuditFixes(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmpdir.name, "settings.json")
        self._p_cfg_file = patch("core.settings.CONFIG_FILE", self.cfg_path)
        self._p_cfg_dir = patch("core.settings.CONFIG_DIR", self.tmpdir.name)
        self._p_cfg_file.start()
        self._p_cfg_dir.start()
        self.backend = HardwareBackend(skip_scan=True)

    def tearDown(self):
        self.backend.close()
        self._p_cfg_file.stop()
        self._p_cfg_dir.stop()
        self.tmpdir.cleanup()
        apply_theme("obsidian")

    def test_udev_rules_never_world_readable_keyboard_and_rejects_legacy_0644(self):
        rules_file = os.path.join(ROOT_DIR, "packaging", "99-ducksvantage.rules")
        with open(rules_file, "r", encoding="utf-8") as fh:
            disk_rules = fh.read()

        for text in (UDEV_RULE_CONTENT, disk_rules):
            self.assertNotIn('MODE="0644"', text)
            self.assertNotIn("chmod 0644 /dev/input", text)
            self.assertIn('MODE="0660", GROUP="input", TAG+="uaccess"', text)

        with tempfile.TemporaryDirectory() as td:
            upath = os.path.join(td, "99-ducksvantage.rules")
            mpath = os.path.join(td, "99-ducksvantage.conf")
            with open(mpath, "w", encoding="utf-8") as fh:
                fh.write("options lenovo_wmi_other expose_all_fans=1\n")
            legacy = UDEV_RULE_CONTENT.replace('MODE="0660", GROUP="input", TAG+="uaccess"', 'MODE="0644"')
            with open(upath, "w", encoding="utf-8") as fh:
                fh.write(legacy)
            with patch("core.permissions.UDEV_RULE_PATH", upath), \
                 patch("core.permissions.MODPROBE_CONF_PATH", mpath):
                self.assertFalse(PermissionsManager.is_udev_rule_up_to_date())

    def test_safe_defaults_no_hotkey_hijack_and_balanced_ac_and_locale(self):
        self.assertFalse(DEFAULT_KEY_MAPPINGS["eco_hotkey"]["enabled"])
        self.assertFalse(DEFAULT_KEY_MAPPINGS["refresh_rate_hotkey"]["enabled"])
        self.assertNotIn(100, MODIFIER_EVDEV_MAP)  # AltGr isolado
        self.assertEqual(DEFAULT_SETTINGS["ac_profile"], "balanced")
        self.assertEqual(detect_system_language({"LANG": "en_US.UTF-8"}), "en_US")
        self.assertEqual(detect_system_language({"LANG": "pt_BR.UTF-8"}), "pt_BR")
        self.assertEqual(detect_system_language({"LANG": "C.UTF-8"}), "pt_BR")

    def test_release_nvidia_requires_confirmation_before_killing_apps(self):
        from ui.tabs.battery_tab import BatteryTab

        fake_info = {
            "supported": True,
            "gpu_awake": True,
            "runtime_state": "active",
            "pci_power_control": "auto",
            "processes": [{"pid": 4321, "name": "firefox", "vram_mb": 120, "is_system": False}],
            "offenders": [{"pid": 4321, "name": "firefox", "vram_mb": 120, "is_system": False}],
        }
        self.backend.features.nvidia_wakelock_detect = True
        with patch.object(self.backend, "get_nvidia_wakelock_processes", return_value=fake_info), \
             patch.object(self.backend, "get_battery_info", return_value=BatteryInfo(available=True, capacity_percent=70, ac_connected=False)), \
             patch.object(self.backend, "get_active_game", return_value=None):
            tab = BatteryTab(self.backend)
            tab.set_advanced_mode(False)
            self.assertFalse(tab.nv_drain_card.isHidden())
            self.assertFalse(tab.nv_procs_container.isHidden())

            with patch.object(self.backend, "release_nvidia_wakelocks", return_value=(True, "OK")) as m_rel, \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as m_q, \
                 patch.object(QMessageBox, "information"):
                tab._on_release_nvidia_clicked()
                m_q.assert_called_once()
                m_rel.assert_not_called()

            with patch.object(self.backend, "release_nvidia_wakelocks", return_value=(True, "OK")) as m_rel, \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as m_q, \
                 patch.object(QMessageBox, "information"):
                tab._on_release_nvidia_clicked()
                m_q.assert_called_once()
                m_rel.assert_called_once_with(terminate_offenders=True)
            tab.close()

    def test_dashboard_permission_banner_and_no_d3cold_on_igpu(self):
        from ui.dashboard import VantageDashboardView

        self.backend.nvidia_available = False
        self.backend.paths.nvidia_drm_card = None
        with patch.object(self.backend, "get_active_writable_paths", return_value=["/sys/firmware/acpi/platform_profile"]), \
             patch.object(self.backend, "has_full_write_permissions", return_value=False), \
             patch("core.permissions.PermissionsManager.is_udev_rule_up_to_date", return_value=False):
            dash = VantageDashboardView(self.backend)
            self.assertFalse(dash.perm_banner.isHidden())

        with patch.object(self.backend, "get_active_writable_paths", return_value=["/sys/firmware/acpi/platform_profile"]), \
             patch.object(self.backend, "has_full_write_permissions", return_value=True), \
             patch("core.permissions.PermissionsManager.is_udev_rule_up_to_date", return_value=True):
            dash.update_permission_banner()
            self.assertTrue(dash.perm_banner.isHidden())

        with patch.object(self.backend, "get_cpu_metrics", return_value=CPUMetrics(usage_percent=20.0, temperature_c=54.0)), \
             patch.object(self.backend, "get_gpu_metrics", return_value=GPUMetrics(available=False)), \
             patch.object(self.backend, "get_ram_metrics", return_value=RAMMetrics(usage_percent=40.0, used_gb=6.4, total_gb=16.0)), \
             patch.object(self.backend, "get_fan_metrics", return_value=FanMetrics(rpm=0, status_label="Auto EC")), \
             patch.object(self.backend, "get_storage_devices", return_value=[]):
            dash.update_telemetry()
            self.assertNotIn("D3cold", dash.live_peaks_badge.label.text())
            self.assertIn("54°C", dash.live_peaks_badge.label.text())
            self.assertEqual(dash.lbl_fan_rpm.text(), "Automático")
            self.assertEqual(dash.lbl_gpu_state.text(), "Integrada")
        dash.close()

    def test_gpu_tab_keep_awake_label_and_nv_limit_box_reveals_on_wake(self):
        from ui.tabs.gpu_display_tab import GpuDisplayTab

        self.backend.features.gpu_telemetry = True
        self.backend.features.gpu_power_limit = True
        sleeping_lim = {"supported": True, "awake": False, "min_w": 35, "max_w": 115, "current_w": 0, "clock_cap_mhz": 0}
        awake_lim = {"supported": True, "awake": True, "min_w": 35, "max_w": 115, "current_w": 85, "clock_cap_mhz": 0}

        with patch.object(self.backend, "get_gpu_metrics", return_value=GPUMetrics(available=False, name="RTX 4060", runtime_state="D3cold")), \
             patch.object(self.backend, "get_nvidia_power_limits", return_value=sleeping_lim):
            tab = GpuDisplayTab(self.backend)
            tab.set_advanced_mode(True)
            self.assertTrue(tab.nv_limit_box.isHidden())
            self.assertIn("acordada", tab.lbl_gpu_keep_awake.text().lower())

        with patch.object(self.backend, "get_gpu_metrics", return_value=GPUMetrics(available=True, name="RTX 4060", temperature_c=45.0, power_draw_w=12.0)), \
             patch.object(self.backend, "get_nvidia_power_limits", return_value=awake_lim):
            tab.refresh_gpu_state()
            self.assertFalse(tab.nv_limit_box.isHidden())
            self.assertEqual(tab.slider_nv_pl.value(), 85)
        tab.close()

    def test_lighting_tab_basic_color_picker_and_friendly_badge(self):
        from ui.tabs.lighting_tab import LightingTab

        with patch.object(
            self.backend, "get_rgb_keyboard_state",
            return_value={"mode": "static", "brightness": 2, "speed": 2, "zones": ["#00d2ff"] * 4, "backend": "hidraw"},
        ):
            tab = LightingTab(self.backend)
            tab.set_advanced_mode(False)
            self.assertFalse(tab.btn_pick_single_color.isHidden())
            self.assertEqual(tab.rgb_badge.label.text(), "TECLADO RGB ATIVO")
            with patch.object(self.backend, "set_rgb_keyboard_state", return_value=(True, "Aplicado")) as m_rgb, \
                 patch("ui.tabs.lighting_tab.QColorDialog.getColor", return_value=QColor("#10b981")):
                tab._pick_unified_color()
                m_rgb.assert_called_once()
                self.assertEqual(tab._zone_colors, ["#10b981"] * 4)
            tab.close()

    def test_quiet_hours_normalization_and_validation(self):
        from ui.tabs.automation_tab import AutomationTab

        self.assertEqual(self.backend.normalize_hhmm("9:05"), "09:05")
        self.assertEqual(self.backend.normalize_hhmm("23:30"), "23:30")
        self.assertIsNone(self.backend.normalize_hhmm("25:00"))
        self.assertIsNone(self.backend.normalize_hhmm("23h"))

        tab = AutomationTab(self.backend)
        tab.edit_quiet_start.setText("9:15")
        tab.edit_quiet_end.setText("07:00")
        tab._on_triggers_changed()
        self.assertEqual(tab.edit_quiet_start.text(), "09:15")
        self.assertTrue(tab.lbl_quiet_time_error.isHidden())

        tab.edit_quiet_start.setText("invalido")
        tab._on_triggers_changed()
        self.assertEqual(tab.edit_quiet_start.text(), "09:15")
        self.assertFalse(tab.lbl_quiet_time_error.isHidden())
        tab.close()

    def test_cpu_metrics_short_cache_and_autostart_quoted_spaces(self):
        self.backend._last_cpu_usage_ts = 0.0
        with patch("psutil.cpu_percent", side_effect=[37.5, 0.0]) as m_pct:
            m1 = self.backend.get_cpu_metrics()
            m2 = self.backend.get_cpu_metrics()
            self.assertEqual(m1.usage_percent, 37.5)
            self.assertEqual(m2.usage_percent, 37.5)
            self.assertEqual(m_pct.call_count, 1)

        with tempfile.TemporaryDirectory(prefix="dir with spaces ") as td:
            autostart_dir = os.path.join(td, "autostart")
            desktop_file = os.path.join(autostart_dir, "ducksvantage.desktop")
            fake_mod = os.path.join(td, "core", "mixins", "telemetry_battery.py")
            os.makedirs(os.path.dirname(fake_mod), exist_ok=True)
            with patch.dict(os.environ, {"APPIMAGE": ""}, clear=False), \
                 patch.object(self.backend, "get_autostart_desktop_path", return_value=desktop_file), \
                 patch("core.mixins.telemetry_battery.__file__", fake_mod):
                ok, _ = self.backend.set_autostart_enabled(True)
                self.assertTrue(ok)
                with open(desktop_file, "r", encoding="utf-8") as fh:
                    content = fh.read()
                self.assertIn(f'"{os.path.join(td, "main.py")}" --minimized', content)

    def test_diagnostics_tab_async_repair_chains_recheck_cleanly(self):
        from ui.tabs.diagnostics_tab import DiagnosticsTab

        calls = []
        fake_report = {"overall": "ok", "checks": [], "fixable_ids": [], "summary": "Tudo certo", "timestamp": "12:00"}

        def fake_check():
            calls.append("check")
            return fake_report

        tab = DiagnosticsTab(self.backend)
        with patch.object(self.backend, "fix_diagnostic_issue", return_value=(True, "Corrigido!")), \
             patch.object(self.backend, "run_system_health_check", side_effect=fake_check):
            tab._last_mode = "system"
            tab._on_fix_single_clicked("fix_udev")
            # Aguarda o worker de reparo e o worker encadeado de re-verificação terminarem
            for _ in range(30):
                _app.processEvents()
                if tab._worker and tab._worker.isRunning():
                    tab._worker.wait(100)
                _app.processEvents()
                if calls and (not tab._worker or not tab._worker.isRunning()):
                    break
            self.assertGreaterEqual(len(calls), 1)
            self.assertFalse(tab.lbl_repair_feedback.isHidden())
            tab.cleanup_workers()
        tab.close()

    def test_theme_refresh_updates_circular_gauge_colors_and_single_instance_dbus(self):
        from ui.gauges import HardwareGaugesCard
        from core import dbus_service

        card = HardwareGaugesCard()
        apply_theme("legion_red")
        card.refresh_theme_styles()
        self.assertEqual(card.cpu_gauge.color_start.name().lower(), "#ef4444")
        self.assertEqual(card.cpu_gauge.color_end.name().lower(), "#f87171")
        card.close()

        fake_iface = MagicMock()
        fake_iface.RunCommand.return_value = (True, "Janela aberta.")
        fake_bus = MagicMock()
        fake_bus.name_has_owner.return_value = True
        fake_dbus = MagicMock()
        fake_dbus.SessionBus.return_value = fake_bus
        fake_dbus.Interface.return_value = fake_iface

        with patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/fake"}, clear=False), \
             patch.object(dbus_service, "HAS_DBUS_SERVICE", True), \
             patch.object(dbus_service, "dbus", fake_dbus):
            self.assertTrue(dbus_service.activate_existing_instance())
            fake_iface.RunCommand.assert_called_once_with("show_window", timeout=2.0)


if __name__ == "__main__":
    unittest.main()
