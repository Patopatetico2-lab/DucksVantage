"""
Tradução leve PT-BR / EN-US para o Ducksvantage (core/i18n.py).
shortcut: dict + Qt tree translation covers main shell, dashboard, tray, OSD and key tab headers; dynamic diagnostic/hardware strings remain in PT-BR until full gettext/.qm extraction.
"""

from core.qt_compat import QAction, QComboBox, QLabel, QPushButton, QWidget

SUPPORTED_LANGUAGES = [
    ("pt_BR", "Português (BR)"),
    ("en_US", "English (US)"),
]

_CURRENT_LANG = "pt_BR"

EN_US = {
    # Sidebar & Shell
    "  Dashboard": "  Dashboard",
    "  CPU && Térmico": "  CPU && Thermal",
    "  GPU && Tela": "  GPU && Display",
    "  Automação && Atalhos": "  Automation && Hotkeys",
    "  Bateria && Rede": "  Battery && Network",
    "  Diagnóstico && Reparo": "  Diagnostics && Repair",
    "  Iluminação RGB": "  RGB Lighting",
    "  Config. && Sistema": "  Settings && System",
    "MODO DA INTERFACE": "INTERFACE MODE",
    "Básico": "Basic",
    "Avançado": "Advanced",
    "Ctrl+K": "Ctrl+K",
    "ECO VIAGEM": "ECO TRAVEL",
    "SILENCIOSO": "QUIET",
    "EQUILIBRADO": "BALANCED",
    "DESEMPENHO": "PERFORMANCE",
    "MAX-POWER": "MAX-POWER",
    "CUSTOM": "CUSTOM",
    # Dashboard
    "Modo Térmico": "Thermal Mode",
    "Silencioso": "Quiet",
    "Baixo ruído": "Low noise",
    "Equilibrado": "Balanced",
    "Uso diário": "Daily use",
    "Desempenho": "Performance",
    "Jogos": "Gaming",
    "Max-Power": "Max-Power",
    "Máximo": "Maximum",
    "Histórico": "History",
    "SEM THROTTLING": "NO THROTTLING",
    "Zerar": "Reset",
    "Modo Viagem": "Travel Mode",
    "Auto-Switch em Jogos": "Game Auto-Switch",
    "Ativa Max-Power / Desempenho em jogos": "Sets Max-Power / Performance in games",
    "Ativa Desempenho em jogos": "Sets Performance in games",
    "Conservação 80%": "Conservation 80%",
    "Limita carga em ~80%.": "Limits charge at ~80%.",
    "Carregamento Rápido": "Rapid Charge",
    "Carga rápida até 100%.": "Fast charge up to 100%.",
    "Bloquear Touchpad": "Lock Touchpad",
    "Bloqueia toques acidentais.": "Prevents accidental touches.",
    "Luz do Teclado": "Keyboard Light",
    "Desl": "Off",
    "Baixo": "Low",
    "Méd": "Med",
    "Alto": "High",
    "Verificar Sistema && Jogos": "Check System && Games",
    # System Tray
    "Modo Silencioso": "Quiet Mode",
    "Modo Equilibrado": "Balanced Mode",
    "Modo Desempenho": "Performance Mode",
    "Desempenho Máximo (Max-Power)": "Max Power Mode",
    "Modo Viagem (Economia Extrema)": "Travel Mode (Extreme Eco)",
    "Conservação da Bateria (~80%)": "Battery Conservation (~80%)",
    "Carregar até 100% Só Hoje": "Charge to 100% Today Only",
    "Iniciar com o sistema": "Start with system",
    "Verificar Sistema / Jogos": "Check System / Games",
    "Abrir Ducksvantage": "Open Ducksvantage",
    "Encerrar Aplicativo": "Quit Ducksvantage",
    # About / Settings Tab
    "Preferências & Integração": "Preferences & Integration",
    "Hardware & Permissões": "Hardware & Permissions",
    "Copiar Diagnóstico de Hardware": "Copy Hardware Diagnostics",
    "Verificar Atualizações": "Check for Updates",
    "Saúde e Vida Útil do SSD NVMe (SMART)": "NVMe SSD Health & Wear (SMART)",
    "Inicia o Ducksvantage silenciosamente na bandeja ao ligar o computador.": "Starts Ducksvantage silently in the system tray at login.",
    "Preferências do Aplicativo, Pop-up OSD & Backup": "App Preferences, OSD Pop-up & Backup",
    "Personalize o overlay OSD no Wayland/X11, perfis de tomada/bateria e exporte suas configurações.": "Customize Wayland/X11 OSD overlay, AC/Battery profiles, theme and backups.",
    "Exibir Pop-up Flutuante (OSD) ao trocar Fn+Q, Jogos ou Brilho": "Show Floating Pop-up (OSD) on Fn+Q, Games or Brightness",
    "Posição:": "Position:",
    "Duração:": "Duration:",
    "Testar OSD": "Test OSD",
    "Minimizar para a bandeja do sistema ao clicar em Fechar (X)": "Minimize to system tray when clicking Close (X)",
    "Idioma / Language:": "Language:",
    "Tema Visual:": "Visual Theme:",
    "Alternar perfil térmico automaticamente entre Tomada (AC) e Bateria": "Auto-switch thermal profile between AC Power and Battery",
    "Perfil na Tomada (AC):": "On AC Power:",
    "Perfil na Bateria:": "On Battery:",
    "Personalizar Modo Viagem (Economia)": "Customize Travel Mode (Eco)",
    "Trava Fn (Fn-Lock) • Alterna F1–F12 diretos vs multimídia": "Fn-Lock • Toggles F1–F12 standard vs media keys",
    "Energia USB Sempre Ativa (Carregar celular com notebook suspenso)": "Always-On USB Power (Charge devices while suspended)",
    "Exportar Backup (JSON)": "Export Backup (JSON)",
    "Importar Backup (JSON)": "Import Backup (JSON)",
    "Restaurar Padrão de Fábrica": "Factory Reset",
    "Resetar Configurações": "Reset Settings",
    "Permissões do Sistema (Acesso Direto sem Senha)": "System Permissions (Passwordless Access)",
    "Instalar / Reparar Permissões UDEV": "Install / Repair UDEV Permissions",
    "Copiar Regra UDEV": "Copy UDEV Rules",
    "Integração com Desktop & Barras (KDE Plasma 6 • Waybar • Hyprland • Sway)": "Desktop & Bar Integration (KDE Plasma 6 • Waybar • Hyprland • Sway)",
    "Instalar Widget Plasma 6 (Plasmoid)": "Install Plasma 6 Widget (Plasmoid)",
    "Ativar Plugin KRunner (Alt+Espaço)": "Enable KRunner Plugin (Alt+Space)",
    "Copiar Config Waybar / Hyprland / Sway": "Copy Waybar / Hyprland / Sway Config",
    # Tabs headers & primary controls
    "CPU Turbo Boost": "CPU Turbo Boost",
    "CPU Scaling Governor": "CPU Scaling Governor",
    "Modo de Ventilação": "Cooling Mode",
    "Aplicar": "Apply",
    "Forçar Turbo (~5500 RPM)": "Force Max (~5500 RPM)",
    "Voltar p/ Auto EC": "Back to EC Auto",
    "Aplicar Alvos Térmicos": "Apply Thermal Targets",
    "Aplicar Curva no EC": "Apply EC Fan Curve",
    "Aplicar Limites TDP": "Apply TDP Limits",
    "Confirmar Estabilidade": "Confirm Stability",
    "Reset 0 mV": "Reset 0 mV",
    "Energia da Placa Dedicada (Optimus / D3cold)": "Dedicated GPU Power (Optimus / D3cold)",
    "Acordar GPU Agora": "Wake GPU Now",
    "Potência da GPU & Modo Custom Lenovo": "GPU Power & Lenovo Custom Mode",
    "Restaurar Padrão": "Restore Defaults",
    "Aplicar Limites Custom": "Apply Custom Limits",
    "GPU MUX Switch": "GPU MUX Switch",
    "Taxa de Atualização do Painel": "Panel Refresh Rate",
    "Ciclar Fn + R": "Cycle Fn + R",
    "Trocar Hz Automaticamente (Tomada vs Bateria)": "Auto-Switch Refresh Rate (AC vs Battery)",
    "Na tomada:": "On AC:",
    "Na bateria:": "On Battery:",
    "VRR / Adaptive Sync (Taxa Variável)": "VRR / Adaptive Sync",
    "Modo Mesa / Monitor Externo Automático (HDMI / DP)": "Dock Mode / External Monitor Auto-Switch",
    "Firmware Lenovo (BIOS / WMI)": "Lenovo Firmware (BIOS / WMI)",
    "Presets Personalizados (1 Clique)": "Custom Presets (1-Click)",
    "Salvar Estado Atual": "Save Current State",
    "Importar": "Import",
    "Exportar": "Export",
    "Auto-Switch em Jogos & Regras por Aplicativo": "Game Auto-Switch & App Power Rules",
    "Mapeador de Teclas & Atalhos Globais": "Key Mapper & Global Shortcuts",
    "Histórico de Sessões de Jogo": "Game Session History",
    "Limpar": "Clear",
    "Testar": "Test",
    "Remover": "Remove",
    "Modo de Conservação (Limite de 80%)": "Conservation Mode (~80% Limit)",
    "Carregar até 100% Só Hoje (Carga Única)": "Charge to 100% Today Only (One-Time)",
    "Carregamento Rápido (Rapid Charge)": "Rapid Charge",
    "Saúde e Diagnóstico da Bateria": "Battery Health & Diagnostics",
    "Histórico de Saúde da Bateria": "Battery Health History",
    "Rede & Economia de Energia": "Network & Power Saving",
    "Baixa Latência no Wi-Fi (Modo Jogos Online)": "Wi-Fi Low Latency (Online Gaming)",
    "Bloqueio de Wake-on-USB na Suspensão (Modo Mochila)": "Block Wake-on-USB on Suspend (Backpack Mode)",
    "Alertas de Carga e Temperatura": "Charge & Thermal Alerts",
    "Testar Notificação": "Test Notification",
    "Quem Está Acordando a GPU NVIDIA?": "What Is Waking the NVIDIA GPU?",
    "Liberar GPU p/ Economia": "Release GPU to Sleep",
    "Central de Verificação & Reparo Rápido": "Verification & Quick Repair Center",
    "Verificação do Sistema": "System Check",
    "Verificar Sistema Agora": "Run System Check",
    "Verificação para Jogos (FPS Baixo / Crash)": "Gaming Check (Low FPS / Crashes)",
    "Verificar Jogos Agora": "Run Gaming Check",
    "Corrigir Tudo (1 Clique)": "Fix All (1-Click)",
    "Copiar Comando": "Copy Command",
    "Iluminação RGB do Teclado • 4 Zonas Lenovo": "4-Zone Keyboard RGB Lighting",
    "Efeito de Iluminação:": "Lighting Effect:",
    "Cores das 4 Zonas Físicas do Teclado (Esquerda → NumPad)": "4 Physical Zone Colors (Left → NumPad)",
    "Aplicar no Teclado": "Apply to Keyboard",
    "Escolher Cor": "Pick Color",
    "Configurar Acesso Sem Senha": "Setup Passwordless Access",
    "Atualizar Permissões": "Update Permissions",
    "Manter sempre acordada:": "Keep always awake:",
    "Atalhos, Presets & Horários": "Hotkeys, Presets & Schedules",
    "Jogos & Regras": "Games & Rules",
    "Auto-Switch Jogos": "Game Auto-Switch",
    "Carga & Saúde": "Charge & Health",
    "Rede, Wi-Fi & Mochila": "Network, Wi-Fi & Backpack",
    "Fechar": "Close",
    "Abrir no GitHub": "Open on GitHub",
}


def set_language(lang: str) -> str:
    global _CURRENT_LANG
    _CURRENT_LANG = lang if lang in ("pt_BR", "en_US") else "pt_BR"
    return _CURRENT_LANG


def get_language() -> str:
    return _CURRENT_LANG


def tr(text: str) -> str:
    """Traduz texto estático ou conhecido quando o idioma ativo for en_US."""
    if _CURRENT_LANG != "en_US" or not text:
        return text
    return EN_US.get(text, text)


def _apply_one_text(obj, getter_name: str, setter_name: str, prop_name: str) -> None:
    cur = getattr(obj, getter_name)()
    src = obj.property(prop_name)
    if src is None:
        if cur not in EN_US:
            return
        src = cur
        obj.setProperty(prop_name, src)
    target = tr(src) if _CURRENT_LANG == "en_US" else src
    if target != cur:
        getattr(obj, setter_name)(target)


def apply_widget_translations(root: QWidget) -> None:
    """Aplica ou restaura traduções em toda a árvore Qt de forma reversível."""
    if root is None:
        return
    for cls in (QLabel, QPushButton):
        for w in root.findChildren(cls):
            _apply_one_text(w, "text", "setText", "_dv_src_text")
    for w in root.findChildren(QWidget):
        tip = w.toolTip()
        src_tip = w.property("_dv_src_tip")
        if src_tip is None:
            if tip and tip in EN_US:
                w.setProperty("_dv_src_tip", tip)
                src_tip = tip
            else:
                continue
        target_tip = tr(src_tip) if _CURRENT_LANG == "en_US" else src_tip
        if target_tip != tip:
            w.setToolTip(target_tip)
    for act in root.findChildren(QAction):
        _apply_one_text(act, "text", "setText", "_dv_src_text")
    for cb in root.findChildren(QComboBox):
        src_list = cb.property("_dv_src_items")
        if not isinstance(src_list, list) or len(src_list) != cb.count():
            items = [cb.itemText(i) for i in range(cb.count())]
            if not any(t in EN_US for t in items):
                continue
            src_list = items
            cb.setProperty("_dv_src_items", src_list)
        for idx, orig in enumerate(src_list):
            if orig not in EN_US:
                continue
            target = tr(orig) if _CURRENT_LANG == "en_US" else orig
            if cb.itemText(idx) != target:
                cb.setItemText(idx, target)
