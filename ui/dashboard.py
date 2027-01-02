"""
Dashboard Principal do Ducksvantage (ui/dashboard.py) — Estilo 3 (Vantage Refinado).
Layout assimétrico 65% Esquerda / 35% Direita em paleta grafite/obsidiana fosca:
- Esquerda (65%): 3 Gauges Circulares finos + Seletor compacto de Modo Térmico
  + Card de Histórico Térmico (2 min) com barra de status inline limpa.
- Direita (35%): Painel único EDGE (LEGION / LOQ / LENOVO EDGE) em lista com divisores finos 1px
  (sem caixas aninhadas dentro de caixas).
"""

import os
import shutil
import time
from core.qt_compat import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QFrame, QScrollArea, QPushButton, QProgressBar, Qt, QFont,
    Signal, QSizePolicy
)
from core.i18n import tr
from core.permissions import PermissionsManager
from ui.theme_tokens import ThemeTokens
from ui.gauges import HardwareGaugesCard
from ui.components import ToggleSwitch, StatusBadge
from ui.widgets import LiveThermalChart


class ThermalBlock(QFrame):
    """Cartão compacto de seleção de modo térmico (Estilo 3)."""
    clicked = Signal(str)

    def __init__(self, mode_id: str, title: str, subtitle: str, icon_file: str, accent_color: str, parent=None):
        super().__init__(parent)
        self.mode_id = mode_id
        self.accent_color = accent_color
        self.is_active = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(2)

        # Mantido para compatibilidade sem poluir visualmente
        self.badge = QLabel("ATIVO")
        self.badge.setVisible(False)

        self.title_lbl = QLabel(title)
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        layout.addWidget(self.title_lbl)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 8))
        layout.addWidget(self.sub_lbl)

        self.update_style()

    def set_active(self, active: bool):
        self.is_active = active
        self.badge.setVisible(False)
        self.update_style()

    def update_style(self):
        if self.is_active:
            self.setStyleSheet(f"""
                ThermalBlock {{
                    background-color: {ThemeTokens.BG_CARD_ACTIVE};
                    border: 1.5px solid {self.accent_color};
                    border-radius: 7px;
                }}
            """)
            self.title_lbl.setStyleSheet(f"color: {self.accent_color}; background: transparent;")
            self.sub_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; background: transparent;")
        else:
            self.setStyleSheet(f"""
                ThermalBlock {{
                    background-color: {ThemeTokens.BG_HEADER};
                    border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                    border-radius: 7px;
                }}
                ThermalBlock:hover {{
                    background-color: {ThemeTokens.BG_CARD_HOVER};
                    border-color: {ThemeTokens.BORDER_HOVER};
                }}
            """)
            self.title_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; background: transparent;")
            self.sub_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; background: transparent;")

    def mousePressEvent(self, event):
        if not self.isEnabled():
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.mode_id)
        super().mousePressEvent(event)


class EdgeControlItem(QFrame):
    """Linha limpa de controle do painel EDGE com divisor inferior sutil (sem mini-card aninhado)."""
    toggled = Signal(bool)

    def __init__(self, icon_file: str, title: str, subtitle: str, supported: bool = True, parent=None):
        super().__init__(parent)
        self.supported = supported
        self._default_sub = subtitle
        self.setStyleSheet(f"""
            EdgeControlItem {{
                background-color: transparent;
                border: none;
                border-bottom: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: 0px;
            }}
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 9, 2, 9)
        layout.setSpacing(10)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)

        self.t_label = QLabel(title)
        self.t_label.setWordWrap(True)
        self.t_label.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.Medium))
        self.t_label.setStyleSheet(
            f"color: {ThemeTokens.TEXT_WHITE_100 if supported else ThemeTokens.TEXT_WHITE_40}; background: transparent;"
        )
        text_layout.addWidget(self.t_label)

        self.sub_label = QLabel(subtitle if supported else "Não suportado")
        self.sub_label.setWordWrap(True)
        self.sub_label.setFont(QFont(ThemeTokens.FONT_NAME, 8))
        self.sub_label.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; background: transparent;")
        self.sub_label.setVisible(bool(subtitle and supported))
        text_layout.addWidget(self.sub_label)

        layout.addLayout(text_layout, stretch=1)

        self.switch = ToggleSwitch()
        self.switch.setEnabled(supported)
        self.switch.toggled.connect(self.toggled.emit)
        layout.addWidget(self.switch)

    def set_checked(self, checked: bool):
        if self.switch.isChecked() != checked:
            self.switch.blockSignals(True)
            self.switch.setChecked(checked)
            self.switch.blockSignals(False)

    def set_subtitle(self, text: str, highlight_color: str = ""):
        self.sub_label.setText(text)
        if highlight_color:
            self.sub_label.setStyleSheet(f"color: {highlight_color}; background: transparent;")
            self.sub_label.setVisible(True)
        else:
            self.sub_label.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; background: transparent;")
            self.sub_label.setVisible(bool(text and self.supported))


class KeyboardBacklightEdgeItem(QFrame):
    """Linha limpa inline para o brilho do teclado (Desl | Baixo | Alto) sem caixa aninhada."""
    level_requested = Signal(int)

    def __init__(self, supported: bool = True, max_level: int = 2, parent=None):
        super().__init__(parent)
        self.supported = supported
        self.max_level = max(1, int(max_level))
        self.current_level = 0

        self.setStyleSheet("""
            KeyboardBacklightEdgeItem {
                background-color: transparent;
                border: none;
                border-radius: 0px;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 9, 2, 4)
        layout.setSpacing(6)

        title = QLabel("Luz do Teclado")
        title.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.Medium))
        title.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; background: transparent;")
        layout.addWidget(title)
        layout.addStretch()

        pill_frame = QFrame()
        pill_frame.setObjectName("kbdPillFrame")
        pill_frame.setStyleSheet(f"""
            QFrame#kbdPillFrame {{
                background-color: {ThemeTokens.BG_SURFACE_DEEP};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: 6px;
            }}
        """)
        btn_row = QHBoxLayout(pill_frame)
        btn_row.setContentsMargins(2, 2, 2, 2)
        btn_row.setSpacing(2)

        self.buttons = []
        if self.max_level == 1:
            labels = [("Desl", 0), ("Lig", 1)]
        elif self.max_level == 2:
            labels = [("Desl", 0), ("Baixo", 1), ("Alto", 2)]
        else:
            mid = max(2, self.max_level // 2) if self.max_level >= 3 else 1
            if mid >= self.max_level:
                labels = [("Desl", 0), ("Baixo", 1), ("Alto", self.max_level)]
            else:
                labels = [("Desl", 0), ("Baixo", 1), ("Méd", mid), ("Alto", self.max_level)]

        for text, lvl in labels:
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor if supported else Qt.CursorShape.ArrowCursor)
            btn.setEnabled(supported)
            btn.setFixedHeight(22)
            btn.setFont(QFont(ThemeTokens.FONT_NAME, 8, QFont.Weight.DemiBold))
            btn.clicked.connect(lambda checked, l=lvl: self.level_requested.emit(l))
            btn_row.addWidget(btn)
            self.buttons.append((btn, lvl))

        layout.addWidget(pill_frame)
        self.set_level(0)

    def set_level(self, level: int):
        self.current_level = level
        for btn, lvl in self.buttons:
            is_sel = (lvl == level) and self.supported
            if is_sel:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {ThemeTokens.BG_CARD_ACTIVE};
                        color: {ThemeTokens.TEXT_WHITE_100};
                        border: 1px solid {ThemeTokens.ACCENT_STEEL};
                        border-radius: 4px;
                        padding: 0px 6px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        color: {ThemeTokens.TEXT_LIGHT_GRAY if self.supported else ThemeTokens.TEXT_WHITE_40};
                        border: none;
                        border-radius: 4px;
                        padding: 0px 6px;
                    }}
                    QPushButton:hover {{
                        color: {ThemeTokens.TEXT_WHITE_100};
                    }}
                """)


class VantageDashboardView(QWidget):
    """Visualização principal do Dashboard Ducksvantage — Estilo 3 (65% Esquerda / 35% Direita)."""
    profile_requested = Signal(str)
    fn_q_cycle_requested = Signal()
    eco_travel_toggled = Signal(bool)
    game_auto_toggled = Signal(bool)
    conservation_toggled = Signal(bool)
    rapid_charge_toggled = Signal(bool)
    touchpad_toggled = Signal(bool)
    fn_lock_toggled = Signal(bool)
    camera_privacy_toggled = Signal(bool)
    kbd_backlight_requested = Signal(int)
    refresh_rate_requested = Signal(int)
    preset_quick_requested = Signal(str, str)
    open_eco_settings_requested = Signal()
    open_presets_requested = Signal()
    open_storage_cleaner_requested = Signal()
    release_nvidia_requested = Signal()
    open_diagnostics_requested = Signal()
    csv_export_requested = Signal()
    install_udev_requested = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._last_disk_poll_ts = 0.0
        self._hz_pill_buttons = []
        feat = self.backend.features

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        container.setObjectName("tabScrollContent")
        main_layout = QHBoxLayout(container)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # =====================================================================
        # COLUNA ESQUERDA (65%)
        # =====================================================================
        left_col = QVBoxLayout()
        left_col.setSpacing(14)

        # 0. Banner contextual de permissões (visível apenas se faltarem permissões ou regras UDEV desatualizadas)
        self.perm_banner = QFrame()
        self.perm_banner.setObjectName("permBanner")
        self.perm_banner.setStyleSheet(f"""
            QFrame#permBanner {{
                background-color: #262015;
                border: 1px solid {ThemeTokens.COLOR_WARNING};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """)
        pb_row = QHBoxLayout(self.perm_banner)
        pb_row.setContentsMargins(14, 10, 14, 10)
        pb_row.setSpacing(10)

        self.lbl_perm_banner = QLabel(
            "Permissões de controle pendentes — configure uma única vez para trocar modos térmicos, ventoinhas e bateria sem senha."
        )
        self.lbl_perm_banner.setWordWrap(True)
        self.lbl_perm_banner.setStyleSheet("color: #fde68a; font-size: 11px; font-weight: 500; border: none;")
        pb_row.addWidget(self.lbl_perm_banner, stretch=1)

        self.btn_banner_install_udev = QPushButton("Configurar Acesso Sem Senha")
        self.btn_banner_install_udev.setProperty("class", "primaryButton")
        self.btn_banner_install_udev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_install_udev.setFixedHeight(28)
        self.btn_banner_install_udev.clicked.connect(self.install_udev_requested.emit)
        pb_row.addWidget(self.btn_banner_install_udev)

        self.perm_banner.setVisible(False)
        left_col.addWidget(self.perm_banner)

        # 1. Card dos 3 Gauges Circulares Refinados
        self.gauges_card = HardwareGaugesCard()
        left_col.addWidget(self.gauges_card)

        # 2. Seletor Compacto de Modo Térmico
        self.thermal_card = QFrame()
        self.thermal_card.setProperty("class", "vantageCard")
        self.thermal_card.setStyleSheet(f"""
            QFrame.vantageCard {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """)
        th_layout = QVBoxLayout(self.thermal_card)
        th_layout.setContentsMargins(14, 12, 14, 14)
        th_layout.setSpacing(10)

        supported_profiles = self.backend.get_supported_canonical_profiles()
        prof_labels_map = {
            "low-power": "Silencioso",
            "balanced": "Equilibrado",
            "performance": "Desempenho",
            "max-power": "Max-Power",
        }
        supported_names = ", ".join(prof_labels_map[p] for p in supported_profiles if p in prof_labels_map) or "perfis disponíveis"

        th_header = QHBoxLayout()
        th_title = QLabel("Modo Térmico")
        th_title.setFont(QFont(ThemeTokens.FONT_NAME, 12, QFont.Weight.DemiBold))
        th_title.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        th_header.addWidget(th_title)
        th_header.addStretch()

        shortcut_btn = QPushButton("Fn+Q")
        shortcut_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        shortcut_btn.setFixedHeight(24)
        shortcut_btn.setFont(QFont(ThemeTokens.FONT_NAME, 9, QFont.Weight.DemiBold))
        shortcut_btn.setToolTip(
            f"Pressione Fn + Q no teclado ou clique aqui para alternar entre: {supported_names}."
        )
        shortcut_btn.setStyleSheet(f"""
            QPushButton {{
                color: {ThemeTokens.TEXT_WHITE_80};
                background-color: {ThemeTokens.BG_CARD_HOVER};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                padding: 2px 10px;
                border-radius: 5px;
            }}
            QPushButton:hover {{
                border-color: {ThemeTokens.ACCENT_STEEL};
                color: {ThemeTokens.TEXT_WHITE_100};
            }}
        """)
        shortcut_btn.clicked.connect(self.fn_q_cycle_requested.emit)
        th_header.addWidget(shortcut_btn)
        th_layout.addLayout(th_header)

        blocks_row = QHBoxLayout()
        blocks_row.setSpacing(6)

        self.block_quiet = ThermalBlock(
            "low-power", "Silencioso", "Baixo ruído",
            "thermal_quiet.svg", ThemeTokens.THERMAL_QUIET
        )
        self.block_quiet.clicked.connect(self.profile_requested.emit)
        self.block_quiet.setVisible("low-power" in supported_profiles)
        blocks_row.addWidget(self.block_quiet)

        self.block_balanced = ThermalBlock(
            "balanced", "Equilibrado", "Uso diário",
            "thermal_balanced.svg", ThemeTokens.THERMAL_BALANCED
        )
        self.block_balanced.clicked.connect(self.profile_requested.emit)
        self.block_balanced.setVisible("balanced" in supported_profiles)
        blocks_row.addWidget(self.block_balanced)

        self.block_perf = ThermalBlock(
            "performance", "Desempenho", "Jogos",
            "thermal_performance.svg", ThemeTokens.THERMAL_PERFORMANCE
        )
        self.block_perf.clicked.connect(self.profile_requested.emit)
        self.block_perf.setVisible("performance" in supported_profiles)
        blocks_row.addWidget(self.block_perf)

        self.block_max_power = ThermalBlock(
            "max-power", "Max-Power", "Máximo",
            "thermal_max_power.svg", ThemeTokens.ACCENT_STEEL
        )
        self.block_max_power.clicked.connect(self.profile_requested.emit)
        self.block_max_power.setVisible(bool(feat.max_power_profile or "max-power" in supported_profiles))
        blocks_row.addWidget(self.block_max_power)

        th_layout.addLayout(blocks_row)
        self.thermal_card.setVisible(bool(feat.platform_profile and supported_profiles))
        left_col.addWidget(self.thermal_card)

        # 3. Card de Histórico Térmico + Resumo Inline de Sistema (sem 6 subcaixas)
        self.live_chart_card = QFrame()
        self.live_chart_card.setProperty("class", "vantageCard")
        self.live_chart_card.setStyleSheet(f"""
            QFrame.vantageCard {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """)
        lc_layout = QVBoxLayout(self.live_chart_card)
        lc_layout.setContentsMargins(14, 14, 14, 12)
        lc_layout.setSpacing(10)

        lc_header = QHBoxLayout()
        lc_header.setSpacing(4)
        lc_title = QLabel("Histórico")
        lc_title.setToolTip("Histórico térmico dos últimos 2 minutos")
        lc_title.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        lc_title.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        lc_header.addWidget(lc_title)
        lc_header.addStretch()

        self.throttling_badge = StatusBadge(
            "SEM THROTTLING",
            bg_color=ThemeTokens.BG_CARD_HOVER,
            text_color=ThemeTokens.STATUS_GREEN,
        )
        self.throttling_badge.setVisible(feat.thermal_throttling)
        lc_header.addWidget(self.throttling_badge)

        self.live_peaks_badge = StatusBadge(
            "--°C / --°C",
            bg_color="transparent",
            text_color=ThemeTokens.TEXT_LIGHT_GRAY,
        )
        lc_header.addWidget(self.live_peaks_badge)
        lc_layout.addLayout(lc_header)

        lc_tools = QHBoxLayout()
        lc_tools.setSpacing(6)
        self.chart_mode_buttons = {}
        for mode_id, mode_lbl in (("temp", "°C"), ("power", "W"), ("fan", "RPM")):
            mb = QPushButton(mode_lbl)
            mb.setCursor(Qt.CursorShape.PointingHandCursor)
            mb.setFixedHeight(22)
            mb.clicked.connect(lambda _c=False, m=mode_id: self._on_chart_mode_selected(m))
            lc_tools.addWidget(mb)
            self.chart_mode_buttons[mode_id] = mb
        lc_tools.addStretch()

        self.btn_export_csv = QPushButton("CSV")
        self.btn_export_csv.setToolTip("Exportar amostras do gráfico ao vivo para CSV")
        self.btn_export_csv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_csv.setFixedHeight(22)
        self.btn_export_csv.setStyleSheet(f"""
            QPushButton {{
                background-color: {ThemeTokens.BG_CARD_HOVER};
                color: {ThemeTokens.TEXT_LIGHT_GRAY};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: 5px;
                padding: 1px 8px;
                font-size: 10px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                border-color: {ThemeTokens.ACCENT_STEEL};
                color: {ThemeTokens.TEXT_WHITE_100};
            }}
        """)
        self.btn_export_csv.clicked.connect(self.csv_export_requested.emit)
        lc_tools.addWidget(self.btn_export_csv)

        self.btn_reset_peaks = QPushButton("Zerar")
        self.btn_reset_peaks.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_peaks.setFixedHeight(22)
        self.btn_reset_peaks.setStyleSheet(self.btn_export_csv.styleSheet())
        self.btn_reset_peaks.clicked.connect(self._on_reset_thermal_peaks)
        lc_tools.addWidget(self.btn_reset_peaks)
        lc_layout.addLayout(lc_tools)

        self.live_thermal_chart = LiveThermalChart()
        self._on_chart_mode_selected("temp")
        lc_layout.addWidget(self.live_thermal_chart)

        # Divisor + Barra horizontal limpa de sistema (SSD | Fans | GPU | CPU)
        div_line = QFrame()
        div_line.setFixedHeight(1)
        div_line.setStyleSheet(f"background-color: {ThemeTokens.BORDER_DEFAULT};")
        lc_layout.addWidget(div_line)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(2, 2, 2, 0)
        footer_row.setSpacing(6)

        self.lbl_ssd_model = self._add_inline_stat(footer_row, "SSD", "--")
        footer_row.addWidget(self._make_v_sep())
        self.lbl_ssd_temp = self._add_inline_stat(footer_row, "Temp", "--°C")
        footer_row.addWidget(self._make_v_sep())
        self.lbl_fan_rpm = self._add_inline_stat(footer_row, "Fans", "--")
        footer_row.addWidget(self._make_v_sep())
        self.lbl_gpu_state = self._add_inline_stat(footer_row, "GPU", "--")
        footer_row.addStretch()

        lc_layout.addLayout(footer_row)

        left_col.addWidget(self.live_chart_card)

        # 4. Card Slim "Resumo do Sistema" (GPU D3cold / Último Jogo / SSD)
        self.snapshot_card = QFrame()
        self.snapshot_card.setProperty("class", "vantageCard")
        self.snapshot_card.setStyleSheet(f"""
            QFrame.vantageCard {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """)
        sn_l = QHBoxLayout(self.snapshot_card)
        sn_l.setContentsMargins(14, 10, 14, 10)
        sn_l.setSpacing(10)

        self.lbl_snap_gpu = QLabel("GPU: --")
        self.lbl_snap_gpu.setWordWrap(True)
        self.lbl_snap_gpu.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; font-size: 10px; font-weight: 600;")
        sn_l.addWidget(self.lbl_snap_gpu, stretch=1)

        self.btn_snap_sleep_gpu = QPushButton("Repouso 0W")
        self.btn_snap_sleep_gpu.setProperty("class", "secondaryButton")
        self.btn_snap_sleep_gpu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_snap_sleep_gpu.setFixedHeight(24)
        self.btn_snap_sleep_gpu.setToolTip("Verifica apps mantendo a GPU NVIDIA acordada e libera para economizar bateria.")
        self.btn_snap_sleep_gpu.clicked.connect(self.release_nvidia_requested.emit)
        self.btn_snap_sleep_gpu.setVisible(False)
        sn_l.addWidget(self.btn_snap_sleep_gpu)

        sn_l.addWidget(self._make_v_sep())

        self.lbl_snap_session = QLabel("Sessão: --")
        self.lbl_snap_session.setWordWrap(True)
        self.lbl_snap_session.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
        sn_l.addWidget(self.lbl_snap_session, stretch=1)

        left_col.addWidget(self.snapshot_card)
        left_col.addStretch()

        main_layout.addLayout(left_col, stretch=65)

        # =====================================================================
        # COLUNA DIREITA (35%) - PAINEL ÚNICO EDGE COM DIVISORES FINOS
        # =====================================================================
        self.edge_card = QFrame()
        self.edge_card.setProperty("class", "vantageCard")
        self.edge_card.setStyleSheet(f"""
            QFrame.vantageCard {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """)
        edge_layout = QVBoxLayout(self.edge_card)
        edge_layout.setContentsMargins(14, 14, 14, 14)
        edge_layout.setSpacing(0)

        edge_header = QHBoxLayout()
        edge_header.setContentsMargins(2, 0, 2, 8)
        self.edge_title_lbl = QLabel(self.backend.system_info.edge_panel_title.split("•")[0].strip())
        self.edge_title_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 12, QFont.Weight.DemiBold))
        self.edge_title_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; letter-spacing: 0.4px;")
        edge_header.addWidget(self.edge_title_lbl)
        edge_header.addStretch()
        edge_layout.addLayout(edge_header)

        # Controles rápidos em lista limpa
        self.item_eco_travel = EdgeControlItem(
            "eco_travel.svg",
            "Modo Viagem",
            self.backend.get_eco_travel_summary(),
            supported=feat.eco_travel,
        )
        self.item_eco_travel.toggled.connect(self.eco_travel_toggled.emit)
        self.item_eco_travel.setVisible(feat.eco_travel)
        edge_layout.addWidget(self.item_eco_travel)

        self.btn_eco_customize = QPushButton("Personalizar Modo Viagem →")
        self.btn_eco_customize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eco_customize.setFixedHeight(20)
        self.btn_eco_customize.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {ThemeTokens.ACCENT_STEEL}; "
            f"font-size: 9px; font-weight: 600; text-align: left; padding: 0px 2px; }}"
            f"QPushButton:hover {{ color: {ThemeTokens.TEXT_WHITE_100}; }}"
        )
        self.btn_eco_customize.clicked.connect(self.open_eco_settings_requested.emit)
        self.btn_eco_customize.setVisible(feat.eco_travel)
        edge_layout.addWidget(self.btn_eco_customize)

        self._game_auto_default_sub = (
            "Ativa Max-Power / Desempenho em jogos"
            if feat.max_power_profile
            else "Ativa Desempenho em jogos"
        )
        self.item_game_auto = EdgeControlItem(
            "game_controller.svg",
            "Auto-Switch em Jogos",
            self._game_auto_default_sub,
            supported=feat.platform_profile,
        )
        self.item_game_auto.toggled.connect(self.game_auto_toggled.emit)
        self.item_game_auto.setVisible(feat.platform_profile)
        edge_layout.addWidget(self.item_game_auto)

        self.item_conservation = EdgeControlItem(
            "edge_conservation.svg",
            "Conservação 80%",
            "Limita carga em ~80%.",
            supported=feat.conservation_mode,
        )
        self.item_conservation.toggled.connect(self.conservation_toggled.emit)
        self.item_conservation.setVisible(feat.conservation_mode)
        edge_layout.addWidget(self.item_conservation)

        self.item_rapid_charge = EdgeControlItem(
            "edge_rapid_charge.svg",
            "Carregamento Rápido",
            "Carga rápida até 100%.",
            supported=feat.rapid_charge,
        )
        self.item_rapid_charge.toggled.connect(self.rapid_charge_toggled.emit)
        self.item_rapid_charge.setVisible(feat.rapid_charge)
        edge_layout.addWidget(self.item_rapid_charge)

        self.item_touchpad = EdgeControlItem(
            "edge_touchpad.svg",
            "Bloquear Touchpad",
            "Bloqueia toques acidentais.",
            supported=feat.touchpad_control,
        )
        self.item_touchpad.toggled.connect(self.touchpad_toggled.emit)
        self.item_touchpad.setVisible(feat.touchpad_control)
        edge_layout.addWidget(self.item_touchpad)

        self.item_fn_lock = EdgeControlItem(
            "edge_fn_lock.svg",
            "Fn-Lock (F1–F12)",
            "Usa F1–F12 direto sem segurar Fn.",
            supported=feat.fn_lock,
        )
        self.item_fn_lock.toggled.connect(self.fn_lock_toggled.emit)
        self.item_fn_lock.setVisible(feat.fn_lock)
        edge_layout.addWidget(self.item_fn_lock)

        self.item_camera_privacy = EdgeControlItem(
            "shield.svg",
            "Bloquear Câmera (EC)",
            "Desliga a webcam fisicamente no hardware.",
            supported=feat.camera_power,
        )
        self.item_camera_privacy.toggled.connect(self.camera_privacy_toggled.emit)
        self.item_camera_privacy.setVisible(feat.camera_power)
        edge_layout.addWidget(self.item_camera_privacy)

        self.item_kbd_backlight = KeyboardBacklightEdgeItem(
            supported=feat.kbd_backlight,
            max_level=feat.kbd_max_brightness,
        )
        self.item_kbd_backlight.level_requested.connect(self.kbd_backlight_requested.emit)
        self.item_kbd_backlight.setVisible(feat.kbd_backlight)
        edge_layout.addWidget(self.item_kbd_backlight)

        # Linha inline de Taxa de Tela (Hz) — ex.: 60 Hz | 144 Hz
        self.edge_hz_row = QFrame()
        self.edge_hz_row.setStyleSheet(
            f"QFrame {{ background: transparent; border: none; border-bottom: 1px solid {ThemeTokens.BORDER_DEFAULT}; }}"
        )
        hz_l = QHBoxLayout(self.edge_hz_row)
        hz_l.setContentsMargins(2, 8, 2, 8)
        hz_l.setSpacing(6)
        hz_title = QLabel("Taxa da Tela")
        hz_title.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.Medium))
        hz_title.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; background: transparent;")
        hz_l.addWidget(hz_title)
        hz_l.addStretch()

        self._hz_pill_frame = QFrame()
        self._hz_pill_frame.setObjectName("hzPillFrame")
        self._hz_pill_frame.setStyleSheet(
            f"QFrame#hzPillFrame {{ background-color: {ThemeTokens.BG_SURFACE_DEEP}; "
            f"border: 1px solid {ThemeTokens.BORDER_DEFAULT}; border-radius: 6px; }}"
        )
        self._hz_btn_row = QHBoxLayout(self._hz_pill_frame)
        self._hz_btn_row.setContentsMargins(2, 2, 2, 2)
        self._hz_btn_row.setSpacing(2)
        hz_l.addWidget(self._hz_pill_frame)
        self.edge_hz_row.setVisible(False)
        edge_layout.addWidget(self.edge_hz_row)
        self._rebuild_edge_hz_pills()

        # Faixa compacta de Presets Rápidos
        self.edge_presets_box = QFrame()
        self.edge_presets_box.setStyleSheet(
            f"QFrame {{ background: transparent; border: none; border-bottom: 1px solid {ThemeTokens.BORDER_DEFAULT}; }}"
        )
        ep_v = QVBoxLayout(self.edge_presets_box)
        ep_v.setContentsMargins(2, 8, 2, 8)
        ep_v.setSpacing(6)

        ep_hdr = QHBoxLayout()
        ep_lbl = QLabel("Presets Rápidos")
        ep_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 9, QFont.Weight.DemiBold))
        ep_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY};")
        ep_hdr.addWidget(ep_lbl)
        ep_hdr.addStretch()
        self.btn_manage_presets = QPushButton("Gerenciar")
        self.btn_manage_presets.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manage_presets.setFixedHeight(18)
        self.btn_manage_presets.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {ThemeTokens.ACCENT_STEEL}; font-size: 9px; font-weight: 600; }}"
            f"QPushButton:hover {{ color: {ThemeTokens.TEXT_WHITE_100}; }}"
        )
        self.btn_manage_presets.clicked.connect(self.open_presets_requested.emit)
        ep_hdr.addWidget(self.btn_manage_presets)
        ep_v.addLayout(ep_hdr)

        self.edge_presets_row = QHBoxLayout()
        self.edge_presets_row.setContentsMargins(0, 0, 0, 0)
        self.edge_presets_row.setSpacing(4)
        ep_v.addLayout(self.edge_presets_row)
        self.edge_presets_box.setVisible(bool(feat.platform_profile))
        edge_layout.addWidget(self.edge_presets_box)
        self.refresh_quick_presets()

        # Barras compactas de Bateria & Armazenamento
        self.edge_bars_box = QFrame()
        self.edge_bars_box.setStyleSheet("QFrame { background: transparent; border: none; }")
        eb_v = QVBoxLayout(self.edge_bars_box)
        eb_v.setContentsMargins(2, 8, 2, 6)
        eb_v.setSpacing(6)

        self.edge_bat_widget = QWidget()
        eb_bat = QVBoxLayout(self.edge_bat_widget)
        eb_bat.setContentsMargins(0, 0, 0, 0)
        eb_bat.setSpacing(3)
        self.lbl_edge_bat = QLabel("Bateria: --%")
        self.lbl_edge_bat.setWordWrap(True)
        self.lbl_edge_bat.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 9px;")
        eb_bat.addWidget(self.lbl_edge_bat)
        self.edge_bat_bar = QProgressBar()
        self.edge_bat_bar.setRange(0, 100)
        self.edge_bat_bar.setTextVisible(False)
        self.edge_bat_bar.setFixedHeight(6)
        self.edge_bat_bar.setStyleSheet(
            f"QProgressBar {{ background-color: {ThemeTokens.BG_SURFACE_DEEP}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background-color: {ThemeTokens.STATUS_GREEN}; border-radius: 3px; }}"
        )
        eb_bat.addWidget(self.edge_bat_bar)
        self.edge_bat_widget.setVisible(bool(feat.battery))
        eb_v.addWidget(self.edge_bat_widget)

        eb_dsk_hdr = QHBoxLayout()
        eb_dsk_hdr.setContentsMargins(0, 0, 0, 0)
        self.lbl_edge_disk = QLabel("Disco /: --")
        self.lbl_edge_disk.setWordWrap(True)
        self.lbl_edge_disk.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 9px;")
        eb_dsk_hdr.addWidget(self.lbl_edge_disk, stretch=1)
        self.btn_edge_clean = QPushButton("Limpar")
        self.btn_edge_clean.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edge_clean.setFixedHeight(18)
        self.btn_edge_clean.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {ThemeTokens.ACCENT_STEEL}; font-size: 9px; font-weight: 600; }}"
            f"QPushButton:hover {{ color: {ThemeTokens.TEXT_WHITE_100}; }}"
        )
        self.btn_edge_clean.clicked.connect(self.open_storage_cleaner_requested.emit)
        eb_dsk_hdr.addWidget(self.btn_edge_clean)
        eb_v.addLayout(eb_dsk_hdr)

        self.edge_disk_bar = QProgressBar()
        self.edge_disk_bar.setRange(0, 100)
        self.edge_disk_bar.setTextVisible(False)
        self.edge_disk_bar.setFixedHeight(6)
        self.edge_disk_bar.setStyleSheet(
            f"QProgressBar {{ background-color: {ThemeTokens.BG_SURFACE_DEEP}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background-color: {ThemeTokens.ACCENT_STEEL}; border-radius: 3px; }}"
        )
        eb_v.addWidget(self.edge_disk_bar)
        edge_layout.addWidget(self.edge_bars_box)

        any_edge_item = any((
            feat.eco_travel, feat.platform_profile, feat.conservation_mode,
            feat.rapid_charge, feat.touchpad_control, feat.fn_lock,
            feat.camera_power, feat.kbd_backlight, feat.refresh_rate,
        ))
        self.edge_card.setVisible(any_edge_item)

        edge_layout.addStretch()

        # Botão de acesso rápido para Diagnóstico de Sistema & Jogos
        self.btn_quick_diag = QPushButton("Verificar Sistema && Jogos")
        self.btn_quick_diag.setProperty("class", "secondaryButton")
        self.btn_quick_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_diag.setFixedHeight(32)
        self.btn_quick_diag.setToolTip("Verifica trava de 20W na GPU, baixo FPS em jogos, temperaturas e sincronização.")
        self.btn_quick_diag.clicked.connect(self.open_diagnostics_requested.emit)
        edge_layout.addWidget(self.btn_quick_diag)

        main_layout.addWidget(self.edge_card, stretch=35)

        scroll.setWidget(container)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(scroll)
        self.update_permission_banner()

    def update_permission_banner(self):
        """Exibe aviso no Dashboard quando existem controles de hardware sem permissão ou com regra UDEV desatualizada."""
        if not hasattr(self, "perm_banner"):
            return
        active_paths = self.backend.get_active_writable_paths()
        if not active_paths:
            self.perm_banner.setVisible(False)
            return
        has_perms = self.backend.has_full_write_permissions()
        up_to_date = PermissionsManager.is_udev_rule_up_to_date()
        needs_setup = (not has_perms) or (not up_to_date)
        self.perm_banner.setVisible(needs_setup)
        if needs_setup:
            if has_perms and not up_to_date:
                self.lbl_perm_banner.setText(
                    "Atualização de segurança disponível para as permissões do sistema — clique ao lado para atualizar em 1 clique."
                )
                self.btn_banner_install_udev.setText("Atualizar Permissões")
            else:
                self.lbl_perm_banner.setText(
                    "Permissões de controle pendentes — configure uma única vez para trocar modos térmicos, ventoinhas e bateria sem senha."
                )
                self.btn_banner_install_udev.setText("Configurar Acesso Sem Senha")

    def _make_v_sep(self) -> QFrame:
        sep = QFrame()
        sep.setFixedSize(1, 14)
        sep.setStyleSheet(f"background-color: {ThemeTokens.BORDER_DEFAULT};")
        return sep

    def _add_inline_stat(self, row_layout: QHBoxLayout, label: str, default: str) -> QLabel:
        pair = QHBoxLayout()
        pair.setSpacing(5)
        t = QLabel(label)
        t.setFont(QFont(ThemeTokens.FONT_NAME, 9))
        t.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY};")
        pair.addWidget(t)

        val = QLabel(default)
        val.setFont(QFont(ThemeTokens.FONT_NAME, 9, QFont.Weight.DemiBold))
        val.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        pair.addWidget(val)
        row_layout.addLayout(pair)
        return val

    def _on_chart_mode_selected(self, mode_id: str):
        self.live_thermal_chart.set_metric_mode(mode_id)
        for mid, btn in self.chart_mode_buttons.items():
            active = (mid == mode_id)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {ThemeTokens.BG_CARD_ACTIVE if active else ThemeTokens.BG_CARD_HOVER}; "
                f"color: {ThemeTokens.TEXT_WHITE_100 if active else ThemeTokens.TEXT_LIGHT_GRAY}; "
                f"border: 1px solid {ThemeTokens.ACCENT_STEEL if active else ThemeTokens.BORDER_DEFAULT}; "
                f"border-radius: 5px; padding: 1px 8px; font-size: 10px; font-weight: 600; }}"
            )
        self._sync_live_peaks_badge()

    def _rebuild_edge_hz_pills(self):
        while self._hz_btn_row.count():
            item = self._hz_btn_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._hz_pill_buttons = []
        if not self.backend.features.refresh_rate:
            self.edge_hz_row.setVisible(False)
            return
        try:
            r_info = self.backend.get_display_refresh_info()
            rates = sorted(set(int(r) for r in (r_info.available_rates or []) if int(r) > 0))
        except Exception:
            r_info = None
            rates = []
        if not r_info or not r_info.available or len(rates) < 2:
            self.edge_hz_row.setVisible(False)
            return
        pick_rates = [rates[0], rates[-1]] if len(rates) > 2 else rates
        for hz in pick_rates:
            btn = QPushButton(f"{hz} Hz")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(22)
            btn.setFont(QFont(ThemeTokens.FONT_NAME, 8, QFont.Weight.DemiBold))
            btn.clicked.connect(lambda _c=False, h=hz: self.refresh_rate_requested.emit(h))
            self._hz_btn_row.addWidget(btn)
            self._hz_pill_buttons.append((btn, hz))
        self.edge_hz_row.setVisible(True)
        self._sync_edge_hz_state(int(r_info.current_hz or 0))

    def _sync_edge_hz_state(self, current_hz: int):
        for btn, hz in self._hz_pill_buttons:
            is_sel = (hz == current_hz)
            if is_sel:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {ThemeTokens.BG_CARD_ACTIVE}; color: {ThemeTokens.TEXT_WHITE_100}; "
                    f"border: 1px solid {ThemeTokens.ACCENT_STEEL}; border-radius: 4px; padding: 0px 6px; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: transparent; color: {ThemeTokens.TEXT_LIGHT_GRAY}; "
                    f"border: none; border-radius: 4px; padding: 0px 6px; }}"
                    f"QPushButton:hover {{ color: {ThemeTokens.TEXT_WHITE_100}; }}"
                )

    def refresh_quick_presets(self):
        if not hasattr(self, "edge_presets_row"):
            return
        while self.edge_presets_row.count():
            item = self.edge_presets_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        presets = self.backend.get_user_presets()
        if not presets:
            btn = QPushButton(tr("Criar Presets Rápidos"))
            btn.setProperty("class", "secondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(24)
            btn.clicked.connect(self.open_presets_requested.emit)
            self.edge_presets_row.addWidget(btn)
            return
        for p in presets[:3]:
            pid = str(p.get("id", ""))
            pname = str(p.get("name", pid))
            short = (pname[:10] + "…") if len(pname) > 11 else pname
            pb = QPushButton(short)
            pb.setToolTip(f"{pname} — {self.backend.format_user_preset_summary(p)}")
            pb.setProperty("class", "secondaryButton")
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.setFixedHeight(24)
            pb.clicked.connect(lambda _c=False, i=pid, n=pname: self.preset_quick_requested.emit(i, n))
            self.edge_presets_row.addWidget(pb, stretch=1)

    def refresh_theme_styles(self):
        """Atualiza cores inline dos cards do Dashboard quando o tema visual muda."""
        card_css = f"""
            QFrame.vantageCard {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                border-radius: {ThemeTokens.RADIUS_CARD}px;
            }}
        """
        for card in (self.thermal_card, self.live_chart_card, self.snapshot_card, self.edge_card):
            card.setStyleSheet(card_css)
        self.block_max_power.accent_color = ThemeTokens.ACCENT_STEEL
        for blk in (self.block_quiet, self.block_balanced, self.block_perf, self.block_max_power):
            blk.update_style()
        self._on_chart_mode_selected(self.live_thermal_chart.metric_mode)
        self.item_kbd_backlight.set_level(self.item_kbd_backlight.current_level)
        self.gauges_card.refresh_theme_styles()

    def _on_reset_thermal_peaks(self):
        self.live_thermal_chart.reset_peaks()
        self._sync_live_peaks_badge()

    def _sync_live_peaks_badge(self):
        mode = self.live_thermal_chart.metric_mode
        if mode == "power":
            pk_w = self.live_thermal_chart.peak_power
            self.live_peaks_badge.setText(f"Pico: {pk_w:.1f}W" if pk_w > 0 else "Pico: --W")
            return
        if mode == "fan":
            pk_r = self.live_thermal_chart.peak_rpm
            self.live_peaks_badge.setText(f"Pico: {pk_r} RPM" if pk_r > 0 else "Pico: -- RPM")
            return
        c_pk = self.live_thermal_chart.peak_cpu
        g_pk = self.live_thermal_chart.peak_gpu
        c_str = f"{c_pk:.0f}°C" if c_pk > 0 else "--°C"
        has_dgpu = bool(self.backend.nvidia_available or self.backend.paths.nvidia_drm_card)
        if g_pk > 0:
            self.live_peaks_badge.setText(f"Picos: {c_str}/{g_pk:.0f}°C")
        elif has_dgpu:
            self.live_peaks_badge.setText(f"Picos: {c_str}/Repouso")
        else:
            self.live_peaks_badge.setText(f"Pico CPU: {c_str}")

    def update_telemetry(self):
        """Atualiza todos os sensores e controles do Dashboard."""
        cpu = self.backend.get_cpu_metrics()
        gpu = self.backend.get_gpu_metrics()
        ram = self.backend.get_ram_metrics()
        fan = self.backend.get_fan_metrics()
        disks = self.backend.get_storage_devices()

        # 1. Gauges & Gráfico Térmico ao Vivo + Throttling
        self.gauges_card.update_metrics(cpu, gpu, ram)
        gpu_temp_val = gpu.temperature_c if gpu.available else 0.0
        rapl_w = max(0.0, self.backend._read_rapl_package_watts())
        total_w = rapl_w + (gpu.power_draw_w if gpu.available else 0.0)
        max_rpm = max(int(fan.rpm or 0), int(fan.second_rpm or 0))
        self.live_thermal_chart.add_sample(cpu.temperature_c, gpu_temp_val, total_w, max_rpm)
        self._sync_live_peaks_badge()

        if self.backend.features.thermal_throttling and hasattr(self, "throttling_badge"):
            thr = self.backend.get_throttling_status()
            self.throttling_badge.setText(thr["badge"])
            sev = thr.get("severity", "ok")
            t_col = ThemeTokens.STATUS_DANGER if sev == "thermal" else (
                ThemeTokens.STATUS_WARNING if sev == "power" else ThemeTokens.STATUS_GREEN
            )
            self.throttling_badge.setColor(ThemeTokens.BG_CARD_HOVER, t_col)
            if thr["reasons"]:
                self.throttling_badge.setToolTip("\n".join(thr["reasons"]))
            else:
                self.throttling_badge.setToolTip(
                    f"Sem throttling ativo (Eventos acumulados desde o boot: {thr['cpu_total_events']})"
                )

        # 2. Modo Térmico
        if self.backend.features.platform_profile:
            prof = self.backend.normalize_profile(self.backend.get_platform_profile())
            self.block_quiet.set_active(prof in ("low-power", "quiet"))
            self.block_balanced.set_active(prof == "balanced")
            if self.block_max_power and not self.block_max_power.isHidden():
                self.block_perf.set_active(prof == "performance")
                self.block_max_power.set_active(prof == "max-power")
            else:
                self.block_perf.set_active(prof in ("performance", "max-power"))

        # 3. Rodapé Inline Limpo (SSD, Fans, GPU)
        if disks:
            d0 = disks[0]
            full_ssd = d0.model or "NVMe"
            short_ssd = full_ssd.split()[0][:12]
            self.lbl_ssd_model.setText(short_ssd)
            self.lbl_ssd_model.setToolTip(full_ssd)
            if d0.temperature_c > 0:
                self.lbl_ssd_temp.setText(f"{d0.temperature_c:.0f}°C")
            else:
                self.lbl_ssd_temp.setText("N/A")

        fan_txt = fan.status_label
        if fan.rpm > 0 and fan.second_rpm > 0:
            fan_txt = f"{fan.rpm}/{fan.second_rpm}"
        elif fan.rpm > 0:
            fan_txt = f"{fan.rpm} RPM"
        elif "Turbo" in fan_txt:
            fan_txt = "Turbo Máx."
        elif "EC" in fan_txt:
            fan_txt = "Automático"
        self.lbl_fan_rpm.setText(fan_txt)
        self.lbl_fan_rpm.setToolTip(fan.status_label)

        if gpu.available:
            self.lbl_gpu_state.setText("Ativa")
            self.lbl_gpu_state.setToolTip(f"{gpu.name} • Estado {gpu.pstate}" if gpu.pstate else gpu.name)
        elif self.backend.paths.nvidia_drm_card:
            self.lbl_gpu_state.setText("Repouso")
            self.lbl_gpu_state.setToolTip("Placa NVIDIA em repouso econômico (0W)")
        else:
            self.lbl_gpu_state.setText("Integrada")
            self.lbl_gpu_state.setToolTip("GPU integrada ativa")

        # 4. Controles do Painel EDGE
        if self.backend.features.eco_travel:
            eco_on = self.backend.get_eco_travel_mode()
            eco_sum = self.backend.get_eco_travel_summary()
            self.item_eco_travel.set_checked(eco_on)
            self.item_eco_travel.setToolTip(eco_sum)
            self.item_eco_travel.set_subtitle(eco_sum, ThemeTokens.STATUS_GREEN if eco_on else "")
        if self.backend.features.platform_profile:
            self.item_game_auto.set_checked(self.backend.get_game_auto_switch())
            active_game = self.backend.get_active_game()
            if active_game:
                self.item_game_auto.set_subtitle(f"JOGO ATIVO: {active_game}", ThemeTokens.STATUS_GREEN)
            else:
                self.item_game_auto.set_subtitle(self._game_auto_default_sub)

        if self.backend.features.conservation_mode:
            self.item_conservation.set_checked(self.backend.get_conservation_mode())
        if self.backend.features.rapid_charge:
            self.item_rapid_charge.set_checked(self.backend.get_rapid_charge())
        if self.backend.features.touchpad_control:
            self.item_touchpad.set_checked(self.backend.get_touchpad_status())
        if self.backend.features.fn_lock:
            self.item_fn_lock.set_checked(self.backend.get_fn_lock())
        if self.backend.features.camera_power:
            self.item_camera_privacy.set_checked(not self.backend.get_camera_power())
        if self.backend.features.kbd_backlight:
            self.item_kbd_backlight.set_level(self.backend.get_kbd_backlight())
        if self.backend.features.refresh_rate and self._hz_pill_buttons:
            try:
                r_info = self.backend.get_display_refresh_info()
                if r_info.available:
                    self._sync_edge_hz_state(int(r_info.current_hz or 0))
            except Exception:
                pass

        # 5. Mini-barras Bateria & Disco + Card Resumo do Sistema
        bat = self.backend.get_battery_info() if self.backend.features.battery else None
        if bat and bat.available and hasattr(self, "edge_bat_bar"):
            self.edge_bat_bar.setValue(max(0, min(100, int(bat.capacity_percent))))
            src_txt = "AC" if bat.ac_connected else tr("Bateria")
            h_part = f" • {tr('Saúde')} {bat.health_percent:.0f}%" if bat.energy_design_wh > 0 else ""
            self.lbl_edge_bat.setText(f"{tr('Bateria')}: {bat.capacity_percent}% {src_txt}{h_part}")

        now_ts = time.monotonic()
        if (now_ts - self._last_disk_poll_ts) >= 15.0 or self._last_disk_poll_ts == 0.0:
            self._last_disk_poll_ts = now_ts
            try:
                du = shutil.disk_usage("/")
                if du.total > 0:
                    d_pct = int(round((du.used / float(du.total)) * 100.0))
                    free_gb = du.free / (1024 ** 3)
                    self.edge_disk_bar.setValue(max(0, min(100, d_pct)))
                    d_col = ThemeTokens.STATUS_DANGER if d_pct >= 90 else (
                        ThemeTokens.STATUS_WARNING if d_pct >= 80 else ThemeTokens.ACCENT_STEEL
                    )
                    self.edge_disk_bar.setStyleSheet(
                        f"QProgressBar {{ background-color: {ThemeTokens.BG_SURFACE_DEEP}; border: none; border-radius: 3px; }}"
                        f"QProgressBar::chunk {{ background-color: {d_col}; border-radius: 3px; }}"
                    )
                    self.lbl_edge_disk.setText(f"{tr('Disco')} /: {d_pct}% • {free_gb:.0f} GB {tr('livres')}")
            except OSError:
                pass

        # Resumo do Sistema (Status amigável da GPU + Sessão Recente / SSD)
        active_game = self.backend.get_active_game() if self.backend.features.platform_profile else None
        on_bat = bool(bat and bat.available and not bat.ac_connected)
        has_nv = bool(self.backend.nvidia_available or self.backend.paths.nvidia_drm_card)
        if has_nv:
            if not gpu.available:
                self.lbl_snap_gpu.setText(tr("GPU NVIDIA: Em Repouso (0W)"))
                self.lbl_snap_gpu.setStyleSheet(f"color: {ThemeTokens.STATUS_GREEN}; font-size: 10px; font-weight: 600;")
                self.btn_snap_sleep_gpu.setVisible(False)
            elif active_game:
                self.lbl_snap_gpu.setText(f"{tr('GPU NVIDIA')}: {tr('Em Jogo')} ({gpu.power_draw_w:.0f}W)")
                self.lbl_snap_gpu.setStyleSheet(f"color: {ThemeTokens.ACCENT_STEEL}; font-size: 10px; font-weight: 600;")
                self.btn_snap_sleep_gpu.setVisible(False)
            elif on_bat:
                self.lbl_snap_gpu.setText(tr("GPU NVIDIA Acordada na Bateria"))
                self.lbl_snap_gpu.setStyleSheet(f"color: {ThemeTokens.STATUS_WARNING}; font-size: 10px; font-weight: 600;")
                self.btn_snap_sleep_gpu.setVisible(bool(self.backend.features.nvidia_wakelock_detect))
            else:
                self.lbl_snap_gpu.setText(f"{tr('GPU NVIDIA')}: {tr('Ativa')} ({gpu.power_draw_w:.0f}W)")
                self.lbl_snap_gpu.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; font-size: 10px; font-weight: 600;")
                self.btn_snap_sleep_gpu.setVisible(False)
        else:
            self.lbl_snap_gpu.setText(tr("GPU Integrada Ativa"))
            self.btn_snap_sleep_gpu.setVisible(False)

        sessions = self.backend.get_game_session_history() if hasattr(self.backend, "get_game_session_history") else []
        if sessions:
            s0 = sessions[0]
            gname = str(s0.get("game", ""))[:18]
            dur_m = max(1, int(round(int(s0.get("duration_sec", 0) or 0) / 60.0)))
            pk_c = int(round(float(s0.get("peak_cpu_c", 0) or 0)))
            self.lbl_snap_session.setText(f"{tr('Último Jogo')}: {gname} ({dur_m}m • {pk_c}°C)")
        elif disks:
            d0 = disks[0]
            t_s = f"{d0.temperature_c:.0f}°C" if d0.temperature_c > 0 else "OK"
            self.lbl_snap_session.setText(f"SSD: {d0.model.split()[0][:12]} • {t_s}")
