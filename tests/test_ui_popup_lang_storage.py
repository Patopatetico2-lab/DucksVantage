"""
Testes focados para:
  1. Popups opacos (QComboBox/QMenu) e escape de '&' em SubTabSelector
  2. Prompt de reinício ao trocar idioma + tradução EN-US de diagnósticos e limpeza
  3. Diagnósticos aprofundados (Sistema & Jogos) + Analisador/Limpador Seguro de Disco
"""

import os
import tempfile
import unittest
from unittest.mock import patch, MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.qt_compat import QApplication, QComboBox, QMenu, Qt
from core.backend import HardwareBackend
from core.i18n import set_language, get_language, tr, apply_widget_translations
from ui.components import ensure_widget_popup_opaque, SubTabSelector
from ui.tabs.diagnostics_tab import DiagnosticsTab


class TestUiPopupLangAndStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        set_language("pt_BR")

    def test_opaque_popup_helper_clears_translucency(self):
        cb = QComboBox()
        cb.addItems(["Português (BR)", "English (US)"])
        container = cb.view().parentWidget()
        container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        ensure_widget_popup_opaque(cb)
        self.assertFalse(container.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertTrue(container.autoFillBackground())
        self.assertTrue(cb.view().autoFillBackground())
        self.assertTrue(cb.view().viewport().autoFillBackground())

        menu = QMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        ensure_widget_popup_opaque(menu)
        self.assertFalse(menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertTrue(menu.autoFillBackground())

    def test_subtab_selector_escapes_ampersand_in_pt_and_en(self):
        sel = SubTabSelector([
            ("prefs", "Preferências & Integração"),
            ("storage", "Limpeza & Armazenamento"),
        ])
        self.assertEqual(sel.buttons[0].text(), "Preferências && Integração")
        self.assertEqual(sel.buttons[1].text(), "Limpeza && Armazenamento")

        set_language("en_US")
        apply_widget_translations(sel)
        self.assertEqual(sel.buttons[0].text(), "Preferences && Integration")
        self.assertEqual(sel.buttons[1].text(), "Storage && Cleanup")

        set_language("pt_BR")
        apply_widget_translations(sel)
        self.assertEqual(sel.buttons[0].text(), "Preferências && Integração")

    def test_advanced_diagnostics_checks_and_en_us_translations(self):
        backend = HardwareBackend(skip_scan=True)
        try:
            set_language("en_US")
            sys_rep = backend.run_system_health_check()
            sys_ids = {c["id"] for c in sys_rep["checks"]}
            self.assertIn("disk_space", sys_ids)
            self.assertIn("swap_zram", sys_ids)
            self.assertNotIn("open_storage_cleaner", sys_rep["fixable_ids"])
            disk_chk = next(c for c in sys_rep["checks"] if c["id"] == "disk_space")
            self.assertEqual(disk_chk["title"], "Storage & Disk Space")

            game_rep = backend.run_game_health_check()
            game_ids = {c["id"] for c in game_rep["checks"]}
            self.assertIn("game_disk_shaders", game_ids)
            md = backend.format_diagnostic_report_markdown(game_rep, mode_label="Jogos")
            self.assertIn("Diagnostic Report", md)
        finally:
            backend.close()

    def test_storage_cleaner_allowlist_and_temp_cleanup(self):
        backend = HardwareBackend(skip_scan=True)
        try:
            # Allowlist rejeita alvos desconhecidos
            ok_bad, _msg_bad, freed_bad = backend.clean_storage_targets(["../../etc/passwd", "unknown_target"])
            self.assertFalse(ok_bad)
            self.assertEqual(freed_bad, 0)

            with tempfile.TemporaryDirectory() as tmpdir:
                payload = os.path.join(tmpdir, "cache_blob.bin")
                with open(payload, "wb") as f:
                    f.write(b"x" * (2 * 1024 * 1024))  # 2 MB
                proton_log = os.path.join(tmpdir, "steam-2208920.log")
                with open(proton_log, "wb") as f:
                    f.write(b"L" * (2 * 1024 * 1024))  # 2 MB

                fake_spec = [
                    {
                        "id": "thumbnails",
                        "title": "Cache de Miniaturas (Thumbnails)",
                        "category": "Cache",
                        "description": "Temp test cache",
                        "paths": [tmpdir],
                        "requires_root": False,
                        "safe_default": True,
                        "mode": "clear_dirs",
                    },
                    {
                        "id": "proton_logs",
                        "title": "Logs de Debug Proton / Steam (~/steam-*.log)",
                        "category": "Jogos",
                        "description": "Proton logs",
                        "paths": [tmpdir],
                        "glob_pattern": "steam-*.log",
                        "requires_root": False,
                        "safe_default": True,
                        "mode": "glob_files",
                    },
                ]
                with patch.object(backend, "_storage_target_specs", return_value=fake_spec):
                    scan = backend.scan_storage_usage()
                    self.assertTrue(scan["partitions"])
                    # Deduplicação Btrfs: mesmo dispositivo físico não pode repetir 7 subvolumes
                    devs = [p["device"] for p in scan["partitions"]]
                    self.assertEqual(len(devs), len(set(devs)))
                    self.assertEqual(scan["top_cache_dirs"], [])
                    found_ids = {i["id"] for i in scan["cleanable_items"]}
                    self.assertIn("proton_logs", found_ids)
                    self.assertIn("thumbnails", found_ids)

                    ok_p, msg_p, freed_p = backend.clean_storage_targets(["proton_logs"], allow_elevation=False)
                    self.assertTrue(ok_p, msg_p)
                    self.assertGreaterEqual(freed_p, 2 * 1024 * 1024)
                    self.assertFalse(os.path.exists(proton_log))
                    self.assertTrue(os.path.exists(payload))

                    ok, msg, freed = backend.clean_storage_targets(["thumbnails"], allow_elevation=False)
                    self.assertTrue(ok, msg)
                    self.assertGreaterEqual(freed, 2 * 1024 * 1024)
                    self.assertFalse(os.path.exists(payload))
                    self.assertTrue(os.path.isdir(tmpdir))
        finally:
            backend.close()

    def test_diagnostics_tab_renders_both_subtabs_and_storage(self):
        backend = HardwareBackend(skip_scan=True)
        try:
            tab = DiagnosticsTab(backend)
            tab.run_system_check(async_mode=False)
            self.assertGreater(tab.results_layout.count(), 0)
            tab.sub_tabs.set_current_index(1)
            tab.sub_stack.setCurrentIndex(1)
            tab.run_storage_scan(async_mode=False)
            self.assertFalse(tab.cleanup_card.isHidden())
            self.assertGreaterEqual(tab.partitions_layout.count(), 1)
            self.assertFalse(hasattr(tab, "partitions_card"))
            self.assertFalse(hasattr(tab, "cache_dirs_layout"))
            tab.cleanup_workers()
        finally:
            backend.close()

    def test_language_restart_prompt_triggers_restart_on_accept(self):
        from ui_main import MainWindow
        backend = HardwareBackend(skip_scan=True)
        win = MainWindow(backend)
        try:
            win.apply_ui_language("pt_BR", notify=False)
            restarted = []
            win._restart_app = lambda: restarted.append(True)

            with patch("ui_main.QMessageBox") as mock_mb:
                inst = MagicMock()
                btn_restart = MagicMock()
                btn_later = MagicMock()
                inst.addButton.side_effect = [btn_restart, btn_later]
                inst.clickedButton.return_value = btn_restart
                mock_mb.return_value = inst
                mock_mb.Icon = MagicMock()
                mock_mb.ButtonRole = MagicMock()

                win._on_user_language_changed("en_US")
                self.assertEqual(get_language(), "en_US")
                self.assertEqual(restarted, [True])
                self.assertEqual(inst.exec.call_count, 1)

                # Selecionar o mesmo idioma de novo não deve abrir novo prompt
                win._on_user_language_changed("en_US")
                self.assertEqual(inst.exec.call_count, 1)
        finally:
            win._shutdown_resources()
            win.close()


    def test_readonly_subdirs_and_root_package_clean_commands(self):
        backend = HardwareBackend(skip_scan=True)
        try:
            # 1) Diretórios/arquivos read-only (0555/0444 comuns em yay/paru/go/Trash) devem ser apagados
            with tempfile.TemporaryDirectory() as tmpdir:
                ro_sub = os.path.join(tmpdir, "ro_build_dir")
                os.makedirs(ro_sub)
                ro_file = os.path.join(ro_sub, "artifact.o")
                with open(ro_file, "wb") as f:
                    f.write(b"Z" * (2 * 1024 * 1024))
                os.chmod(ro_file, 0o444)
                os.chmod(ro_sub, 0o555)

                fake_spec = [{
                    "id": "aur_cache",
                    "title": "Cache de Compilação AUR (yay / paru)",
                    "category": "Pacotes",
                    "description": "AUR build cache",
                    "paths": [tmpdir],
                    "requires_root": False,
                    "safe_default": True,
                    "mode": "clear_dirs",
                }]
                with patch.object(backend, "_storage_target_specs", return_value=fake_spec):
                    ok, msg, freed = backend.clean_storage_targets(["aur_cache"], allow_elevation=False)
                    self.assertTrue(ok, msg)
                    self.assertGreaterEqual(freed, 2 * 1024 * 1024)
                    self.assertFalse(os.path.exists(ro_sub))

            # 2) Comandos root de pacotes/logs devem limpar tudo que o scanner reporta (nunca deixar preso)
            captured_cmds = []

            def _fake_run(cmd, *args, **kwargs):
                captured_cmds.append(cmd)
                m = MagicMock()
                m.returncode = 0
                m.stdout = ""
                m.stderr = ""
                return m

            with patch("core.mixins.storage_cleaner.os.geteuid", return_value=0), \
                 patch("core.mixins.storage_cleaner.shutil.which", return_value="/usr/bin/journalctl"), \
                 patch("core.mixins.storage_cleaner.subprocess.run", side_effect=_fake_run):
                ok_r, msg_r, _ = backend.clean_storage_targets(
                    ["pacman_cache", "apt_cache", "dnf_cache", "journal_logs", "coredumps"],
                    allow_elevation=True,
                )
                self.assertTrue(ok_r, msg_r)
                self.assertTrue(captured_cmds)
                joined_cmd = " ".join(str(x) for x in captured_cmds[-1])
                self.assertIn("find /var/cache/pacman/pkg -mindepth 1", joined_cmd)
                self.assertIn("apt-get clean", joined_cmd)
                self.assertIn("dnf clean all", joined_cmd)
                self.assertIn("journalctl --rotate", joined_cmd)
                self.assertIn("find /var/lib/systemd/coredump -mindepth 1", joined_cmd)
        finally:
            backend.close()


    def test_camera_power_and_dashboard_edge_controls(self):
        from ui.dashboard import VantageDashboardView
        backend = HardwareBackend(skip_scan=True)
        try:
            self.assertIn("ppt_pl1_tau", backend.PROMOTED_BIOS_ATTR_IDS)
            with tempfile.TemporaryDirectory() as td:
                cam_p = os.path.join(td, "camera_power")
                with open(cam_p, "w") as f:
                    f.write("1\n")
                backend.paths.camera_power = cam_p
                backend.features.camera_power = True
                backend.features.fn_lock = True
                self.assertTrue(backend.get_camera_power())
                ok, _ = backend.set_camera_power(False, allow_elevation=False)
                self.assertTrue(ok)
                self.assertFalse(backend.get_camera_power())

                dash = VantageDashboardView(backend)
                self.assertFalse(dash.item_camera_privacy.isHidden())
                self.assertFalse(dash.item_fn_lock.isHidden())
                self.assertFalse(dash.snapshot_card.isHidden())
                dash.update_telemetry()
                self.assertTrue(dash.item_camera_privacy.switch.isChecked())
                dash.close()
        finally:
            backend.close()

    def test_seed_recommended_lenovo_presets_and_basic_mode_declutter(self):
        from ui.tabs.performance_tab import PerformanceTab
        with tempfile.TemporaryDirectory() as td:
            cfg_p = os.path.join(td, "settings.json")
            with patch("core.settings.CONFIG_FILE", cfg_p), patch("core.settings.CONFIG_DIR", td):
                backend = HardwareBackend(skip_scan=True)
                try:
                    backend.settings.set("user_presets", [])
                    self.assertEqual(backend.get_user_presets(), [])
                    ok, _msg, added = backend.seed_recommended_lenovo_presets()
                    self.assertTrue(ok)
                    self.assertEqual(added, 3)
                    self.assertEqual(len(backend.get_user_presets()), 3)

                    backend.features.platform_profile = True
                    backend.features.fan_control = True
                    perf = PerformanceTab(backend)
                    perf.set_advanced_mode(False)
                    self.assertTrue(perf.profile_fan_box.isHidden())
                    perf.set_advanced_mode(True)
                    self.assertFalse(perf.profile_fan_box.isHidden())
                    perf.close()
                finally:
                    backend.close()


if __name__ == "__main__":
    unittest.main()
