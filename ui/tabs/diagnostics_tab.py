"""
Aba Diagnóstico & Reparo do Ducksvantage (ui/tabs/diagnostics_tab.py).
Oferece verificação guiada em linguagem simples para qualquer usuário:
  1. Verificação do Sistema (GPU travada em 20W, CPU TDP/MMIO/Turbo, sync GNOME/KDE, calor, UDEV)
  2. Verificação para Jogos (baixo FPS, jogo na placa integrada vs NVIDIA, RAM/VRAM, crashes recentes)
  3. Reparo automático em 1 clique + comando pronto da Steam para forçar a placa NVIDIA.
"""

import os
from typing import Any, Dict, List
from core.qt_compat import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QPushButton, QScrollArea, QApplication, Qt, Signal, QFont, QPixmap, QThread
)
from core.i18n import tr
from ui.theme_tokens import ThemeTokens
from ui.components import StatusBadge

ICON_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "assets", "icons",
)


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


class DiagnosticsTab(QWidget):
    """Aba Diagnóstico & Reparo: verificação amigável do Sistema e de Jogos com correção em 1 clique."""
    repairs_completed = Signal(str)

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self._last_mode: str = ""
        self._last_report: Dict[str, Any] = {}
        self._worker = None
        self._pending_recheck: str = ""

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)

        # =====================================================================
        # 1. Cabeçalho Explicativo em Linguagem Simples
        # =====================================================================
        hero_card = QFrame()
        hero_card.setProperty("class", "card")
        hero_l = QVBoxLayout(hero_card)
        hero_l.setContentsMargins(18, 16, 18, 16)
        hero_l.setSpacing(10)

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
        t_lbl = QLabel("Central de Verificação & Reparo Rápido")
        t_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 13, QFont.Weight.DemiBold))
        t_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        h_titles.addWidget(t_lbl)

        sub_lbl = QLabel(
            "Notou lentidão, placa de vídeo travada em baixa potência (20W), queda de FPS ou jogo fechando? "
            "Escolha uma verificação abaixo para descobrir a causa e corrigir automaticamente."
        )
        sub_lbl.setWordWrap(True)
        sub_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 11px;")
        h_titles.addWidget(sub_lbl)
        h_row.addLayout(h_titles, stretch=1)
        hero_l.addLayout(h_row)

        # Dois cartões lado a lado: Verificação do Sistema vs Verificação de Jogos
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        # Card A: Sistema
        sys_box = QFrame()
        sys_box.setProperty("class", "subBox")
        sys_v = QVBoxLayout(sys_box)
        sys_v.setContentsMargins(14, 12, 14, 12)
        sys_v.setSpacing(8)

        sys_t = QLabel("Verificação do Sistema")
        sys_t.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        sys_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        sys_v.addWidget(sys_t)

        sys_d = QLabel(
            "Checa trava de 20W na GPU NVIDIA, serviço nvidia-powerd, limites de energia da CPU (TDP/MMIO), "
            "sincronização com GNOME/KDE, temperaturas e permissões de hardware."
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

        # Card B: Jogos
        game_box = QFrame()
        game_box.setProperty("class", "subBox")
        game_v = QVBoxLayout(game_box)
        game_v.setContentsMargins(14, 12, 14, 12)
        game_v.setSpacing(8)

        game_t = QLabel("Verificação para Jogos (FPS Baixo / Crash)")
        game_t.setFont(QFont(ThemeTokens.FONT_NAME, 11, QFont.Weight.DemiBold))
        game_t.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100};")
        game_v.addWidget(game_t)

        game_d = QLabel(
            "Verifica se o jogo está usando a placa NVIDIA certa, trava de 20W, carregador, perfil de energia, "
            "superaquecimento, falta de RAM/VRAM, driver Vulkan e erros recentes de fechamento."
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
        layout.addWidget(hero_card)

        # =====================================================================
        # 2. Banner de Resultado + Botão "Corrigir Tudo" + Comando Steam NVIDIA
        # =====================================================================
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

        self.btn_fix_all = QPushButton("Corrigir Tudo (1 Clique)")
        self.btn_fix_all.setProperty("class", "primaryButton")
        self.btn_fix_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_all.setFixedHeight(32)
        self.btn_fix_all.clicked.connect(self._on_fix_all_clicked)
        self.btn_fix_all.setVisible(False)
        sum_top.addWidget(self.btn_fix_all)
        sum_v.addLayout(sum_top)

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

        # =====================================================================
        # 3. Lista de Itens Verificados
        # =====================================================================
        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.setSpacing(10)
        layout.addWidget(self.results_container)

        layout.addStretch()

        scroll.setWidget(container)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)

    def _clear_results(self):
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def cleanup_workers(self):
        self._pending_recheck = ""
        if self._worker and self._worker.isRunning():
            self._worker.wait(2500)

    def _on_worker_finished(self):
        pending = self._pending_recheck
        self._pending_recheck = ""
        if pending == "game":
            self.run_game_check(async_mode=True, preserve_feedback=True)
        elif pending == "system":
            self.run_system_check(async_mode=True, preserve_feedback=True)

    def _set_busy(self, busy: bool, label_txt: str = ""):
        self.btn_check_system.setEnabled(not busy)
        self.btn_check_game.setEnabled(not busy)
        self.btn_fix_all.setEnabled(not busy)
        if busy and label_txt:
            self.overall_badge.setText("ANALISANDO")
            self.lbl_summary.setText(label_txt)

    def run_system_check(self, async_mode: bool = False, preserve_feedback: bool = False):
        self._last_mode = "system"
        if not preserve_feedback:
            self.lbl_repair_feedback.setVisible(False)
        if not async_mode:
            report = self.backend.run_system_health_check()
            self._render_report(report, is_game=False)
            return
        if self._worker and self._worker.isRunning():
            self._pending_recheck = "system"
            return
        self._set_busy(True, "Executando verificação de sistema em segundo plano...")
        self._worker = _DiagnosticWorker(self.backend, "system", parent=self)
        self._worker.check_done.connect(self._on_async_check_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def run_game_check(self, async_mode: bool = False, preserve_feedback: bool = False):
        self._last_mode = "game"
        if not preserve_feedback:
            self.lbl_repair_feedback.setVisible(False)
        if not async_mode:
            report = self.backend.run_game_health_check()
            self._render_report(report, is_game=True)
            return
        if self._worker and self._worker.isRunning():
            self._pending_recheck = "game"
            return
        self._set_busy(True, "Executando verificação para jogos em segundo plano...")
        self._worker = _DiagnosticWorker(self.backend, "game", parent=self)
        self._worker.check_done.connect(self._on_async_check_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_async_check_done(self, report: Dict[str, Any], is_game: bool):
        self._set_busy(False)
        self._render_report(report, is_game=is_game)

    def _render_report(self, report: Dict[str, Any], is_game: bool = False):
        self._last_report = report
        self._clear_results()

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
        g_suffix = f" • Jogo detectado: {game_name}" if (is_game and game_name) else ""
        self.lbl_summary.setText(f"{tr(prefix)} ({ts}){tr(g_suffix)} — {report.get('summary', '')}")

        fixable = list(report.get("fixable_ids") or [])
        self.btn_fix_all.setVisible(bool(fixable))
        if fixable:
            self.btn_fix_all.setText(tr(f"Corrigir Tudo ({len(fixable)})"))

        steam_cmd = report.get("steam_launch_cmd", "")
        show_steam = bool(is_game and steam_cmd and (self.backend.nvidia_available or self.backend.paths.nvidia_drm_card))
        self.steam_helper_box.setVisible(show_steam)
        if show_steam:
            self.lbl_steam_cmd.setText(steam_cmd)

        checks: List[Dict[str, str]] = list(report.get("checks") or [])
        for chk in checks:
            self.results_layout.addWidget(self._build_check_card(chk))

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
        badge_txt = "PROBLEMA" if status == "error" else ("ATENÇÃO" if status == "warn" else "OK")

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

        title_lbl = QLabel(chk.get("title", "Item"))
        title_lbl.setWordWrap(True)
        title_lbl.setFont(QFont(ThemeTokens.FONT_NAME, 10, QFont.Weight.DemiBold))
        title_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_100}; border: none;")
        txt_v.addWidget(title_lbl)

        sum_lbl = QLabel(chk.get("summary", ""))
        sum_lbl.setWordWrap(True)
        sum_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_WHITE_80}; font-size: 11px; border: none;")
        txt_v.addWidget(sum_lbl)

        detail_txt = chk.get("detail", "")
        if detail_txt:
            det_lbl = QLabel(detail_txt)
            det_lbl.setWordWrap(True)
            det_lbl.setStyleSheet(f"color: {ThemeTokens.TEXT_LIGHT_GRAY}; font-size: 10px; border: none;")
            txt_v.addWidget(det_lbl)

        row.addLayout(txt_v, stretch=1)

        fix_id = chk.get("fix_id", "")
        fix_label = chk.get("fix_label", "") or "Corrigir"
        if fix_id:
            btn = QPushButton(fix_label)
            btn.setProperty("class", "primaryButton" if status == "error" else "secondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda _c=False, fid=fix_id: self._on_fix_single_clicked(fid))
            row.addWidget(btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        return card

    def _on_fix_single_clicked(self, fix_id: str):
        if self._worker and self._worker.isRunning():
            return
        self._set_busy(True, "Aplicando reparo no sistema...")
        self._worker = _DiagnosticWorker(self.backend, "fix_one", fix_id=fix_id, parent=self)
        self._worker.repair_done.connect(self._on_async_repair_done)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_fix_all_clicked(self):
        fix_ids = list(self._last_report.get("fixable_ids") or [])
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
        self.lbl_repair_feedback.setText(msg)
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

    def _on_copy_steam_cmd(self):
        cmd = self.lbl_steam_cmd.text().strip()
        if not cmd:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(cmd)
        self.btn_copy_steam.setText("Copiado!")
        self.lbl_repair_feedback.setText(
            "Comando NVIDIA copiado! Cole em: Steam → Clique direito no jogo → Propriedades → Opções de Inicialização."
        )
        self.lbl_repair_feedback.setStyleSheet(f"color: {ThemeTokens.BORDER_CYAN}; font-size: 11px;")
        self.lbl_repair_feedback.setVisible(True)
