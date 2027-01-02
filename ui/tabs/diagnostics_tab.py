"""
Aba Diagnóstico, Reparo & Limpeza do Ducksvantage (ui/tabs/diagnostics_tab.py).
Oferece duas sub-abas organizadas:
  1. Sistema & Jogos: verificação aprofundada (GPU 20W/clocks, CPU TDP/MMIO, NVMe SMART,
     Swap/ZRAM, Systemd, Bateria, Kernel gaming sysctl, Hz, Vulkan 32/64-bit, crashes) + reparo em 1 clique.
  2. Limpeza & Armazenamento: mapa de partições, maiores pastas ocupando espaço na Home e ~/.cache,
     e limpeza segura de caches (Pacman/AUR/APT/DNF, Journal, Lixeira, Thumbnails, Flatpak, Shaders, Dev).
"""

import os
from typing import Any, Dict, List
from core.qt_compat import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QFrame,
    QPushButton, QScrollArea, QStackedWidget, QProgressBar, QCheckBox,
    QMessageBox, QApplication, QDesktopServices, QUrl,
    Qt, Signal, QFont, QPixmap, QThread
)
from core.i18n import tr
from ui.theme_tokens import ThemeTokens
from ui.components import StatusBadge, SubTabSelector

ICON_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "assets", "icons",
)


def _fmt_size_ui(num_bytes: int) -> str:
    val = float(max(0, int(num_bytes or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            if unit in ("B", "KB"):
                return f"{int(round(val))} {unit}"
            return f"{val:.2f} {unit}" if val < 10 else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


class _DiagnosticWorker(QThread):
    """Worker em segundo plano para verificações e reparos sem travar a interface."""
    check_done = Signal(dict, bool)
    repair_done = Signal(bool, str)

    def __init__(self, backend, op: str, fix_id: str = "", fix_ids: List[str] = None, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.op = op
        self.fix_id = fix_id
        self.fix_ids = list(fix_ids or [])

    def run(self):
        if self.op == "system":
            self.check_done.emit(self.backend.run_system_health_check(), False)
        elif self.op == "game":
            self.check_done.emit(self.backend.run_game_health_check(), True)
        elif self.op == "fix_one":
            ok, msg = self.backend.fix_diagnostic_issue(self.fix_id)
            self.repair_done.emit(ok, msg)
        elif self.op == "fix_all":
            ok, msg = self.backend.fix_all_diagnostic_issues(self.fix_ids)
            self.repair_done.emit(ok, msg)


class _StorageWorker(QThread):
    """Worker em segundo plano para análise de disco e limpeza segura."""
    scan_done = Signal(dict)
    clean_done = Signal(bool, str, int)

    def __init__(self, backend, op: str, target_ids: List[str] = None, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.op = op
        self.target_ids = list(target_ids or [])

    def run(self):
        if self.op == "scan":
            self.scan_done.emit(self.backend.scan_storage_usage())
        elif self.op == "clean":
            ok, msg, freed = self.backend.clean_storage_targets(self.target_ids)
            self.clean_done.emit(ok, msg, int(freed or 0))


class DiagnosticsTab(QWidget):
    """Aba Diagnóstico, Reparo & Limpeza: verificações avançadas de Sistema/Jogos + Limpeza de Disco."""
    repairs_completed = Signal(str)

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._last_mode: str = ""
        self._last_report: Dict[str, Any] = {}
        self._active_filter: str = "all"
        self._worker = None
        self._storage_worker = None
        self._pending_recheck: str = ""
        self._storage_scanned_once: bool = False
        self._last_storage_report: Dict[str, Any] = {}
        self._clean_checkboxes: Dict[str, Dict[str, Any]] = {}

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        container.setObjectName("tabScrollContent")
        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(20, 18, 20, 18)
        root_layout.setSpacing(14)

        # Sub-abas: Sistema & Jogos | Limpeza & Armazenamento
        self.sub_tabs = SubTabSelector([
            ("checks", "Sistema & Jogos"),
            ("storage", "Limpeza & Armazenamento"),
        ])
        root_layout.addWidget(self.sub_tabs)

        self.sub_stack = QStackedWidget()
        self.sub_tabs.tab_selected.connect(self._on_subtab_changed)
        root_layout.addWidget(self.sub_stack, stretch=1)

        # Construção das 2 páginas
        self.page_checks = self._build_checks_page()
        self.page_storage = self._build_storage_page()
        self.sub_stack.addWidget(self.page_checks)
        self.sub_stack.addWidget(self.page_storage)

        scroll.setWidget(container)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)

    # =========================================================================
    # Página 1: Verificação Avançada de Sistema & Jogos + Manutenção Rápida
    # =========================================================================
    def _build_checks_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # 1. Cabeçalho + Cartões de Verificação
        hero_card = QFrame()
        hero_card.setProperty("class", "card")
        hero_l = QVBoxLayout(hero_card)
        hero_l.setContentsMargins(18, 16, 18, 16)
        hero_l.setSpacing(12)

        h_row = QHBoxLayout()
        h_row.setSpacing(10)
        ic_lbl = QLabel()
        ic_p = os.path.join(ICON_DIR, "tools.svg")
        if os.path.exists(ic_p):
            ic_lbl.setPixmap(
                QPixmap(ic_p).scaled(
                    24, 24,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        h_row.addWidget(ic_lbl)

        h_titles = QVBoxLayout()
        h_titles.setSpacing(2)
        t_lbl = QLabel("Central de Verificação & Reparo Avançado")
        t_lbl.setWordWrap(True)
        t_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 13, QFont.Weight.DemiBold))
        t_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        h_titles.addWidget(t_lbl)

        sub_lbl = QLabel(
            "Inspecione energia da GPU/CPU, saúde do SSD NVMe, espaço em disco, serviços do Linux, "
            "parâmetros de kernel para jogos e erros recentes — com correção automática em 1 clique."
        )
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        h_titles.addWidget(sub_lbl)
        h_row.addLayout(h_titles, stretch=1)
        hero_l.addLayout(h_row)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        # Card A: Sistema Completo
        sys_box = QFrame()
        sys_box.setProperty("class", "subBox")
        sys_v = QVBoxLayout(sys_box)
        sys_v.setContentsMargins(14, 12, 14, 12)
        sys_v.setSpacing(8)

        sys_t = QLabel("Verificação Completa do Sistema")
        sys_t.setWordWrap(True)
        sys_t.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        sys_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        sys_v.addWidget(sys_t)

        sys_d = QLabel(
            "Checa trava 20W NVIDIA, nvidia-powerd, TDP/MMIO da CPU, GNOME/KDE sync, "
            "temperaturas, UDEV, espaço em disco, saúde SSD NVMe, Swap/ZRAM, bateria, "
            "serviços falhos do systemd, processos pesados e logs do kernel."
        )
        sys_d.setWordWrap(True)
        sys_d.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
        sys_v.addWidget(sys_d)
        sys_v.addStretch()

        self.btn_check_system = QPushButton("Verificar Sistema Agora")
        self.btn_check_system.setProperty("class", "primaryButton")
        self.btn_check_system.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_system.setFixedHeight(34)
        self.btn_check_system.clicked.connect(lambda: self.run_system_check(async_mode=True))
        sys_v.addWidget(self.btn_check_system)
        cards_row.addWidget(sys_box, stretch=1)

        # Card B: Jogos Avançado
        game_box = QFrame()
        game_box.setProperty("class", "subBox")
        game_v = QVBoxLayout(game_box)
        game_v.setContentsMargins(14, 12, 14, 12)
        game_v.setSpacing(8)

        game_t = QLabel("Verificação Avançada para Jogos (FPS / Crash)")
        game_t.setWordWrap(True)
        game_t.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        game_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        game_v.addWidget(game_t)

        game_d = QLabel(
            "Checa GPU dedicada vs integrada, trava 20W e clocks/P-State, carregador, perfil, "
            "taxa de atualização (Hz), limites do kernel (max_map_count / split_lock), "
            "Vulkan 32/64-bit, GameMode/MangoHud, RAM/VRAM, espaço p/ shaders e crashes."
        )
        game_d.setWordWrap(True)
        game_d.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
        game_v.addWidget(game_d)
        game_v.addStretch()

        self.btn_check_game = QPushButton("Verificar Jogos Agora")
        self.btn_check_game.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_game.setFixedHeight(34)
        self.btn_check_game.setStyleSheet(f"""
            QPushButton {{
                background-color: #6d28d9;
                color: {ThemeTokens.TEXT_WHITE_100};
                border: 1px solid #8b5cf6;
                border-radius: 6px;
                padding: 4px 14px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #7c3aed;
                border-color: #a78bfa;
            }}
        """)
        self.btn_check_game.clicked.connect(lambda: self.run_game_check(async_mode=True))
        game_v.addWidget(self.btn_check_game)
        cards_row.addWidget(game_box, stretch=1)

        hero_l.addLayout(cards_row)

        # Faixa de Ações Rápidas de Manutenção (2x2 responsivo, 0px overflow em 960px)
        quick_box = QFrame()
        quick_box.setProperty("class", "subBox")
        qv = QVBoxLayout(quick_box)
        qv.setContentsMargins(12, 10, 12, 10)
        qv.setSpacing(8)

        q_hdr = QLabel("Ações Rápidas de Manutenção (1 Clique)")
        q_hdr.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        q_hdr.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80};")
        qv.addWidget(q_hdr)

        q_grid = QGridLayout()
        q_grid.setContentsMargins(0, 0, 0, 0)
        q_grid.setSpacing(8)

        self.btn_quick_gpu20w = QPushButton("Destravar GPU (20W / Clocks)")
        self.btn_quick_gpu20w.setProperty("class", "secondaryButton")
        self.btn_quick_gpu20w.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_gpu20w.setFixedHeight(30)
        self.btn_quick_gpu20w.setToolTip("Reinicia nvidia-powerd, restaura WMI e redefine limites de energia da GPU NVIDIA.")
        self.btn_quick_gpu20w.clicked.connect(lambda: self._on_fix_single_clicked("fix_gpu_power_20w"))
        q_grid.addWidget(self.btn_quick_gpu20w, 0, 0)

        self.btn_quick_sysctl = QPushButton("Otimizar Kernel p/ Jogos")
        self.btn_quick_sysctl.setProperty("class", "secondaryButton")
        self.btn_quick_sysctl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_sysctl.setFixedHeight(30)
        self.btn_quick_sysctl.setToolTip("Ajusta vm.max_map_count=1048576 e desativa split_lock_mitigation nesta sessão.")
        self.btn_quick_sysctl.clicked.connect(lambda: self._on_fix_single_clicked("fix_gaming_sysctl"))
        q_grid.addWidget(self.btn_quick_sysctl, 0, 1)

        self.btn_quick_sync = QPushButton("Sincronizar GNOME / KDE")
        self.btn_quick_sync.setProperty("class", "secondaryButton")
        self.btn_quick_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_sync.setFixedHeight(30)
        self.btn_quick_sync.setToolTip("Alinha o perfil ACPI/EPP com o power-profiles-daemon do sistema.")
        self.btn_quick_sync.clicked.connect(lambda: self._on_fix_single_clicked("fix_profile_sync"))
        q_grid.addWidget(self.btn_quick_sync, 1, 0)

        self.btn_quick_storage = QPushButton("Analisar & Liberar Espaço em Disco")
        self.btn_quick_storage.setProperty("class", "secondaryButton")
        self.btn_quick_storage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_storage.setFixedHeight(30)
        self.btn_quick_storage.setToolTip("Abre o analisador de disco para ver o que está ocupando espaço e limpar caches.")
        self.btn_quick_storage.clicked.connect(self.open_storage_cleaner)
        q_grid.addWidget(self.btn_quick_storage, 1, 1)

        qv.addLayout(q_grid)
        hero_l.addWidget(quick_box)
        layout.addWidget(hero_card)

        # 2. Banner de Resultado + Filtros + Copiar Relatório + Corrigir Tudo + Steam Helper
        self.summary_card = QFrame()
        self.summary_card.setProperty("class", "card")
        sum_v = QVBoxLayout(self.summary_card)
        sum_v.setContentsMargins(16, 14, 16, 14)
        sum_v.setSpacing(10)

        sum_top = QHBoxLayout()
        sum_top.setSpacing(10)

        self.overall_badge = StatusBadge("PRONTO", bg_color=ThemeTokens.BG_CARD_HOVER, text_color=ThemeTokens.ACCENT_STEEL)
        sum_top.addWidget(self.overall_badge)

        self.lbl_summary = QLabel("Clique em uma das opções acima para iniciar a verificação.")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        self.lbl_summary.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        sum_top.addWidget(self.lbl_summary, stretch=1)

        self.btn_copy_report = QPushButton("Copiar Relatório")
        self.btn_copy_report.setProperty("class", "secondaryButton")
        self.btn_copy_report.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_report.setFixedHeight(30)
        self.btn_copy_report.clicked.connect(self._on_copy_report_clicked)
        self.btn_copy_report.setVisible(False)
        sum_top.addWidget(self.btn_copy_report)

        self.btn_fix_all = QPushButton("Corrigir Tudo (1 Clique)")
        self.btn_fix_all.setProperty("class", "primaryButton")
        self.btn_fix_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_all.setFixedHeight(32)
        self.btn_fix_all.clicked.connect(self._on_fix_all_clicked)
        self.btn_fix_all.setVisible(False)
        sum_top.addWidget(self.btn_fix_all)
        sum_v.addLayout(sum_top)

        # Filtros de resultado (Todos / Problemas / Atenção / OK)
        self.filter_row_widget = QWidget()
        f_row = QHBoxLayout(self.filter_row_widget)
        f_row.setContentsMargins(0, 0, 0, 0)
        f_row.setSpacing(6)
        self._filter_buttons: Dict[str, QPushButton] = {}
        for fid, flbl in (("all", "Todos"), ("error", "Problemas"), ("warn", "Atenção"), ("ok", "OK")):
            fb = QPushButton(flbl)
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.setFixedHeight(24)
            fb.clicked.connect(lambda _c=False, k=fid: self._on_filter_selected(k))
            f_row.addWidget(fb)
            self._filter_buttons[fid] = fb
        f_row.addStretch()
        self.filter_row_widget.setVisible(False)
        sum_v.addWidget(self.filter_row_widget)

        self.lbl_repair_feedback = QLabel("")
        self.lbl_repair_feedback.setWordWrap(True)
        self.lbl_repair_feedback.setStyleSheet(f"color: {ThemeTokens.STATUS_GREEN}; font-size: 11px;")
        self.lbl_repair_feedback.setVisible(False)
        sum_v.addWidget(self.lbl_repair_feedback)

        # Faixa auxiliar Steam NVIDIA (exibida na Verificação de Jogos em notebooks NVIDIA)
        self.steam_helper_box = QFrame()
        self.steam_helper_box.setProperty("class", "subBox")
        st_l = QHBoxLayout(self.steam_helper_box)
        st_l.setContentsMargins(12, 10, 12, 10)
        st_l.setSpacing(10)

        st_txt_v = QVBoxLayout()
        st_txt_v.setSpacing(2)
        st_t = QLabel("Dica para Jogos na Steam (Forçar Placa Dedicada NVIDIA)")
        st_t.setFont(QFont(ThemeTokens.FONT_NAME, 9, QFont.Weight.DemiBold))
        st_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        st_txt_v.addWidget(st_t)

        st_d = QLabel(
            "Na Steam: clique direito no jogo → Propriedades → Opções de Inicialização → cole o comando abaixo:"
        )
        st_d.setWordWrap(True)
        st_d.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
        st_txt_v.addWidget(st_d)

        self.lbl_steam_cmd = QLabel("")
        self.lbl_steam_cmd.setWordWrap(True)
        self.lbl_steam_cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_steam_cmd.setStyleSheet(
            f"color: {ThemeTokens.BORDER_CYAN}; font-family: monospace; font-size: 10px;"
        )
        st_txt_v.addWidget(self.lbl_steam_cmd)
        st_l.addLayout(st_txt_v, stretch=1)

        self.btn_copy_steam = QPushButton("Copiar Comando")
        self.btn_copy_steam.setProperty("class", "secondaryButton")
        self.btn_copy_steam.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_steam.setFixedHeight(30)
        self.btn_copy_steam.clicked.connect(self._on_copy_steam_cmd)
        st_l.addWidget(self.btn_copy_steam)

        self.steam_helper_box.setVisible(False)
        sum_v.addWidget(self.steam_helper_box)

        layout.addWidget(self.summary_card)

        # 3. Lista de Itens Verificados
        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(10)
        layout.addWidget(self.results_container)

        layout.addStretch()
        return page

    # =========================================================================
    # Página 2: Analisador de Armazenamento & Limpeza Segura de Espaço
    # =========================================================================
    def _build_storage_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # 1. Cabeçalho do Analisador de Espaço
        st_hero = QFrame()
        st_hero.setProperty("class", "card")
        sh_v = QVBoxLayout(st_hero)
        sh_v.setContentsMargins(18, 16, 18, 16)
        sh_v.setSpacing(10)

        top_r = QHBoxLayout()
        top_r.setSpacing(10)

        st_titles = QVBoxLayout()
        st_titles.setSpacing(2)
        st_t = QLabel("Analisador de Disco & Limpeza Segura")
        st_t.setWordWrap(True)
        st_t.setFont(QFont(ThemeTokens.FONT_NAME, 13, QFont.Weight.DemiBold))
        st_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        st_titles.addWidget(st_t)

        st_sub = QLabel(
            "Descubra o que está enchendo seu armazenamento e limpe caches antigos, pacotes, "
            "logs do sistema e lixeira com segurança — sem tocar nos seus documentos ou saves."
        )
        st_sub.setWordWrap(True)
        st_sub.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        st_titles.addWidget(st_sub)
        top_r.addLayout(st_titles, stretch=1)

        self.btn_scan_storage = QPushButton("Analisar Disco")
        self.btn_scan_storage.setProperty("class", "primaryButton")
        self.btn_scan_storage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan_storage.setFixedHeight(34)
        self.btn_scan_storage.clicked.connect(lambda: self.run_storage_scan(async_mode=True))
        top_r.addWidget(self.btn_scan_storage)
        sh_v.addLayout(top_r)

        status_r = QHBoxLayout()
        status_r.setSpacing(10)
        self.storage_badge = StatusBadge("PRONTO", bg_color=ThemeTokens.BG_CARD_HOVER, text_color=ThemeTokens.ACCENT_STEEL)
        status_r.addWidget(self.storage_badge)

        self.lbl_storage_status = QLabel("Clique em 'Analisar Disco' para mapear espaço livre e caches limpáveis.")
        self.lbl_storage_status.setWordWrap(True)
        self.lbl_storage_status.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; font-size: 11px;")
        status_r.addWidget(self.lbl_storage_status, stretch=1)
        sh_v.addLayout(status_r)

        # Barra compacta inline do SSD físico (sem card gigante de subvolumes)
        self.partitions_layout = QVBoxLayout()
        self.partitions_layout.setContentsMargins(0, 4, 0, 0)
        self.partitions_layout.setSpacing(6)
        sh_v.addLayout(self.partitions_layout)

        layout.addWidget(st_hero)

        # 2. Card de Limpeza Segura (Checkboxes + Botão Limpar Selecionados)
        self.cleanup_card = QFrame()
        self.cleanup_card.setProperty("class", "card")
        cv = QVBoxLayout(self.cleanup_card)
        cv.setContentsMargins(16, 14, 16, 14)
        cv.setSpacing(10)

        c_hdr_row = QHBoxLayout()
        c_hdr_row.setSpacing(8)
        c_hdr = QLabel("Espaço Recuperável (Caches, Pacotes & Logs)")
        c_hdr.setWordWrap(True)
        c_hdr.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        c_hdr.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        c_hdr_row.addWidget(c_hdr, stretch=1)

        self.btn_sel_safe = QPushButton("Seguros")
        self.btn_sel_safe.setProperty("class", "secondaryButton")
        self.btn_sel_safe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sel_safe.setFixedHeight(26)
        self.btn_sel_safe.clicked.connect(lambda: self._select_clean_targets("safe"))
        c_hdr_row.addWidget(self.btn_sel_safe)

        self.btn_sel_all = QPushButton("Todos")
        self.btn_sel_all.setProperty("class", "secondaryButton")
        self.btn_sel_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sel_all.setFixedHeight(26)
        self.btn_sel_all.clicked.connect(lambda: self._select_clean_targets("all"))
        c_hdr_row.addWidget(self.btn_sel_all)

        self.btn_sel_none = QPushButton("Nenhum")
        self.btn_sel_none.setProperty("class", "secondaryButton")
        self.btn_sel_none.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sel_none.setFixedHeight(26)
        self.btn_sel_none.clicked.connect(lambda: self._select_clean_targets("none"))
        c_hdr_row.addWidget(self.btn_sel_none)
        cv.addLayout(c_hdr_row)

        self.cleanable_layout = QVBoxLayout()
        self.cleanable_layout.setSpacing(8)
        cv.addLayout(self.cleanable_layout)

        c_footer = QHBoxLayout()
        c_footer.setSpacing(10)
        self.lbl_clean_selected = QLabel("Selecione os itens acima para liberar espaço.")
        self.lbl_clean_selected.setWordWrap(True)
        self.lbl_clean_selected.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        c_footer.addWidget(self.lbl_clean_selected, stretch=1)

        self.btn_clean_selected = QPushButton("Limpar Selecionados")
        self.btn_clean_selected.setProperty("class", "primaryButton")
        self.btn_clean_selected.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clean_selected.setFixedHeight(32)
        self.btn_clean_selected.setEnabled(False)
        self.btn_clean_selected.clicked.connect(self._on_clean_selected_clicked)
        c_footer.addWidget(self.btn_clean_selected)
        cv.addLayout(c_footer)

        self.cleanup_card.setVisible(False)
        layout.addWidget(self.cleanup_card)

        # 3. Card enxuto "Onde Está o Espaço Pesado (Acima de 1 GB)" — máx. 4 itens reais
        self.consumers_card = QFrame()
        self.consumers_card.setProperty("class", "card")
        hv = QVBoxLayout(self.consumers_card)
        hv.setContentsMargins(16, 12, 16, 12)
        hv.setSpacing(8)

        h_hdr = QLabel("Onde Está o Espaço Pesado (Acima de 1 GB)")
        h_hdr.setWordWrap(True)
        h_hdr.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        h_hdr.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        hv.addWidget(h_hdr)

        self.home_dirs_layout = QVBoxLayout()
        self.home_dirs_layout.setSpacing(6)
        hv.addLayout(self.home_dirs_layout)

        self.consumers_card.setVisible(False)
        layout.addWidget(self.consumers_card)

        layout.addStretch()
        return page

    # =========================================================================
    # Navegação entre Sub-abas & Helpers
    # =========================================================================
    def _on_subtab_changed(self, index: int):
        self.sub_stack.setCurrentIndex(index)
        if index == 1 and not self._storage_scanned_once:
            self.run_storage_scan(async_mode=True)

    def open_storage_cleaner(self):
        self.sub_tabs.set_current_index(1)
        self.sub_stack.setCurrentIndex(1)
        self.run_storage_scan(async_mode=True)

    @staticmethod
    def _clear_layout(lay):
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _clear_results(self):
        self._clear_layout(self.results_layout)

    def cleanup_workers(self):
        self._pending_recheck = ""
        if self._worker and self._worker.isRunning():
            self._worker.wait(2500)
        if self._storage_worker and self._storage_worker.isRunning():
            self._storage_worker.wait(2500)

    def _on_worker_finished(self):
        pending = self._pending_recheck
        self._pending_recheck = ""
        if pending == "game":
            self.run_game_check(async_mode=True, preserve_feedback=True)
        elif pending == "system":
            self.run_system_check(async_mode=True, preserve_feedback=True)

    def _set_busy(self, busy: bool, label_txt: str = ""):
        for btn in (
            self.btn_check_system, self.btn_check_game, self.btn_fix_all,
            self.btn_quick_gpu20w, self.btn_quick_sysctl, self.btn_quick_sync,
        ):
            btn.setEnabled(not busy)
        if busy and label_txt:
            self.overall_badge.setText(tr("ANALISANDO"))
            self.overall_badge.setColor(ThemeTokens.BG_CARD_HOVER, ThemeTokens.ACCENT_STEEL)
            self.lbl_summary.setText(tr(label_txt))

    # =========================================================================
    # Fluxo: Verificações de Sistema & Jogos
    # =========================================================================
    def run_system_check(self, async_mode: bool = False, preserve_feedback: bool = False):
        self._last_mode = "system"
        self.sub_tabs.set_current_index(0)
        self.sub_stack.setCurrentIndex(0)
        if not preserve_feedback:
            self.lbl_repair_feedback.setVisible(False)
        if not async_mode:
            report = self.backend.run_system_health_check()
            self._render_report(report, is_game=False)
            return
        if self._worker and self._worker.isRunning():
            self._pending_recheck = "system"
            return
        self._set_busy(True, "Executando verificação completa do sistema em segundo plano...")
        self._worker = _DiagnosticWorker(self.backend, "system", parent=self)
        self._worker.check_done.connect(self._on_async_check_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def run_game_check(self, async_mode: bool = False, preserve_feedback: bool = False):
        self._last_mode = "game"
        self.sub_tabs.set_current_index(0)
        self.sub_stack.setCurrentIndex(0)
        if not preserve_feedback:
            self.lbl_repair_feedback.setVisible(False)
        if not async_mode:
            report = self.backend.run_game_health_check()
            self._render_report(report, is_game=True)
            return
        if self._worker and self._worker.isRunning():
            self._pending_recheck = "game"
            return
        self._set_busy(True, "Executando verificação avançada para jogos em segundo plano...")
        self._worker = _DiagnosticWorker(self.backend, "game", parent=self)
        self._worker.check_done.connect(self._on_async_check_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_async_check_done(self, report: Dict[str, Any], is_game: bool):
        self._set_busy(False)
        self._render_report(report, is_game=is_game)

    def _on_filter_selected(self, filter_key: str):
        self._active_filter = filter_key
        self._update_filter_styles()
        self._render_check_cards()

    def _update_filter_styles(self):
        for k, btn in self._filter_buttons.items():
            active = (k == self._active_filter)
            if active:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {ThemeTokens.BG_CARD_ACTIVE};
                        color: {ThemeTokens.TEXT_WHITE_100};
                        border: 1px solid {ThemeTokens.ACCENT_STEEL};
                        border-radius: 5px;
                        padding: 2px 10px;
                        font-size: 10px;
                        font-weight: 600;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {ThemeTokens.BG_CARD_HOVER};
                        color: {ThemeTokens.TEXT_LIGHT_GRAY};
                        border: 1px solid {ThemeTokens.BORDER_DEFAULT};
                        border-radius: 5px;
                        padding: 2px 10px;
                        font-size: 10px;
                        font-weight: 500;
                    }}
                    QPushButton:hover {{
                        color: {ThemeTokens.TEXT_WHITE_100};
                        border-color: {ThemeTokens.BORDER_HOVER};
                    }}
                """)

    def _render_report(self, report: Dict[str, Any], is_game: bool = False):
        self._last_report = report
        self._active_filter = "all"

        overall = report.get("overall", "ok")
        badge_map = {
            "ok": ("TUDO CERTO", ThemeTokens.STATUS_GREEN),
            "warn": ("ATENÇÃO", ThemeTokens.STATUS_WARNING),
            "error": ("PROBLEMA", ThemeTokens.STATUS_DANGER),
        }
        b_txt, b_col = badge_map.get(overall, ("INFO", ThemeTokens.ACCENT_STEEL))
        self.overall_badge.setText(tr(b_txt))
        self.overall_badge.setColor(ThemeTokens.BG_CARD_HOVER, b_col)

        prefix = "Verificação de Jogos" if is_game else "Verificação do Sistema"
        ts = report.get("timestamp", "")
        game_name = report.get("detected_game")
        g_suffix = f" • {tr('Jogo detectado')}: {game_name}" if (is_game and game_name) else ""
        self.lbl_summary.setText(f"{tr(prefix)} ({ts}){g_suffix} — {tr(report.get('summary', ''))}")

        checks: List[Dict[str, str]] = list(report.get("checks") or [])
        n_err = sum(1 for c in checks if c.get("status") == "error")
        n_warn = sum(1 for c in checks if c.get("status") == "warn")
        n_ok = sum(1 for c in checks if c.get("status") == "ok")
        self._filter_buttons["all"].setText(f"{tr('Todos')} ({len(checks)})")
        self._filter_buttons["error"].setText(f"{tr('Problemas')} ({n_err})")
        self._filter_buttons["warn"].setText(f"{tr('Atenção')} ({n_warn})")
        self._filter_buttons["ok"].setText(f"OK ({n_ok})")
        self.filter_row_widget.setVisible(bool(checks))
        self._update_filter_styles()

        self.btn_copy_report.setVisible(bool(checks))
        self.btn_copy_report.setText(tr("Copiar Relatório"))

        fixable = [fid for fid in (report.get("fixable_ids") or []) if fid != "open_storage_cleaner"]
        self.btn_fix_all.setVisible(bool(fixable))
        if fixable:
            self.btn_fix_all.setText(tr(f"Corrigir Tudo ({len(fixable)})"))

        steam_cmd = report.get("steam_launch_cmd", "")
        show_steam = bool(is_game and steam_cmd and (self.backend.nvidia_available or self.backend.paths.nvidia_drm_card))
        self.steam_helper_box.setVisible(show_steam)
        if show_steam:
            self.lbl_steam_cmd.setText(steam_cmd)

        self._render_check_cards()

    def _render_check_cards(self):
        self._clear_results()
        checks: List[Dict[str, str]] = list(self._last_report.get("checks") or [])
        # Ordena problemas -> atenção -> ok para destacar o que precisa de ação no topo
        order = {"error": 0, "warn": 1, "ok": 2}
        sorted_checks = sorted(checks, key=lambda c: order.get(c.get("status", "ok"), 3))
        shown = 0
        for chk in sorted_checks:
            if self._active_filter != "all" and chk.get("status") != self._active_filter:
                continue
            self.results_layout.addWidget(self._build_check_card(chk))
            shown += 1
        if checks and shown == 0:
            empty_lbl = QLabel(tr("Nenhum item nesta categoria."))
            empty_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px; padding: 8px;")
            self.results_layout.addWidget(empty_lbl)

    def _build_check_card(self, chk: Dict[str, str]) -> QFrame:
        status = chk.get("status", "ok")
        border_col = (
            ThemeTokens.LEGION_RED if status == "error"
            else (ThemeTokens.STATUS_WARNING if status == "warn" else ThemeTokens.BORDER_DEFAULT)
        )
        badge_col = (
            ThemeTokens.STATUS_DANGER if status == "error"
            else (ThemeTokens.STATUS_WARNING if status == "warn" else ThemeTokens.STATUS_GREEN)
        )
        badge_txt = tr("PROBLEMA") if status == "error" else (tr("ATENÇÃO") if status == "warn" else "OK")

        card = QFrame()
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {ThemeTokens.BG_CARD};
                border: 1px solid {border_col};
                border-radius: 8px;
            }}
        """)
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)

        st_badge = StatusBadge(badge_txt, bg_color=ThemeTokens.BG_CARD_HOVER, text_color=badge_col)
        row.addWidget(st_badge, alignment=Qt.AlignmentFlag.AlignTop)

        txt_v = QVBoxLayout()
        txt_v.setSpacing(3)

        title_lbl = QLabel(tr(chk.get("title", "Item")))
        title_lbl.setWordWrap(True)
        title_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        title_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; border: none;")
        txt_v.addWidget(title_lbl)

        sum_lbl = QLabel(tr(chk.get("summary", "")))
        sum_lbl.setWordWrap(True)
        sum_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; font-size: 11px; border: none;")
        txt_v.addWidget(sum_lbl)

        detail_txt = chk.get("detail", "")
        if detail_txt:
            det_lbl = QLabel(tr(detail_txt))
            det_lbl.setWordWrap(True)
            det_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px; border: none;")
            txt_v.addWidget(det_lbl)

        row.addLayout(txt_v, stretch=1)

        fix_id = chk.get("fix_id", "")
        fix_label = tr(chk.get("fix_label", "") or "Corrigir")
        if fix_id:
            btn = QPushButton(fix_label)
            btn.setProperty("class", "primaryButton" if status == "error" else "secondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            if fix_id == "open_storage_cleaner":
                btn.clicked.connect(self.open_storage_cleaner)
            else:
                btn.clicked.connect(lambda _c=False, fid=fix_id: self._on_fix_single_clicked(fid))
            row.addWidget(btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        return card

    def _on_fix_single_clicked(self, fix_id: str):
        if fix_id == "open_storage_cleaner":
            self.open_storage_cleaner()
            return
        if self._worker and self._worker.isRunning():
            return
        self._set_busy(True, "Aplicando reparo no sistema...")
        self._worker = _DiagnosticWorker(self.backend, "fix_one", fix_id=fix_id, parent=self)
        self._worker.repair_done.connect(self._on_async_repair_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_fix_all_clicked(self):
        fix_ids = [fid for fid in (self._last_report.get("fixable_ids") or []) if fid != "open_storage_cleaner"]
        if not fix_ids or (self._worker and self._worker.isRunning()):
            return
        self._set_busy(True, "Aplicando todos os reparos disponíveis...")
        self._worker = _DiagnosticWorker(self.backend, "fix_all", fix_ids=fix_ids, parent=self)
        self._worker.repair_done.connect(self._on_async_repair_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_async_repair_done(self, ok: bool, msg: str):
        self._set_busy(False)
        self._show_repair_result(ok, msg)

    def _show_repair_result(self, ok: bool, msg: str):
        self.lbl_repair_feedback.setText(tr(msg))
        self.lbl_repair_feedback.setStyleSheet(
            f"color: {ThemeTokens.STATUS_GREEN if ok else ThemeTokens.STATUS_WARNING}; font-size: 11px;"
        )
        self.lbl_repair_feedback.setVisible(True)
        self.repairs_completed.emit(msg)
        target_mode = "game" if self._last_mode == "game" else "system"
        if self._worker and self._worker.isRunning():
            self._pending_recheck = target_mode
        elif target_mode == "game":
            self.run_game_check(async_mode=True, preserve_feedback=True)
        else:
            self.run_system_check(async_mode=True, preserve_feedback=True)

    def _on_copy_report_clicked(self):
        if not self._last_report:
            return
        mode_lbl = "Jogos" if self._last_mode == "game" else "Sistema"
        md = self.backend.format_diagnostic_report_markdown(self._last_report, mode_label=mode_lbl)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(md)
        self.btn_copy_report.setText(tr("Copiado!"))
        self.lbl_repair_feedback.setText(tr("Relatório completo copiado em Markdown para a área de transferência!"))
        self.lbl_repair_feedback.setStyleSheet(f"color: {ThemeTokens.BORDER_CYAN}; font-size: 11px;")
        self.lbl_repair_feedback.setVisible(True)

    def _on_copy_steam_cmd(self):
        cmd = self.lbl_steam_cmd.text().strip()
        if not cmd:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(cmd)
        self.btn_copy_steam.setText(tr("Copiado!"))
        self.lbl_repair_feedback.setText(
            tr("Comando NVIDIA copiado! Cole em: Steam → Clique direito no jogo → Propriedades → Opções de Inicialização.")
        )
        self.lbl_repair_feedback.setStyleSheet(f"color: {ThemeTokens.BORDER_CYAN}; font-size: 11px;")
        self.lbl_repair_feedback.setVisible(True)

    # =========================================================================
    # Fluxo: Analisador de Armazenamento & Limpeza Segura
    # =========================================================================
    def _set_storage_busy(self, busy: bool, status_txt: str = ""):
        self.btn_scan_storage.setEnabled(not busy)
        self.btn_clean_selected.setEnabled((not busy) and self._has_selected_clean_targets())
        if busy and status_txt:
            self.storage_badge.setText(tr("ANALISANDO"))
            self.storage_badge.setColor(ThemeTokens.BG_CARD_HOVER, ThemeTokens.ACCENT_STEEL)
            self.lbl_storage_status.setText(tr(status_txt))

    def run_storage_scan(self, async_mode: bool = False):
        self._storage_scanned_once = True
        if not async_mode:
            data = self.backend.scan_storage_usage()
            self._render_storage_report(data)
            return
        if self._storage_worker and self._storage_worker.isRunning():
            return
        self._set_storage_busy(True, "Analisando partições, pastas grandes e caches do sistema...")
        self._storage_worker = _StorageWorker(self.backend, "scan", parent=self)
        self._storage_worker.scan_done.connect(self._on_storage_scan_done)
        self._storage_worker.start()

    def _on_storage_scan_done(self, data: Dict[str, Any]):
        self._set_storage_busy(False)
        self._render_storage_report(data)

    def _render_storage_report(self, data: Dict[str, Any]):
        self._last_storage_report = data
        self._clean_checkboxes.clear()

        ts = data.get("timestamp", "")
        tot_h = data.get("total_cleanable_human", "0 B")
        safe_h = data.get("safe_cleanable_human", "0 B")
        clean_items = list(data.get("cleanable_items") or [])
        parts = list(data.get("partitions") or [])
        home_dirs = list(data.get("top_home_dirs") or [])

        if data.get("total_cleanable_bytes", 0) >= 500 * 1024 * 1024:
            self.storage_badge.setText(tr("ESPAÇO LIBERÁVEL"))
            self.storage_badge.setColor(ThemeTokens.BG_CARD_HOVER, ThemeTokens.STATUS_WARNING)
        else:
            self.storage_badge.setText(tr("CONCLUÍDO"))
            self.storage_badge.setColor(ThemeTokens.BG_CARD_HOVER, ThemeTokens.STATUS_GREEN)

        self.lbl_storage_status.setText(
            f"{tr('Análise concluída')} ({ts}) — {tr('Total recuperável')}: {tot_h} "
            f"({tr('Seguro recomendado')}: {safe_h})."
        )

        # 1. Barra compacta inline do(s) disco(s) físico(s) no cabeçalho
        self._clear_layout(self.partitions_layout)
        for p in parts:
            row_w = QWidget()
            rv = QVBoxLayout(row_w)
            rv.setContentsMargins(0, 2, 0, 2)
            rv.setSpacing(4)

            top = QHBoxLayout()
            mp_title = f"{tr('Disco Principal')} ({p['mountpoint']})" if p["mountpoint"] == "/" else p["mountpoint"]
            mp_lbl = QLabel(mp_title)
            mp_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
            mp_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
            top.addWidget(mp_lbl, stretch=1)

            pct = float(p.get("percent", 0.0))
            bar_col = (
                ThemeTokens.STATUS_DANGER if pct >= 90.0
                else (ThemeTokens.STATUS_WARNING if pct >= 78.0 else ThemeTokens.ACCENT_STEEL)
            )
            stat_lbl = QLabel(f"{p['used_human']} / {p['total_human']} ({pct:.0f}%)  •  {tr('Livre')}: {p['free_human']}")
            stat_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
            top.addWidget(stat_lbl)
            rv.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(int(round(pct)))
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setStyleSheet(
                f"QProgressBar {{ background-color: {ThemeTokens.BG_SURFACE_DEEP}; border: 1px solid {ThemeTokens.BORDER_DEFAULT}; border-radius: 4px; }}"
                f"QProgressBar::chunk {{ background-color: {bar_col}; border-radius: 3px; }}"
            )
            rv.addWidget(bar)
            self.partitions_layout.addWidget(row_w)

        # 2. Itens limpáveis
        self._clear_layout(self.cleanable_layout)
        if not clean_items:
            none_lbl = QLabel(tr("Seu sistema já está limpo! Nenhum cache significativo encontrado para remoção."))
            none_lbl.setWordWrap(True)
            none_lbl.setStyleSheet(f"color: {ThemeTokens.STATUS_GREEN}; font-size: 11px;")
            self.cleanable_layout.addWidget(none_lbl)
        else:
            for item in clean_items:
                tid = item["id"]
                item_box = QFrame()
                item_box.setProperty("class", "subBox")
                ir = QHBoxLayout(item_box)
                ir.setContentsMargins(12, 10, 12, 10)
                ir.setSpacing(10)

                chk = QCheckBox()
                chk.setChecked(bool(item.get("safe_default", False)))
                chk.stateChanged.connect(self._update_selected_clean_summary)
                ir.addWidget(chk, alignment=Qt.AlignmentFlag.AlignTop)

                txt_v = QVBoxLayout()
                txt_v.setSpacing(2)

                t_row = QHBoxLayout()
                t_row.setSpacing(6)
                t_lbl = QLabel(item["title"])
                t_lbl.setWordWrap(True)
                t_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
                t_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
                t_row.addWidget(t_lbl)

                cat_badge = StatusBadge(item.get("category", "Cache"), bg_color=ThemeTokens.BG_CARD_HOVER, text_color=ThemeTokens.TEXT_LIGHT_GRAY)
                t_row.addWidget(cat_badge, alignment=Qt.AlignmentFlag.AlignVCenter)

                if item.get("requires_root"):
                    adm_badge = StatusBadge("ADMIN", bg_color=ThemeTokens.BG_CARD_HOVER, text_color=ThemeTokens.STATUS_WARNING)
                    t_row.addWidget(adm_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
                t_row.addStretch()
                txt_v.addLayout(t_row)

                d_lbl = QLabel(item.get("description", ""))
                d_lbl.setWordWrap(True)
                d_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px;")
                txt_v.addWidget(d_lbl)
                ir.addLayout(txt_v, stretch=1)

                sz_lbl = QLabel(item.get("size_human", "0 B"))
                sz_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.Bold))
                sz_col = ThemeTokens.STATUS_WARNING if item.get("size_bytes", 0) >= 500 * 1024 * 1024 else ThemeTokens.ACCENT_STEEL
                sz_lbl.setStyleSheet(f"color: {sz_col};")
                ir.addWidget(sz_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)

                btn_one = QPushButton(tr("Limpar"))
                btn_one.setProperty("class", "secondaryButton")
                btn_one.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_one.setFixedHeight(28)
                btn_one.clicked.connect(lambda _c=False, target=tid: self._confirm_and_clean([target]))
                ir.addWidget(btn_one, alignment=Qt.AlignmentFlag.AlignVCenter)

                self._clean_checkboxes[tid] = {"checkbox": chk, "item": item}
                self.cleanable_layout.addWidget(item_box)

        self.cleanup_card.setVisible(True)
        self._update_selected_clean_summary()

        # 3. Onde está o espaço pesado (máx. 4 itens >= 1 GB)
        self._clear_layout(self.home_dirs_layout)
        for d in home_dirs:
            self.home_dirs_layout.addWidget(self._build_dir_row(d))
        self.consumers_card.setVisible(bool(home_dirs))

    def _build_dir_row(self, entry: Dict[str, Any]) -> QFrame:
        row_f = QFrame()
        row_f.setProperty("class", "subBox")
        hl = QHBoxLayout(row_f)
        hl.setContentsMargins(10, 6, 10, 6)
        hl.setSpacing(10)

        left_v = QVBoxLayout()
        left_v.setSpacing(3)
        name_lbl = QLabel(entry.get("name", ""))
        name_lbl.setWordWrap(True)
        name_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        name_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        name_lbl.setToolTip(entry.get("path", ""))
        left_v.addWidget(name_lbl)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(entry.get("bar_pct", 10)))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        left_v.addWidget(bar)
        hl.addLayout(left_v, stretch=1)

        sz_lbl = QLabel(entry.get("size_human", ""))
        sz_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        sz_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80};")
        hl.addWidget(sz_lbl)

        path = entry.get("path", "")
        if path and os.path.exists(path):
            btn_open = QPushButton(tr("Abrir"))
            btn_open.setProperty("class", "secondaryButton")
            btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_open.setFixedHeight(26)
            btn_open.setToolTip(path)
            btn_open.clicked.connect(lambda _c=False, p=path: self._open_in_file_manager(p))
            hl.addWidget(btn_open)

        return row_f

    @staticmethod
    def _open_in_file_manager(path: str):
        target = path if os.path.isdir(path) else os.path.dirname(path)
        if target and os.path.exists(target):
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _select_clean_targets(self, mode: str):
        for _tid, meta in self._clean_checkboxes.items():
            chk: QCheckBox = meta["checkbox"]
            item = meta["item"]
            if mode == "all":
                chk.setChecked(True)
            elif mode == "none":
                chk.setChecked(False)
            else:
                chk.setChecked(bool(item.get("safe_default", False)))
        self._update_selected_clean_summary()

    def _get_selected_clean_ids(self) -> List[str]:
        return [tid for tid, meta in self._clean_checkboxes.items() if meta["checkbox"].isChecked()]

    def _has_selected_clean_targets(self) -> bool:
        return bool(self._get_selected_clean_ids())

    def _update_selected_clean_summary(self):
        sel_ids = self._get_selected_clean_ids()
        total_b = sum(int(self._clean_checkboxes[tid]["item"].get("size_bytes", 0)) for tid in sel_ids)
        has_any = bool(sel_ids)
        self.btn_clean_selected.setEnabled(has_any and not (self._storage_worker and self._storage_worker.isRunning()))
        if not has_any:
            self.lbl_clean_selected.setText(tr("Selecione os itens acima para liberar espaço."))
            self.btn_clean_selected.setText(tr("Limpar Selecionados"))
        else:
            sz_str = _fmt_size_ui(total_b)
            self.lbl_clean_selected.setText(
                f"{len(sel_ids)} {tr('item(ns) selecionado(s)')} • {tr('Espaço estimado')}: {sz_str}"
            )
            self.btn_clean_selected.setText(f"{tr('Limpar Selecionados')} ({sz_str})")

    def _on_clean_selected_clicked(self):
        sel_ids = self._get_selected_clean_ids()
        if sel_ids:
            self._confirm_and_clean(sel_ids)

    def _confirm_and_clean(self, target_ids: List[str]):
        if not target_ids or (self._storage_worker and self._storage_worker.isRunning()):
            return
        names = [self._clean_checkboxes[t]["item"]["title"] for t in target_ids if t in self._clean_checkboxes]
        est_b = sum(
            int(self._clean_checkboxes[t]["item"].get("size_bytes", 0))
            for t in target_ids if t in self._clean_checkboxes
        )
        needs_root = any(
            bool(self._clean_checkboxes[t]["item"].get("requires_root", False))
            for t in target_ids if t in self._clean_checkboxes
        )
        bullet_list = "\n".join(f"• {n}" for n in names[:10])
        extra_note = (
            f"\n\n{tr('Obs.: Itens do sistema solicitarão sua senha de administrador uma única vez.')}"
            if needs_root else ""
        )
        ans = QMessageBox.question(
            self,
            tr("Confirmar Limpeza de Disco"),
            (
                f"{tr('Deseja limpar os itens selecionados agora?')} (~{_fmt_size_ui(est_b)})\n\n"
                f"{bullet_list}{extra_note}"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._set_storage_busy(True, "Limpando caches e liberando espaço em disco...")
        self._storage_worker = _StorageWorker(self.backend, "clean", target_ids=target_ids, parent=self)
        self._storage_worker.clean_done.connect(self._on_storage_clean_done)
        self._storage_worker.start()

    def _on_storage_clean_done(self, ok: bool, msg: str, _freed: int):
        self._set_storage_busy(False)
        self.storage_badge.setText(tr("LIMPEZA CONCLUÍDA") if ok else tr("ATENÇÃO"))
        self.storage_badge.setColor(
            ThemeTokens.BG_CARD_HOVER,
            ThemeTokens.STATUS_GREEN if ok else ThemeTokens.STATUS_WARNING,
        )
        self.lbl_storage_status.setText(tr(msg))
        # Re-escaneia automaticamente após a limpeza para atualizar barras e tamanhos reais
        self._storage_worker = _StorageWorker(self.backend, "scan", parent=self)
        self._storage_worker.scan_done.connect(lambda data: self._on_post_clean_rescan(data, ok, msg))
        self._storage_worker.start()

    def _on_post_clean_rescan(self, data: Dict[str, Any], ok: bool, clean_msg: str):
        self._render_storage_report(data)
        self.storage_badge.setText(tr("LIMPEZA CONCLUÍDA") if ok else tr("ATENÇÃO"))
        self.storage_badge.setColor(
            ThemeTokens.BG_CARD_HOVER,
            ThemeTokens.STATUS_GREEN if ok else ThemeTokens.STATUS_WARNING,
        )
        self.lbl_storage_status.setText(tr(clean_msg))
