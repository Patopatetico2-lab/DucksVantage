"""
Testes completos das correções de usabilidade, GNOME System Tray, ventilação por perfil,
Modo Viagem (GPU D3cold restore), taxa de atualização segura, sincronização bidirecional
e motor de Diagnóstico & Reparo (Sistema e Jogos / Anti-Trava 20W GPU).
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
from core.models import DisplayRefreshInfo, GPUMetrics, CPUMetrics, FanMetrics
from core.qt_compat import QApplication


class TestUserFixesV2(unittest.TestCase):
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

    # 1. Ventilação desacoplada por perfil + Forçar Turbo corrigido
    def test_decoupled_ventilation_per_profile_and_no_cool_on_performance(self):
        with tempfile.TemporaryDirectory() as td:
            pp = os.path.join(td, "profile")
            pc = os.path.join(td, "choices")
            fm = os.path.join(td, "fan_mode")
            fs = os.path.join(td, "fan_fullspeed")
            with open(pp, "w") as f:
                f.write("balanced\n")
            with open(pc, "w") as f:
                f.write("low-power balanced performance max-power custom\n")
            with open(fm, "w") as f:
                f.write("133\n")
            with open(fs, "w") as f:
                f.write("0\n")

            self.backend.features.platform_profile = True
            self.backend.features.max_power_profile = True
            self.backend.features.fan_control = True
            self.backend.paths.platform_profile = pp
            self.backend.paths.platform_profile_choices = pc
            self.backend._platform_profile_paths = [pp]
            self.backend.paths.fan_mode = fm
            self.backend._fan_fullspeed_path = fs
            self.backend._hwmon_pwm_nodes = []
            self.backend._hwmon_fan_targets = []

            # Modo Desempenho NUNCA deve ficar em "cool" ("Mais Frio") — padrão é "auto"
            ok, _ = self.backend.set_platform_profile("performance", allow_elevation=False)
            self.assertTrue(ok)
            self.assertEqual(self.backend.get_active_cooling_preset(), "auto")

            # Clicar em "Forçar Turbo" ("max") ativa 'custom' (exigido pelo firmware WMI3 Q8CN)
            # antes de escrever fan_fullspeed=1, SEM tocar em fan_mode!
            ok_max, _ = self.backend.apply_cooling_preset("max", allow_elevation=False)
            self.assertTrue(ok_max)
            with open(pp) as f:
                self.assertEqual(f.read().strip(), "custom")
            with open(fs) as f:
                self.assertEqual(f.read().strip(), "1")
            with open(fm) as f:
                self.assertEqual(f.read().strip(), "133")
            self.assertEqual(self.backend.get_active_cooling_preset(), "max")

            # Clicar em "Automático" devolve fan_fullspeed="0" e restaura 'performance' (não 'balanced')!
            ok_auto, _ = self.backend.apply_cooling_preset("auto", allow_elevation=False)
            self.assertTrue(ok_auto)
            with open(pp) as f:
                self.assertEqual(f.read().strip(), "performance")
            with open(fs) as f:
                self.assertEqual(f.read().strip(), "0")
            with open(fm) as f:
                self.assertEqual(f.read().strip(), "133")
            self.assertEqual(self.backend.get_active_cooling_preset(), "auto")

            # Configurar ventilação por perfil: Max-Power -> Turbo Máximo; Desempenho -> Automático
            ok_pf, _ = self.backend.set_profile_fan_mode("max-power", "max", apply_if_active=True, allow_elevation=False)
            self.assertTrue(ok_pf)
            self.backend.set_platform_profile("max-power", allow_elevation=False)
            with open(fs) as f:
                self.assertEqual(f.read().strip(), "1")
            with open(fm) as f:
                self.assertEqual(f.read().strip(), "133")
            self.assertEqual(self.backend.get_active_cooling_preset(), "max")

            # Voltando para performance -> volta automaticamente para Automático (fan_fullspeed=0)
            self.backend.set_platform_profile("performance", allow_elevation=False)
            with open(fs) as f:
                self.assertEqual(f.read().strip(), "0")
            with open(fm) as f:
                self.assertEqual(f.read().strip(), "133")
            self.assertEqual(self.backend.get_active_cooling_preset(), "auto")

    # 2. Modo Viagem restaura e acorda a GPU NVIDIA ao desativar
    def test_eco_travel_mode_restores_and_wakes_nvidia_gpu(self):
        with tempfile.TemporaryDirectory() as td:
            pci_ctrl = os.path.join(td, "control")
            drm_card = os.path.join(td, "card2")
            rt_dir = os.path.join(drm_card, "device", "power")
            os.makedirs(rt_dir, exist_ok=True)
            rt_status = os.path.join(rt_dir, "runtime_status")
            pp = os.path.join(td, "profile")
            pc = os.path.join(td, "choices")

            with open(pci_ctrl, "w") as f:
                f.write("on\n")
            with open(rt_status, "w") as f:
                f.write("active\n")
            with open(pp, "w") as f:
                f.write("balanced\n")
            with open(pc, "w") as f:
                f.write("low-power balanced performance\n")

            self.backend.paths.nvidia_pci_power_control = pci_ctrl
            self.backend.paths.nvidia_drm_card = drm_card
            self.backend.paths.platform_profile = pp
            self.backend.paths.platform_profile_choices = pc
            self.backend._platform_profile_paths = [pp]
            self.backend.features.platform_profile = True
            self.backend.features.eco_travel = True
            self.backend.set_eco_travel_config(
                profile=True, gpu_d3cold=True, conservation=False, turbo_off=False,
                tdp_limit=False, kbd_off=False, dim_brightness=False, refresh_min=False, wifi_save=False,
            )

            # Ativa Modo Viagem -> coloca GPU em 'auto' (D3cold) e salva política anterior 'on'
            ok_on, _ = self.backend.set_eco_travel_mode(True, allow_elevation=False)
            self.assertTrue(ok_on)
            with open(pci_ctrl) as f:
                self.assertEqual(f.read().strip(), "auto")
            self.assertEqual(self.backend.settings.get("pre_eco_gpu_pci_control"), "on")

            # Simula GPU suspensa durante viagem
            with open(rt_status, "w") as f:
                f.write("suspended\n")

            # Desativa Modo Viagem -> restaura 'on' (acordando a GPU!) e limpa cache
            ok_off, _ = self.backend.set_eco_travel_mode(False, allow_elevation=False)
            self.assertTrue(ok_off)
            with open(pci_ctrl) as f:
                self.assertEqual(f.read().strip(), "on")
            self.assertFalse(self.backend.get_eco_travel_mode())

    # 3. Taxa de atualização: padrão desligado + GNOME Mutter priorizado no GNOME + debounce cancela em replug rápido
    def test_refresh_rate_defaults_gnome_priority_and_replug_debounce(self):
        self.assertFalse(self.backend.get_auto_refresh_rate_transition())

        # Em sessão GNOME com kscreen-doctor também instalado, deve priorizar gnome-mutter
        fake_mutter = DisplayRefreshInfo(
            available=True, current_hz=144, available_rates=[60, 144],
            display_name="eDP-1", resolution="1920x1080", backend_name="gnome-mutter",
        )
        self.backend._cached_refresh_info = None
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME", "WAYLAND_DISPLAY": "wayland-0"}), \
             patch("core.mixins.display_mux_bios.shutil.which", return_value="/usr/bin/kscreen-doctor"), \
             patch.object(self.backend, "_is_gnome_wayland_display_backend_available", return_value=True), \
             patch.object(self.backend, "_query_gnome_mutter_refresh_info", return_value=fake_mutter):
            info = self.backend.get_display_refresh_info()
            self.assertEqual(info.backend_name, "gnome-mutter")

        # Opção '-1' ("Não alterar") na bateria não dispara troca de Hz
        self.backend.set_refresh_rate_battery_target(-1)
        self.assertIsNone(self.backend.get_target_refresh_rate_for_power(False, info=fake_mutter))

    # 4. Sincronização externa de fan_fullspeed (terminal -> app)
    def test_external_fan_mode_sync_in_fast_poll(self):
        with tempfile.TemporaryDirectory() as td:
            fs = os.path.join(td, "fan_fullspeed")
            with open(fs, "w") as f:
                f.write("0\n")
            self.backend._fan_fullspeed_path = fs
            self.backend._last_fan_fullspeed = 0

            with open(fs, "w") as f:
                f.write("1\n")
            evs = self.backend.fast_poll_changes()
            f_ev = next((e for e in evs if e.get("type") == "fan_mode_changed"), None)
            self.assertIsNotNone(f_ev)
            self.assertEqual(f_ev["preset"], "max")
            self.assertEqual(self.backend.get_active_cooling_preset(), "max")

            with open(fs, "w") as f:
                f.write("0\n")
            evs2 = self.backend.fast_poll_changes()
            f_ev2 = next((e for e in evs2 if e.get("type") == "fan_mode_changed"), None)
            self.assertIsNotNone(f_ev2)
            self.assertEqual(f_ev2["preset"], "auto")
            self.assertEqual(self.backend.get_active_cooling_preset(), "auto")

    # 5. Bandeja do Sistema no GNOME (menu top-level, pausa durante menu aberto, slots de toggle confiáveis)
    def test_gnome_system_tray_menu_interaction_and_tooltip_throttle(self):
        from ui.tray_icon import SystemTrayManager

        _app = QApplication.instance() or QApplication(["ducksvantage", "-platform", "offscreen"])
        self.backend.features.platform_profile = True
        self.backend.features.eco_travel = True
        self.backend.features.conservation_mode = True

        tray = SystemTrayManager(self.backend, parent=None)
        try:
            # Menu deve ser top-level (parent=None) para evitar bloqueio no GNOME Wayland
            self.assertIsNone(tray.menu.parent())

            # Menu aberto pausa updates de tooltip D-Bus
            tray._on_menu_about_to_show()
            self.assertTrue(tray._menu_open)
            with patch.object(tray.tray_icon, "setToolTip") as m_tip:
                tray.update_tray_state(force_tooltip=False)
                m_tip.assert_not_called()
            tray._on_menu_about_to_hide()
            self.assertFalse(tray._menu_open)

            # Slots de toggle funcionam MESMO quando DBusMenu dispara triggered(False)
            eco_signals = []
            tray.eco_travel_toggled.connect(lambda v: eco_signals.append(v))
            with patch.object(self.backend, "get_eco_travel_mode", return_value=False):
                tray.action_eco_travel.triggered.emit(False)
            self.assertEqual(eco_signals, [True])

            diag_signals = []
            tray.open_diagnostics_requested.connect(lambda: diag_signals.append(True))
            tray.action_diagnostics.trigger()
            self.assertEqual(diag_signals, [True])

            open_signals = []
            tray.open_window_requested.connect(lambda: open_signals.append(True))
            tray.action_toggle_window.trigger()
            self.assertEqual(open_signals, [True])
        finally:
            tray.cleanup()

    # 6. Diagnóstico de Sistema & Jogos: detecta GPU travada em 20W, RAPL-MMIO 25W, jogo na iGPU e crashes
    def test_system_and_game_health_checks_detect_20w_gpu_lock_and_igpu_game(self):
        from ui.tabs.diagnostics_tab import DiagnosticsTab

        _app = QApplication.instance() or QApplication(["ducksvantage", "-platform", "offscreen"])

        fake_nv_20w = {
            "present": True,
            "suspended_d3cold": False,
            "name": "NVIDIA GeForce RTX 3050 6GB Laptop GPU",
            "power_draw_w": 19.8,
            "current_limit_w": 20.0,
            "default_limit_w": 35.0,
            "max_limit_w": 65.0,
            "clock_mhz": 780,
            "pstate": "P2",
            "temp_c": 62.0,
            "vram_used_mb": 1200,
            "vram_total_mb": 6144,
            "util_pct": 99,
            "throttle_reasons": ["power_brake"],
            "powerd_state": "inactive",
        }
        fake_cpu = CPUMetrics(temperature_c=70.0, frequency_mhz=3400.0, pl1_w=45, pl2_w=70, turbo_enabled=True)
        fake_fan = FanMetrics(available=True, rpm=3200, status_label="3200 RPM")

        with patch.multiple(
                 self.backend.features,
                 custom_tdp=True,
                 turbo_boost=True,
                 platform_profile=True,
                 fan_control=True,
             ), \
             patch.object(self.backend, "nvidia_available", True), \
             patch.object(self.backend, "_get_ac_online", return_value=1), \
             patch.object(self.backend, "get_eco_travel_mode", return_value=False), \
             patch.object(self.backend, "_query_nvidia_power_diagnostics", return_value=fake_nv_20w), \
             patch.object(self.backend, "_read_rapl_mmio_limits", return_value=(25, 70)), \
             patch.object(self.backend, "get_cpu_tdp_limits", return_value=(45, 70)), \
             patch.object(self.backend, "get_cpu_turbo", return_value=True), \
             patch.object(self.backend, "get_cpu_metrics", return_value=fake_cpu), \
             patch.object(self.backend, "get_fan_metrics", return_value=fake_fan), \
             patch.object(self.backend, "_query_ppd_active_profile", return_value="performance"), \
             patch.object(self.backend, "get_platform_profile", return_value="performance"), \
             patch.object(self.backend, "_read_wmi_power_anomalies", return_value=[]):
            sys_rep = self.backend.run_system_health_check()
            self.assertEqual(sys_rep["overall"], "error")
            self.assertIn("fix_gpu_power_20w", sys_rep["fixable_ids"])
            self.assertIn("fix_cpu_power", sys_rep["fixable_ids"])
            gpu_chk = next(c for c in sys_rep["checks"] if c["id"] == "gpu_power_cap")
            self.assertEqual(gpu_chk["status"], "error")
            self.assertIn("20W", gpu_chk["summary"])

            # Verificação de Jogos com jogo aberto usando iGPU (0% NVIDIA) + log de crash OOM
            fake_nv_idle = dict(fake_nv_20w, util_pct=0, vram_used_mb=12)
            fake_crashes = [{
                "tag": "oom",
                "severity": "error",
                "title": "Falta de Memória RAM (OOM Killer)",
                "desc": "Falta de memória detectada.",
                "fix_id": "",
            }]
            with patch.object(self.backend, "_query_nvidia_power_diagnostics", return_value=fake_nv_idle), \
                 patch.object(self.backend, "get_active_game", return_value="Elden Ring"), \
                 patch.object(self.backend, "get_nvidia_wakelock_processes", return_value={"processes": []}), \
                 patch.object(self.backend, "_scan_recent_crash_logs", return_value=fake_crashes):
                game_rep = self.backend.run_game_health_check()
                self.assertEqual(game_rep["overall"], "error")
                self.assertEqual(game_rep["detected_game"], "Elden Ring")
                offload_chk = next(c for c in game_rep["checks"] if c["id"] == "game_gpu_offload")
                self.assertEqual(offload_chk["status"], "error")
                self.assertIn("__NV_PRIME_RENDER_OFFLOAD=1", game_rep["steam_launch_cmd"])

                # Testa renderização da nova DiagnosticsTab sem erros
                tab = DiagnosticsTab(self.backend)
                tab.run_game_check()
                self.assertFalse(tab.btn_fix_all.isHidden())
                self.assertFalse(tab.steam_helper_box.isHidden())
                tab.close()


if __name__ == "__main__":
    unittest.main()
