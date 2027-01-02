"""
Gerenciador do Ícone da Bandeja do Sistema (System Tray) para o Ducksvantage.
Totalmente compatível com GNOME (AppIndicator / KStatusNotifierItem DBusMenu) e KDE Plasma:
  - Menu top-level (QMenu(None)) sem parent oculto para evitar perda de cliques no GNOME Wayland.
  - Rastreamento de menu aberto (aboutToShow/aboutToHide): pausa updates D-Bus/tooltip enquanto
    o usuário interage com o menu, evitando que o appindicatorsupport descarte cliques.
  - Slots de toggle baseados no estado real do backend (não dependem do parâmetro 'checked' do DBusMenu).
  - Timer de reconexão automática caso a extensão AppIndicator do GNOME carregue após o login.
"""

import os
import shutil
import subprocess
import time
from core.qt_compat import (
    QSystemTrayIcon, QMenu, QAction, QIcon, QPixmap, QPainter,
    QColor, QBrush, QPen, QFont, Qt, Signal, QObject, QTimer, QApplication
)
from core.i18n import tr
from ui.theme_tokens import ThemeTokens
from ui.components import ensure_widget_popup_opaque

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_DIR = os.path.join(BASE_DIR, "assets", "icons")
APP_ICON_PATH = os.path.join(BASE_DIR, "assets", "app_icon.svg")


class SystemTrayManager(QObject):
    """Gerencia o ícone da bandeja e o menu de acesso rápido no GNOME e KDE Plasma."""
    profile_requested = Signal(str)
    preset_requested = Signal(str, str)
    refresh_rate_requested = Signal(int)
    game_auto_toggled = Signal(bool)
    touchpad_toggled = Signal(bool)
    conservation_toggled = Signal(bool)
    one_time_full_charge_toggled = Signal(bool)
    eco_travel_toggled = Signal(bool)
    autostart_toggled = Signal(bool)
    open_diagnostics_requested = Signal()
    open_window_requested = Signal()
    show_window_requested = Signal()
    quit_requested = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.tray_icon = QSystemTrayIcon(parent)
        self._last_tray_profile = None
        self._last_tooltip_text = ""
        self._last_tooltip_ts = 0.0
        self._menu_open = False
        self._preset_actions = []
        self._refresh_actions = {}
        self._presets_in_menu = False
        self._refresh_in_menu = False
        self._tray_retry_count = 0
        self._notify_procs = []

        self._create_menu()
        self._setup_events()
        self.update_tray_state(force_tooltip=True)

        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()
        else:
            # Em sessões GNOME (autostart), a extensão AppIndicator pode subir 2-15s depois do app
            self._tray_retry_timer = QTimer(self)
            self._tray_retry_timer.setInterval(2000)
            self._tray_retry_timer.timeout.connect(self._retry_show_tray)
            self._tray_retry_timer.start()

    def _retry_show_tray(self):
        self._tray_retry_count += 1
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.setContextMenu(self.menu)
            self.tray_icon.show()
            app = QApplication.instance()
            if app is not None:
                app.setQuitOnLastWindowClosed(False)
            self._tray_retry_timer.stop()
        elif self._tray_retry_count >= 30:
            self._tray_retry_timer.stop()

    def is_available(self) -> bool:
        """Indica se a bandeja do sistema está acessível e visível."""
        return QSystemTrayIcon.isSystemTrayAvailable() and self.tray_icon.isVisible()

    def cleanup(self) -> None:
        """Libera timers, ícone e menu da bandeja antes do encerramento do QApplication."""
        try:
            if hasattr(self, "_tray_retry_timer") and self._tray_retry_timer is not None:
                self._tray_retry_timer.stop()
        except Exception:
            pass
        try:
            self.tray_icon.hide()
            self.tray_icon.setContextMenu(None)
        except Exception:
            pass
        try:
            if hasattr(self, "menu") and self.menu is not None:
                self.menu.close()
                self.menu.deleteLater()
        except Exception:
            pass
        for proc in list(getattr(self, "_notify_procs", [])):
            try:
                proc.poll()
            except Exception:
                pass
        if hasattr(self, "_notify_procs"):
            self._notify_procs.clear()

    def _get_icon(self, filename: str) -> QIcon:
        path = os.path.join(ICON_DIR, filename)
        if os.path.exists(path):
            return QIcon(path)
        return QIcon()

    @staticmethod
    def _set_checked_quiet(action: QAction, value: bool) -> None:
        """Atualiza estado de check sem disparar sinais nem churn D-Bus desnecessário no GNOME."""
        val = bool(value)
        if action.isChecked() != val:
            action.blockSignals(True)
            action.setChecked(val)
            action.blockSignals(False)

    def _on_menu_about_to_show(self):
        self._menu_open = True
        self._sync_menu_checks()

    def _on_menu_about_to_hide(self):
        self._menu_open = False

    def _build_menu_stylesheet(self) -> str:
        return f"""
            QMenu {{
                background-color: {ThemeTokens.BG_SIDEBAR};
                color: {ThemeTokens.TEXT_WHITE_100};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: 8px;
                padding: 6px;
                font-family: {ThemeTokens.FONT_FAMILY};
                font-size: 12px;
            }}
            QMenu::item {{
                padding: 8px 24px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {ThemeTokens.BG_CARD_HOVER};
                color: {ThemeTokens.BORDER_CYAN};
            }}
            QMenu::separator {{
                height: 1px;
                background-color: {ThemeTokens.BORDER_DEFAULT};
                margin: 4px 8px;
            }}
        """

    def refresh_theme_styles(self):
        """Atualiza o estilo dos menus da bandeja quando o tema visual muda."""
        css = self._build_menu_stylesheet()
        for m in (getattr(self, "menu", None), getattr(self, "profile_menu", None), getattr(self, "presets_menu", None), getattr(self, "refresh_menu", None)):
            if m is not None:
                m.setStyleSheet(css)
                ensure_widget_popup_opaque(m)

    def _create_menu(self):
        # Menu top-level (parent=None) garante disparo confiável via DBusMenu no GNOME Wayland
        self.menu = QMenu(None)
        self.menu.setStyleSheet(self._build_menu_stylesheet())
        self.menu.aboutToShow.connect(self._on_menu_about_to_show)
        self.menu.aboutToHide.connect(self._on_menu_about_to_hide)

        # Cabeçalho Informativo
        model_label = self.backend.system_info.display_model_name
        self.title_action = QAction(f"Ducksvantage • {model_label}", self.menu)
        self.title_action.setIcon(self._get_icon("ducksvantage_logo.svg"))
        self.title_action.setEnabled(False)
        self.menu.addAction(self.title_action)
        self.menu.addSeparator()

        # Submenu de Perfis Térmicos (exibe apenas os perfis liberados pelo kernel)
        feat = self.backend.features
        supported_profiles = self.backend.get_supported_canonical_profiles()
        self.profile_menu = QMenu("Modos Térmicos", self.menu)
        self.profile_menu.setIcon(self._get_icon("power.svg"))
        self.profile_menu.setStyleSheet(self.menu.styleSheet())
        self.profile_menu.aboutToShow.connect(self._on_menu_about_to_show)
        self.profile_menu.aboutToHide.connect(self._on_menu_about_to_hide)

        self.action_quiet = QAction("Modo Silencioso", self.profile_menu)
        self.action_quiet.setIcon(self._get_icon("thermal_quiet.svg"))
        self.action_quiet.setCheckable(True)
        self.action_quiet.triggered.connect(self._on_select_quiet)
        if "low-power" in supported_profiles:
            self.profile_menu.addAction(self.action_quiet)
        else:
            self.action_quiet.setVisible(False)

        self.action_balanced = QAction("Modo Equilibrado", self.profile_menu)
        self.action_balanced.setIcon(self._get_icon("thermal_balanced.svg"))
        self.action_balanced.setCheckable(True)
        self.action_balanced.triggered.connect(self._on_select_balanced)
        if "balanced" in supported_profiles:
            self.profile_menu.addAction(self.action_balanced)
        else:
            self.action_balanced.setVisible(False)

        self.action_performance = QAction("Modo Desempenho", self.profile_menu)
        self.action_performance.setIcon(self._get_icon("thermal_performance.svg"))
        self.action_performance.setCheckable(True)
        self.action_performance.triggered.connect(self._on_select_performance)
        if "performance" in supported_profiles:
            self.profile_menu.addAction(self.action_performance)
        else:
            self.action_performance.setVisible(False)

        self.action_max_power = QAction("Desempenho Máximo (Max-Power)", self.profile_menu)
        self.action_max_power.setIcon(self._get_icon("thermal_max_power.svg"))
        self.action_max_power.setCheckable(True)
        self.action_max_power.triggered.connect(self._on_select_max_power)
        if bool(feat.max_power_profile or "max-power" in supported_profiles):
            self.profile_menu.addAction(self.action_max_power)
        else:
            self.action_max_power.setVisible(False)

        if feat.platform_profile and supported_profiles:
            self.menu.addMenu(self.profile_menu)
        else:
            self.profile_menu.menuAction().setVisible(False)

        # Submenu de Presets Personalizados (inserido apenas se houver presets salvos)
        self.presets_menu = QMenu("Presets Personalizados", self.menu)
        self.presets_menu.setIcon(self._get_icon("mode_custom.svg"))
        self.presets_menu.setStyleSheet(self.menu.styleSheet())
        self.presets_menu.aboutToShow.connect(self._on_menu_about_to_show)
        self.presets_menu.aboutToHide.connect(self._on_menu_about_to_hide)

        # Submenu de Taxa de Atualização (Hz) (inserido apenas se suportado com >1 taxa)
        self.refresh_menu = QMenu("Taxa de Atualização (Hz)", self.menu)
        self.refresh_menu.setIcon(self._get_icon("refresh.svg"))
        self.refresh_menu.setStyleSheet(self.menu.styleSheet())
        self.refresh_menu.aboutToShow.connect(self._on_menu_about_to_show)
        self.refresh_menu.aboutToHide.connect(self._on_menu_about_to_hide)

        # Âncora de inserção para submenus dinâmicos (evita submenus vazios ocultos no DBusMenu do GNOME)
        self._dynamic_anchor = self.menu.addSeparator()

        # Auto-Switch em Jogos
        self.action_game_auto = QAction("Auto-Switch em Jogos", self.menu)
        self.action_game_auto.setIcon(self._get_icon("game_controller.svg"))
        self.action_game_auto.setCheckable(True)
        self.action_game_auto.triggered.connect(self._on_toggle_game_auto)
        if feat.platform_profile:
            self.menu.addAction(self.action_game_auto)
        else:
            self.action_game_auto.setVisible(False)

        # Trava do Touchpad
        self.action_touchpad = QAction("Bloquear Touchpad", self.menu)
        self.action_touchpad.setIcon(self._get_icon("edge_touchpad.svg"))
        self.action_touchpad.setCheckable(True)
        self.action_touchpad.triggered.connect(self._on_toggle_touchpad)
        if feat.touchpad_control:
            self.menu.addAction(self.action_touchpad)
        else:
            self.action_touchpad.setVisible(False)

        # Modo Viagem (Eco-Mode Extremo)
        self.action_eco_travel = QAction("Modo Viagem (Economia Extrema)", self.menu)
        self.action_eco_travel.setIcon(self._get_icon("eco_travel.svg"))
        self.action_eco_travel.setCheckable(True)
        self.action_eco_travel.triggered.connect(self._on_toggle_eco_travel)
        if feat.eco_travel:
            self.menu.addAction(self.action_eco_travel)
        else:
            self.action_eco_travel.setVisible(False)

        # Modo de Conservação de Bateria
        self.action_conservation = QAction("Conservação da Bateria (~80%)", self.menu)
        self.action_conservation.setIcon(self._get_icon("edge_conservation.svg"))
        self.action_conservation.setCheckable(True)
        self.action_conservation.setEnabled(feat.conservation_mode)
        self.action_conservation.triggered.connect(self._on_toggle_conservation)
        if feat.conservation_mode:
            self.menu.addAction(self.action_conservation)
        else:
            self.action_conservation.setVisible(False)

        # Carregar até 100% Só Hoje
        self.action_one_time_full = QAction("Carregar até 100% Só Hoje", self.menu)
        self.action_one_time_full.setIcon(self._get_icon("power.svg"))
        self.action_one_time_full.setCheckable(True)
        self.action_one_time_full.setEnabled(feat.conservation_mode)
        self.action_one_time_full.triggered.connect(self._on_toggle_one_time_full)
        if feat.conservation_mode:
            self.menu.addAction(self.action_one_time_full)
        else:
            self.action_one_time_full.setVisible(False)

        # Inicialização Automática com o Sistema (XDG Autostart)
        self.action_autostart = QAction("Iniciar com o sistema", self.menu)
        self.action_autostart.setIcon(self._get_icon("power.svg"))
        self.action_autostart.setCheckable(True)
        self.action_autostart.triggered.connect(self._on_toggle_autostart)
        self.menu.addAction(self.action_autostart)

        self.menu.addSeparator()

        # Verificação Rápida de Sistema / Jogos
        self.action_diagnostics = QAction("Verificar Sistema / Jogos", self.menu)
        self.action_diagnostics.setIcon(self._get_icon("tools.svg"))
        self.action_diagnostics.triggered.connect(self._on_open_diagnostics)
        self.menu.addAction(self.action_diagnostics)

        # Abrir Janela (sempre traz para frente e ativa)
        self.action_toggle_window = QAction("Abrir Ducksvantage", self.menu)
        self.action_toggle_window.setIcon(self._get_icon("nav_dashboard.svg"))
        self.action_toggle_window.triggered.connect(self._on_open_window)
        self.menu.addAction(self.action_toggle_window)

        # Sair
        self.action_quit = QAction("Encerrar Aplicativo", self.menu)
        self.action_quit.setIcon(self._get_icon("quit.svg"))
        self.action_quit.triggered.connect(self._on_quit_clicked)
        self.menu.addAction(self.action_quit)

        self.rebuild_presets_menu()
        self.rebuild_refresh_menu()
        self.tray_icon.setContextMenu(self.menu)

    def _setup_events(self):
        self.tray_icon.activated.connect(self._on_tray_activated)

    def _on_tray_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_window_requested.emit()

    # Slots dedicados (100% confiáveis em GNOME DBusMenu / AppIndicator e KDE SNI)
    def _on_select_quiet(self, _checked: bool = False):
        self._menu_open = False
        self.profile_requested.emit("low-power")

    def _on_select_balanced(self, _checked: bool = False):
        self._menu_open = False
        self.profile_requested.emit("balanced")

    def _on_select_performance(self, _checked: bool = False):
        self._menu_open = False
        self.profile_requested.emit("performance")

    def _on_select_max_power(self, _checked: bool = False):
        self._menu_open = False
        self.profile_requested.emit("max-power")

    def _on_toggle_game_auto(self, _checked: bool = False):
        self._menu_open = False
        self.game_auto_toggled.emit(not bool(self.backend.get_game_auto_switch()))

    def _on_toggle_touchpad(self, _checked: bool = False):
        self._menu_open = False
        self.touchpad_toggled.emit(not bool(self.backend.get_touchpad_status()))

    def _on_toggle_eco_travel(self, _checked: bool = False):
        self._menu_open = False
        self.eco_travel_toggled.emit(not bool(self.backend.get_eco_travel_mode()))

    def _on_toggle_conservation(self, _checked: bool = False):
        self._menu_open = False
        self.conservation_toggled.emit(not bool(self.backend.get_conservation_mode()))

    def _on_toggle_one_time_full(self, _checked: bool = False):
        self._menu_open = False
        cur = bool(self.backend.get_one_time_full_charge_status().get("active", False))
        self.one_time_full_charge_toggled.emit(not cur)

    def _on_toggle_autostart(self, _checked: bool = False):
        self._menu_open = False
        self.autostart_toggled.emit(not bool(self.backend.get_autostart_enabled()))

    def _on_open_diagnostics(self, _checked: bool = False):
        self._menu_open = False
        self.open_diagnostics_requested.emit()

    def _on_open_window(self, _checked: bool = False):
        self._menu_open = False
        self.open_window_requested.emit()

    def _on_quit_clicked(self, _checked: bool = False):
        self._menu_open = False
        self.quit_requested.emit()

    def _generate_tray_pixmap(self, profile: str) -> QPixmap:
        """Gera um ícone procedural vetorial para a bandeja refletindo o perfil atual."""
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        prof_lower = profile.lower()
        if "max" in prof_lower or "custom" in prof_lower:
            accent_color = QColor(ThemeTokens.THERMAL_CUSTOM)
        elif "perf" in prof_lower:
            accent_color = QColor(ThemeTokens.THERMAL_PERFORMANCE)
        elif "low" in prof_lower or "quiet" in prof_lower:
            accent_color = QColor(ThemeTokens.THERMAL_QUIET)
        else:
            accent_color = QColor(ThemeTokens.THERMAL_BALANCED)

        painter.setBrush(QBrush(QColor(ThemeTokens.BG_APP)))
        painter.setPen(QPen(accent_color, 5))
        painter.drawEllipse(6, 6, 52, 52)

        painter.setPen(QColor(ThemeTokens.TEXT_WHITE_100))
        font = QFont(ThemeTokens.FONT_NAME, 20, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "D")

        painter.end()
        return pixmap

    def rebuild_presets_menu(self):
        """Reconstrói o submenu de presets salvos removendo-o do DBusMenu quando vazio."""
        self.presets_menu.clear()
        self._preset_actions = []
        feat = self.backend.features
        supported_profiles = self.backend.get_supported_canonical_profiles()
        has_perf_ctrl = any((
            bool(feat.platform_profile and supported_profiles),
            feat.cpu_governor,
            feat.turbo_boost,
            feat.custom_tdp,
            feat.refresh_rate,
        ))
        presets = self.backend.get_user_presets()
        show_presets = bool(has_perf_ctrl and presets)

        if show_presets:
            for p in presets:
                pid = str(p.get("id", ""))
                pname = str(p.get("name", pid))
                act = QAction(pname, self.presets_menu)
                act.setIcon(self._get_icon("mode_custom.svg"))
                act.triggered.connect(lambda _c=False, i=pid, n=pname: self._emit_preset(i, n))
                self.presets_menu.addAction(act)
                self._preset_actions.append(act)
            if not self._presets_in_menu:
                self.menu.insertMenu(self._dynamic_anchor, self.presets_menu)
                self._presets_in_menu = True
        else:
            if self._presets_in_menu:
                self.menu.removeAction(self.presets_menu.menuAction())
                self._presets_in_menu = False
        self.presets_menu.menuAction().setVisible(show_presets)

    def _emit_preset(self, pid: str, pname: str):
        self._menu_open = False
        self.preset_requested.emit(pid, pname)

    def _emit_refresh(self, hz: int):
        self._menu_open = False
        self.refresh_rate_requested.emit(hz)

    def rebuild_refresh_menu(self):
        """Reconstrói o submenu de taxas de atualização suportadas pelo painel."""
        self.refresh_menu.clear()
        self._refresh_actions = {}
        can_switch = False
        info = None
        if self.backend.features.refresh_rate:
            info = self.backend.get_display_refresh_info()
            can_switch = bool(info.available and len(info.available_rates) > 1)

        if can_switch and info is not None:
            for hz in info.available_rates:
                act = QAction(f"{hz} Hz", self.refresh_menu)
                act.setCheckable(True)
                act.setChecked(hz == info.current_hz)
                act.triggered.connect(lambda _c=False, h=hz: self._emit_refresh(h))
                self.refresh_menu.addAction(act)
                self._refresh_actions[hz] = act
            if not self._refresh_in_menu:
                self.menu.insertMenu(self._dynamic_anchor, self.refresh_menu)
                self._refresh_in_menu = True
        else:
            if self._refresh_in_menu:
                self.menu.removeAction(self.refresh_menu.menuAction())
                self._refresh_in_menu = False
        self.refresh_menu.menuAction().setVisible(can_switch)

    def _sync_menu_checks(self) -> str:
        """Sincroniza apenas os estados de seleção das ações que realmente mudaram."""
        prof = self.backend.normalize_profile(self.backend.get_platform_profile())

        self._set_checked_quiet(self.action_quiet, prof in ("low-power", "quiet"))
        self._set_checked_quiet(self.action_balanced, prof == "balanced")
        if self.action_max_power and self.action_max_power.isVisible():
            self._set_checked_quiet(self.action_performance, prof == "performance")
            self._set_checked_quiet(self.action_max_power, prof == "max-power")
        else:
            self._set_checked_quiet(self.action_performance, prof in ("performance", "max-power"))

        if self.backend.features.platform_profile:
            self._set_checked_quiet(self.action_game_auto, self.backend.get_game_auto_switch())
        if self.backend.features.touchpad_control:
            self._set_checked_quiet(self.action_touchpad, self.backend.get_touchpad_status())
        if self.backend.features.eco_travel:
            self._set_checked_quiet(self.action_eco_travel, self.backend.get_eco_travel_mode())
        if self.backend.features.conservation_mode:
            self._set_checked_quiet(self.action_conservation, self.backend.get_conservation_mode())
            if hasattr(self, "action_one_time_full"):
                ot_st = self.backend.get_one_time_full_charge_status()
                self._set_checked_quiet(self.action_one_time_full, bool(ot_st["active"]))
        self._set_checked_quiet(self.action_autostart, self.backend.get_autostart_enabled())

        if self.backend.features.refresh_rate and self._refresh_actions:
            cur_hz = self.backend.get_display_refresh_info().current_hz
            for hz, act in self._refresh_actions.items():
                self._set_checked_quiet(act, hz == cur_hz)

        return prof

    def update_tray_state(self, force_tooltip: bool = False):
        """
        Atualiza o ícone, o menu e a tooltip do system tray sem travar nem invalidar
        cliques no menu do GNOME AppIndicator.
        """
        if self._menu_open and not force_tooltip:
            return

        prof = self._sync_menu_checks()

        profile_changed = (prof != self._last_tray_profile)
        if profile_changed:
            self._last_tray_profile = prof
            self.tray_icon.setIcon(QIcon(self._generate_tray_pixmap(prof)))

        now = time.time()
        # Evita spam de NewToolTip a cada 1.5s no D-Bus (principal causa de menu travando no GNOME)
        if not force_tooltip and not profile_changed and (now - self._last_tooltip_ts) < 6.0:
            return

        bat = self.backend.get_battery_info()
        cpu = self.backend.get_cpu_metrics()
        gpu = self.backend.get_gpu_metrics()

        lines = [f"Ducksvantage ({self.backend.system_info.display_model_name})"]
        if self.backend.features.platform_profile:
            p_short = self.backend.get_profile_info(prof).get("short_title", prof.upper())
            lines.append(tr(f"• Perfil: {p_short}"))
            active_game = self.backend.get_active_game()
            if active_game:
                lines.append(tr(f"• Jogo/App: {active_game}"))
        if self.backend.features.refresh_rate:
            ref = self.backend.get_display_refresh_info()
            if ref.available:
                lines.append(tr(f"• Tela: {ref.current_hz} Hz"))
        if bat.available:
            temp_part = f" • {bat.temperature_c:.0f}°C" if getattr(bat, "temperature_available", False) and bat.temperature_c > 0 else ""
            bat_str = f"{bat.capacity_percent}% ({'Tomada' if bat.ac_connected else 'Bateria'}){temp_part}"
            lines.append(tr(f"• Bateria: {bat_str}"))
        if gpu.available:
            lines.append(f"• CPU: {cpu.temperature_c:.0f}°C | {gpu.short_name}: {gpu.temperature_c:.0f}°C")
        elif self.backend.paths.nvidia_drm_card:
            lines.append(tr(f"• CPU: {cpu.temperature_c:.0f}°C | {gpu.short_name}: Repouso"))
        else:
            lines.append(f"• CPU: {cpu.temperature_c:.0f}°C")

        tooltip_text = "\n".join(lines)
        if tooltip_text != self._last_tooltip_text or force_tooltip:
            self._last_tooltip_text = tooltip_text
            self._last_tooltip_ts = now
            self.tray_icon.setToolTip(tooltip_text)

    def send_native_notification(self, title: str, message: str, urgency: str = "normal"):
        """Envia notificação nativa sem duplicar alertas no GNOME e KDE Plasma."""
        notify_bin = shutil.which("notify-send")
        if notify_bin:
            try:
                cmd = [notify_bin, "-a", "Ducksvantage", "-u", urgency]
                if os.path.exists(APP_ICON_PATH):
                    cmd.extend(["-i", APP_ICON_PATH])
                cmd.extend([title, message])
                self._notify_procs = [p for p in getattr(self, "_notify_procs", []) if p.poll() is None]
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                if proc is not None and hasattr(proc, "poll"):
                    self._notify_procs.append(proc)
                return
            except Exception:
                pass

        try:
            icon_type = (
                QSystemTrayIcon.MessageIcon.Warning
                if urgency == "critical"
                else QSystemTrayIcon.MessageIcon.Information
            )
            if self.tray_icon.isSystemTrayAvailable():
                self.tray_icon.showMessage(title, message, icon_type, 6500)
        except Exception:
            pass
