"""
Aba Iluminação RGB 4-Zonas do Ducksvantage (ui/tabs/lighting_tab.py).
Exibida automaticamente APENAS quando o notebook possui teclado RGB 4-zonas
controlado via hidraw ITE (048d:c9xx) ou LEDs multicolor no sysfs.
Zero emojis: utiliza exclusivamente ícones vetoriais SVG.
"""

import os
from typing import List
from core.qt_compat import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QPushButton, QScrollArea, QComboBox, QSlider,
    Qt, Signal, QFont, QPixmap, QMessageBox, QColor, QColorDialog
)
from core.i18n import tr
from ui.theme_tokens import ThemeTokens
from ui.components import StatusBadge, BasicModeHintBar, ToggleSwitch

ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets", "icons")

RGB_EFFECTS = [
    ("static", "Cor Estática por Zona"),
    ("breath", "Respiração Suave (Breath)"),
    ("wave", "Onda RGB Dinâmica (Wave)"),
    ("smooth", "Transição Arco-Íris (Smooth)"),
    ("off", "Iluminação Desligada (Off)"),
]


class LightingTab(QWidget):
    """Controle de Teclado RGB 4-Zonas Lenovo Legion / LOQ."""
    rgb_changed = Signal(str)
    switch_advanced_requested = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._advanced_mode = self.backend.is_advanced_mode()
        state = self.backend.get_rgb_keyboard_state()
        self._zone_colors: List[str] = list(state.get("zones", ["#00d2ff"] * 4))

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(18)

        card = QFrame()
        card.setProperty("class", "card")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(20, 18, 20, 18)
        c_layout.setSpacing(14)

        header = QHBoxLayout()
        ic = QLabel()
        ic_path = os.path.join(ICON_DIR, "nav_lighting_active.svg")
        if os.path.exists(ic_path):
            ic.setPixmap(QPixmap(ic_path).scaled(26, 26, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        header.addWidget(ic)

        titles = QVBoxLayout()
        t_lbl = QLabel("Iluminação RGB do Teclado • 4 Zonas Lenovo")
        t_lbl.setWordWrap(True)
        t_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 13, QFont.Weight.Bold))
        t_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        titles.addWidget(t_lbl)

        sub_lbl = QLabel("Ajuste efeitos, brilho, velocidade e cores independentes das 4 zonas físicas do teclado.")
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        titles.addWidget(sub_lbl)
        header.addLayout(titles, stretch=1)

        rgb_backend_raw = str(state.get("backend", "none") or "none").upper()
        self.rgb_badge = StatusBadge(
            "TECLADO RGB ATIVO" if rgb_backend_raw != "NONE" else "RGB INDISPONÍVEL",
            bg_color=ThemeTokens.BG_CARD_HOVER,
            text_color=ThemeTokens.ACCENT_STEEL
        )
        self.rgb_badge.setToolTip(f"Controlador de iluminação: {rgb_backend_raw}")
        header.addWidget(self.rgb_badge)
        c_layout.addLayout(header)

        # Efeito + Presets rápidos
        eff_box = QFrame()
        eff_box.setProperty("class", "subBox")
        eff_layout = QVBoxLayout(eff_box)
        eff_layout.setContentsMargins(14, 12, 14, 12)
        eff_layout.setSpacing(10)

        eff_row = QHBoxLayout()
        lbl_eff = QLabel("Efeito de Iluminação:")
        lbl_eff.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        lbl_eff.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; border: none;")
        eff_row.addWidget(lbl_eff)
        eff_row.addStretch()

        self.combo_mode = QComboBox()
        self.combo_mode.setMinimumWidth(200)
        self.combo_mode.setFixedHeight(30)
        for mid, mlabel in RGB_EFFECTS:
            self.combo_mode.addItem(mlabel, mid)
        cur_idx = self.combo_mode.findData(state.get("mode", "static"))
        if cur_idx >= 0:
            self.combo_mode.setCurrentIndex(cur_idx)
        self.combo_mode.currentIndexChanged.connect(lambda _i: self._on_apply_rgb())
        eff_row.addWidget(self.combo_mode)
        eff_layout.addLayout(eff_row)

        # Brilho e Velocidade
        sliders_row = QHBoxLayout()
        sliders_row.setSpacing(16)

        self.lbl_brightness = QLabel(f"Brilho: {state.get('brightness', 2)} / 2")
        self.lbl_brightness.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; font-size: 11px; min-width: 95px;")
        sliders_row.addWidget(self.lbl_brightness)

        self.slider_brightness = QSlider(Qt.Orientation.Horizontal)
        self.slider_brightness.setRange(0, 2)
        self.slider_brightness.setValue(int(state.get("brightness", 2)))
        self.slider_brightness.valueChanged.connect(lambda v: self.lbl_brightness.setText(f"Brilho: {v} / 2"))
        self.slider_brightness.sliderReleased.connect(self._on_apply_rgb)
        sliders_row.addWidget(self.slider_brightness, stretch=1)

        self.speed_widget = QWidget()
        spd_l = QHBoxLayout(self.speed_widget)
        spd_l.setContentsMargins(0, 0, 0, 0)
        spd_l.setSpacing(10)
        self.lbl_speed = QLabel(f"Velocidade: {state.get('speed', 2)} / 4")
        self.lbl_speed.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; font-size: 11px; min-width: 110px;")
        spd_l.addWidget(self.lbl_speed)

        self.slider_speed = QSlider(Qt.Orientation.Horizontal)
        self.slider_speed.setRange(1, 4)
        self.slider_speed.setValue(int(state.get("speed", 2)))
        self.slider_speed.valueChanged.connect(lambda v: self.lbl_speed.setText(f"Velocidade: {v} / 4"))
        self.slider_speed.sliderReleased.connect(self._on_apply_rgb)
        spd_l.addWidget(self.slider_speed, stretch=1)
        sliders_row.addWidget(self.speed_widget, stretch=1)

        eff_layout.addLayout(sliders_row)
        c_layout.addWidget(eff_box)

        # Seletores das 4 Zonas
        zones_box = QFrame()
        zones_box.setProperty("class", "subBox")
        z_v = QVBoxLayout(zones_box)
        z_v.setContentsMargins(14, 12, 14, 12)
        z_v.setSpacing(10)

        self.zones_custom_widget = QWidget()
        zc_v = QVBoxLayout(self.zones_custom_widget)
        zc_v.setContentsMargins(0, 0, 0, 0)
        zc_v.setSpacing(10)

        z_top = QLabel("Cores das 4 Zonas Físicas do Teclado (Esquerda → NumPad)")
        z_top.setWordWrap(True)
        z_top.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.Bold))
        z_top.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        zc_v.addWidget(z_top)

        zones_row = QHBoxLayout()
        zones_row.setSpacing(10)
        self.zone_buttons: List[QPushButton] = []
        for idx in range(4):
            btn = QPushButton(f"Zona {idx + 1}\n{self._zone_colors[idx].upper()}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(56)
            btn.clicked.connect(lambda _c=False, i=idx: self._pick_zone_color(i))
            self.zone_buttons.append(btn)
            zones_row.addWidget(btn)
        self._refresh_zone_buttons()
        zc_v.addLayout(zones_row)
        z_v.addWidget(self.zones_custom_widget)

        # Presets rápidos
        presets_row = QHBoxLayout()
        presets_row.setSpacing(8)
        for p_title, p_mode, p_cols, p_br in [
            ("Legion Cyan", "static", ["#00d2ff", "#00d2ff", "#00d2ff", "#00d2ff"], 2),
            ("LOQ Red", "static", ["#ef4444", "#ef4444", "#ef4444", "#ef4444"], 2),
            ("Vaporwave", "static", ["#00d2ff", "#6366f1", "#a855f7", "#ec4899"], 2),
            ("Onda RGB", "wave", ["#00d2ff", "#34d399", "#fbbf24", "#ef4444"], 2),
            ("Apagar", "off", ["#000000", "#000000", "#000000", "#000000"], 0),
        ]:
            bp = QPushButton(p_title)
            bp.setCursor(Qt.CursorShape.PointingHandCursor)
            bp.setFixedHeight(28)
            bp.setStyleSheet(f"""
                QPushButton {{
                    background-color: {ThemeTokens.BG_CARD_HOVER};
                    color: {ThemeTokens.TEXT_LIGHT_GRAY};
                    border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                    border-radius: 5px;
                    padding: 2px 10px;
                    font-size: 10px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    border-color: {ThemeTokens.ACCENT_STEEL};
                    color: {ThemeTokens.TEXT_WHITE_100};
                }}
            """)
            bp.clicked.connect(lambda _c=False, m=p_mode, cs=p_cols, b=p_br: self._apply_quick_preset(m, cs, b))
            presets_row.addWidget(bp)
        presets_row.addStretch()
        z_v.addLayout(presets_row)

        # Ações (cor única + aplicar) em linha própria para evitar overflow em 960x640 com DejaVu Sans
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_row.addStretch()

        self.btn_pick_single_color = QPushButton("Escolher Cor")
        self.btn_pick_single_color.setProperty("class", "secondaryButton")
        self.btn_pick_single_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pick_single_color.setFixedHeight(32)
        self.btn_pick_single_color.setToolTip("Escolhe uma cor personalizada para todo o teclado.")
        self.btn_pick_single_color.clicked.connect(self._pick_unified_color)
        act_row.addWidget(self.btn_pick_single_color)

        self.btn_apply_rgb = QPushButton("Aplicar no Teclado")
        self.btn_apply_rgb.setProperty("class", "primaryButton")
        self.btn_apply_rgb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_rgb.setFixedHeight(32)
        self.btn_apply_rgb.clicked.connect(self._on_apply_rgb)
        act_row.addWidget(self.btn_apply_rgb)
        z_v.addLayout(act_row)

        # Automação RGB (Sincronizar com Perfil Térmico + Apagar na Bateria)
        rgb_auto_row = QHBoxLayout()
        rgb_auto_row.setSpacing(14)

        lbl_sync = QLabel("Sincronizar cor com Perfil Térmico (Fn+Q)")
        lbl_sync.setWordWrap(True)
        lbl_sync.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        rgb_auto_row.addWidget(lbl_sync, stretch=1)
        self.sw_rgb_sync_profile = ToggleSwitch(checked=bool(state.get("sync_profile", False)))
        self.sw_rgb_sync_profile.toggled.connect(self._on_rgb_auto_toggled)
        rgb_auto_row.addWidget(self.sw_rgb_sync_profile)

        lbl_bat_off = QLabel("Apagar na bateria")
        lbl_bat_off.setWordWrap(True)
        lbl_bat_off.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        rgb_auto_row.addWidget(lbl_bat_off)
        self.sw_rgb_off_battery = ToggleSwitch(checked=bool(state.get("off_on_battery", False)))
        self.sw_rgb_off_battery.toggled.connect(self._on_rgb_auto_toggled)
        rgb_auto_row.addWidget(self.sw_rgb_off_battery)
        z_v.addLayout(rgb_auto_row)

        c_layout.addWidget(zones_box)
        layout.addWidget(card)

        self.basic_hint_card = BasicModeHintBar(
            "Modo Básico ativo • Escolha qualquer cor pelo botão 'Escolher Cor' ou ative o Modo Avançado para velocidade e 4 zonas independentes."
        )
        self.basic_hint_card.switch_advanced_requested.connect(self.switch_advanced_requested.emit)
        layout.addWidget(self.basic_hint_card)
        layout.addStretch()

        scroll.setWidget(container)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)
        self.set_advanced_mode(self._advanced_mode)

    def refresh_from_settings(self):
        """Sincroniza efeito, brilho, velocidade e cores das zonas após reset ou importação."""
        state = self.backend.get_rgb_keyboard_state()
        self._zone_colors = list(state.get("zones", ["#00d2ff"] * 4))
        idx = self.combo_mode.findData(state.get("mode", "static"))
        if idx >= 0:
            self.combo_mode.blockSignals(True)
            self.combo_mode.setCurrentIndex(idx)
            self.combo_mode.blockSignals(False)
        br = int(state.get("brightness", 2))
        spd = int(state.get("speed", 2))
        self.slider_brightness.blockSignals(True)
        self.slider_brightness.setValue(br)
        self.slider_brightness.blockSignals(False)
        self.lbl_brightness.setText(f"Brilho: {br} / 2")
        self.slider_speed.blockSignals(True)
        self.slider_speed.setValue(spd)
        self.slider_speed.blockSignals(False)
        self.lbl_speed.setText(f"Velocidade: {spd} / 4")
        if hasattr(self, "sw_rgb_sync_profile"):
            self.sw_rgb_sync_profile.blockSignals(True)
            self.sw_rgb_sync_profile.setChecked(bool(state.get("sync_profile", False)))
            self.sw_rgb_sync_profile.blockSignals(False)
        if hasattr(self, "sw_rgb_off_battery"):
            self.sw_rgb_off_battery.blockSignals(True)
            self.sw_rgb_off_battery.setChecked(bool(state.get("off_on_battery", False)))
            self.sw_rgb_off_battery.blockSignals(False)
        self._refresh_zone_buttons()

    def _on_rgb_auto_toggled(self, _checked: bool = False):
        self.backend.set_rgb_sync_profile(self.sw_rgb_sync_profile.isChecked())
        self.backend.set_rgb_off_on_battery(self.sw_rgb_off_battery.isChecked())
        msg = self.backend.sync_rgb_with_context()
        if msg:
            self.rgb_changed.emit(msg)

    def set_advanced_mode(self, advanced: bool):
        """No Modo Básico exibe efeitos, brilho e presets rápidos; no Avançado libera velocidade e 4 zonas HEX."""
        self._advanced_mode = bool(advanced)
        self.speed_widget.setVisible(self._advanced_mode)
        self.zones_custom_widget.setVisible(self._advanced_mode)
        self.basic_hint_card.setVisible(not self._advanced_mode)

    def _refresh_zone_buttons(self):
        for idx, btn in enumerate(self.zone_buttons):
            col_hex = self._zone_colors[idx].upper()
            qc = QColor(col_hex)
            luma = (0.299 * qc.red()) + (0.587 * qc.green()) + (0.114 * qc.blue())
            fg = "#0b0f19" if luma > 145 else "#ffffff"
            btn.setText(f"Zona {idx + 1}\n{col_hex}")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {col_hex};
                    color: {fg};
                    border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                    border-radius: 8px;
                    font-weight: bold;
                    font-size: 10px;
                }}
                QPushButton:hover {{
                    border: 2px solid {ThemeTokens.BORDER_CYAN};
                }}
            """)

    def _pick_unified_color(self):
        """Escolhe uma cor única para todas as 4 zonas e aplica imediatamente (disponível no Modo Básico)."""
        chosen = QColorDialog.getColor(QColor(self._zone_colors[0]), self, "Escolher Cor do Teclado")
        if chosen.isValid():
            hex_col = chosen.name()
            self._zone_colors = [hex_col] * 4
            idx = self.combo_mode.findData("static")
            if idx >= 0:
                self.combo_mode.blockSignals(True)
                self.combo_mode.setCurrentIndex(idx)
                self.combo_mode.blockSignals(False)
            if self.slider_brightness.value() == 0:
                self.slider_brightness.setValue(2)
            self._refresh_zone_buttons()
            self._on_apply_rgb()

    def _pick_zone_color(self, idx: int):
        chosen = QColorDialog.getColor(QColor(self._zone_colors[idx]), self, f"Cor da Zona {idx + 1}")
        if chosen.isValid():
            self._zone_colors[idx] = chosen.name()
            self._refresh_zone_buttons()

    def _apply_quick_preset(self, mode: str, colors: List[str], brightness: int):
        idx = self.combo_mode.findData(mode)
        if idx >= 0:
            self.combo_mode.setCurrentIndex(idx)
        self._zone_colors = list(colors)
        self.slider_brightness.setValue(brightness)
        self._refresh_zone_buttons()
        self._on_apply_rgb()

    def _on_apply_rgb(self):
        mode = str(self.combo_mode.currentData() or "static")
        br = self.slider_brightness.value()
        spd = self.slider_speed.value()
        ok, msg = self.backend.set_rgb_keyboard_state(mode, self._zone_colors, br, spd)
        if not ok:
            QMessageBox.warning(self, tr("Iluminação RGB"), tr(msg))
            return
        self.rgb_changed.emit(msg)
