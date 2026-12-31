"""
Tokens de Design e Constantes Visuais do Ducksvantage (ui/theme_tokens.py).
Estilo 3 — Vantage Refinado: paleta obsidiana/grafite fosca com destaque azul-aço sóbrio.
Todas as cores utilizam códigos hexadecimais puros para total compatibilidade com QPainter e QSS.
"""


class ThemeTokens:
    # -------------------------------------------------------------------------
    # Superfícies Neutras Foscas (Estilo Obsidiana / Grafite Industrial)
    # -------------------------------------------------------------------------
    BG_APP = "#141517"                 # Fundo principal da janela
    BG_SIDEBAR = "#16171a"             # Barra lateral de navegação
    BG_HEADER = "#181a1d"              # Cabeçalho superior fino
    BG_CARD = "#1c1e22"                # Cartões principais
    BG_CARD_HOVER = "#23262b"          # Superfície secundária / hover
    BG_CARD_ACTIVE = "#222936"         # Item / bloco selecionado
    BG_POPUP = "#202328"               # Diálogos e menus
    BG_OSD = "#181a1e"                 # Fundo do popup OSD flutuante
    BG_SURFACE_DEEP = "#121316"        # Fundos de gráficos e campos de entrada

    # Bordas e Destaque Coeso
    BORDER_DEFAULT = "#2c3037"         # Divisor e contorno padrão 1px
    BORDER_HOVER = "#3d434d"           # Contorno em hover
    BORDER_CYAN = "#60a5fa"            # Alias preservado: Azul-aço refinado
    ACCENT_STEEL = "#60a5fa"           # Azul-aço principal de destaque
    ACCENT_MUTED = "#94a3b8"           # Ardósia suave para séries secundárias

    # Tipografia, Textos e Ícones
    TEXT_WHITE_100 = "#f4f5f7"         # Texto primário
    TEXT_LIGHT_GRAY = "#8f96a3"        # Labels secundários e metadados
    TEXT_WHITE_80 = "#c9ced6"          # Texto intermediário
    TEXT_WHITE_60 = "#8f96a3"          # Subtítulos secundários
    TEXT_WHITE_40 = "#666d7a"          # Textos auxiliares discretos
    ICON_INACTIVE = "#7b8290"          # Cor base de ícones inativos

    # Cores dos Perfis Térmicos (Sóbrias)
    THERMAL_QUIET = "#60a5fa"          # Azul-aço Modo Silencioso
    THERMAL_BALANCED = "#93c5fd"       # Azul claro Modo Equilibrado
    THERMAL_PERFORMANCE = "#ef4444"    # Vermelho discreto Modo Desempenho
    THERMAL_CUSTOM = "#818cf8"         # Índigo suave Modo Custom / Max-Power

    # Cores de Ação e Status
    COLOR_PRIMARY = "#3b82f6"
    COLOR_PRIMARY_HOVER = "#60a5fa"
    COLOR_SUCCESS = "#34d399"
    STATUS_GREEN = "#34d399"
    COLOR_WARNING = "#f59e0b"
    STATUS_WARNING = "#f59e0b"
    COLOR_DANGER = "#ef4444"
    STATUS_DANGER = "#ef4444"
    LEGION_RED = "#ef4444"

    # Gradientes Coesos dos Medidores (Paleta Aço Refinada)
    GRAD_CPU = ("#3b82f6", "#60a5fa")
    GRAD_GPU = ("#60a5fa", "#93c5fd")
    GRAD_RAM = ("#3b82f6", "#60a5fa")
    GRAD_STORAGE = ("#3b82f6", "#60a5fa")
    GRAD_BATTERY = ("#10b981", "#34d399")
    GRAD_BUTTON = ("#2563eb", "#3b82f6")

    # Geometria e Raios de Borda
    RADIUS_CARD = 10
    RADIUS_BUTTON = 6
    RADIUS_TAG = 5
    RADIUS_OSD = 14

    # Tipografia
    FONT_NAME = "Inter"
    FONT_FAMILY = '"Inter", "Noto Sans", "Segoe UI", "Roboto", sans-serif'
    FONT_SIZE_TITLE = 18
    FONT_SIZE_SUBTITLE = 14
    FONT_SIZE_BODY = 12
    FONT_SIZE_SMALL = 10


THEME_PRESETS = {
    "obsidian": {
        "label": "Obsidiana (Azul-Aço)",
        "BG_APP": "#141517",
        "BG_SIDEBAR": "#16171a",
        "BG_HEADER": "#181a1d",
        "BG_CARD": "#1c1e22",
        "BG_CARD_HOVER": "#23262b",
        "BG_CARD_ACTIVE": "#222936",
        "BG_NAV_ACTIVE": "#22252b",
        "BORDER_DEFAULT": "#2c3037",
        "BORDER_HOVER": "#3d434d",
        "ACCENT_STEEL": "#60a5fa",
        "COLOR_PRIMARY": "#3b82f6",
        "GRAD_BTN_DARK": "#2563eb",
    },
    "legion_red": {
        "label": "Legion (Vermelho)",
        "BG_APP": "#141517",
        "BG_SIDEBAR": "#16171a",
        "BG_HEADER": "#181a1d",
        "BG_CARD": "#1c1e22",
        "BG_CARD_HOVER": "#262225",
        "BG_CARD_ACTIVE": "#2f1b1f",
        "BG_NAV_ACTIVE": "#291d20",
        "BORDER_DEFAULT": "#332a2d",
        "BORDER_HOVER": "#4b383d",
        "ACCENT_STEEL": "#f87171",
        "COLOR_PRIMARY": "#ef4444",
        "GRAD_BTN_DARK": "#dc2626",
    },
    "emerald": {
        "label": "Esmeralda (Eco)",
        "BG_APP": "#141517",
        "BG_SIDEBAR": "#16171a",
        "BG_HEADER": "#181a1d",
        "BG_CARD": "#1c1e22",
        "BG_CARD_HOVER": "#202725",
        "BG_CARD_ACTIVE": "#182d27",
        "BG_NAV_ACTIVE": "#1b2824",
        "BORDER_DEFAULT": "#293531",
        "BORDER_HOVER": "#384b44",
        "ACCENT_STEEL": "#34d399",
        "COLOR_PRIMARY": "#10b981",
        "GRAD_BTN_DARK": "#059669",
    },
    "high_contrast": {
        "label": "Alto Contraste",
        "BG_APP": "#090a0d",
        "BG_SIDEBAR": "#0c0e12",
        "BG_HEADER": "#0e1015",
        "BG_CARD": "#12151c",
        "BG_CARD_HOVER": "#1b202b",
        "BG_CARD_ACTIVE": "#172536",
        "BG_NAV_ACTIVE": "#18202c",
        "BORDER_DEFAULT": "#4b5563",
        "BORDER_HOVER": "#6b7280",
        "ACCENT_STEEL": "#38bdf8",
        "COLOR_PRIMARY": "#0ea5e9",
        "GRAD_BTN_DARK": "#0284c7",
    },
}


def apply_theme(theme_id: str) -> str:
    """Atualiza os tokens globais em ThemeTokens para o tema escolhido."""
    tid = theme_id if theme_id in THEME_PRESETS else "obsidian"
    p = THEME_PRESETS[tid]
    ThemeTokens.BG_APP = p["BG_APP"]
    ThemeTokens.BG_SIDEBAR = p["BG_SIDEBAR"]
    ThemeTokens.BG_HEADER = p["BG_HEADER"]
    ThemeTokens.BG_CARD = p["BG_CARD"]
    ThemeTokens.BG_CARD_HOVER = p["BG_CARD_HOVER"]
    ThemeTokens.BG_CARD_ACTIVE = p["BG_CARD_ACTIVE"]
    ThemeTokens.BORDER_DEFAULT = p["BORDER_DEFAULT"]
    ThemeTokens.BORDER_HOVER = p["BORDER_HOVER"]
    ThemeTokens.BORDER_CYAN = p["ACCENT_STEEL"]
    ThemeTokens.ACCENT_STEEL = p["ACCENT_STEEL"]
    ThemeTokens.COLOR_PRIMARY = p["COLOR_PRIMARY"]
    ThemeTokens.COLOR_PRIMARY_HOVER = p["ACCENT_STEEL"]
    ThemeTokens.GRAD_CPU = (p["COLOR_PRIMARY"], p["ACCENT_STEEL"])
    ThemeTokens.GRAD_RAM = (p["COLOR_PRIMARY"], p["ACCENT_STEEL"])
    ThemeTokens.GRAD_STORAGE = (p["COLOR_PRIMARY"], p["ACCENT_STEEL"])
    ThemeTokens.GRAD_BUTTON = (p["GRAD_BTN_DARK"], p["COLOR_PRIMARY"])
    return tid


def render_stylesheet(qss_text: str, theme_id: str) -> str:
    """Aplica o tema escolhido sobre o template styles.qss sem modificar o arquivo em disco."""
    tid = theme_id if theme_id in THEME_PRESETS else "obsidian"
    if tid == "obsidian":
        return qss_text
    base = THEME_PRESETS["obsidian"]
    target = THEME_PRESETS[tid]
    out = qss_text
    for key in (
        "BG_APP", "BG_SIDEBAR", "BG_HEADER", "BG_CARD", "BG_CARD_HOVER",
        "BG_CARD_ACTIVE", "BG_NAV_ACTIVE", "BORDER_DEFAULT", "BORDER_HOVER",
        "ACCENT_STEEL", "COLOR_PRIMARY", "GRAD_BTN_DARK",
    ):
        out = out.replace(base[key], target[key])
    return out
