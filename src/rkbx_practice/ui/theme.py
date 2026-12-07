"""Temas visuales de la ventana.

- ``neon`` (por defecto, pedido del usuario: «que la app se parezca a la web»): fondo #07060B con la
  cuadrícula de la web, tarjetas oscuras con borde fino y esquinas de 20 px, cian #22E5FF, magenta
  #FF2BD6 (botón principal), botones en píldora y las fuentes de la web incluidas en ``ui/fonts``
  (Unbounded en títulos, Inter en el texto, JetBrains Mono en números y etiquetas).
- ``material``: Material Design 3 oscuro — superficies por
  capas sin bordes, esquinas redondeadas, botones en píldora, pestañas con indicador y color
  primario lila.
- ``rekordbox``: el estilo anterior, inspirado en Rekordbox (negro, gris y azul).
- ``system``: el estilo normal de Windows.

Se cambia en el menú Ver → Tema (``ui.theme``) y se aplica al momento: `apply()` actualiza los
colores de este módulo (los usan los dibujos y paneles) y devuelve la hoja de estilos;
`install(app, nombre)` además carga las fuentes y fija la paleta de la aplicación.
"""

from __future__ import annotations

import colorsys
from pathlib import Path

PALETTES = {
    "rekordbox": {
        "BG": "#141414", "PANEL": "#1e1e1e", "PANEL_2": "#262626", "BORDER": "#333333",
        "TEXT": "#e6e6e6", "TEXT_DIM": "#8c8c8c", "ACCENT": "#2a8cff", "ON_ACCENT": "#ffffff",
        "TONAL": "#262626", "ON_TONAL": "#e6e6e6", "MASTER": "#ff8a00", "REC": "#e53935",
        "OK": "#2e7d32",
    },
    # Neón: la paleta de la web (landing, revisión, «Mi cuenta", `web/style.css`).
    "neon": {
        "BG": "#07060B", "PANEL": "#0E0C16", "PANEL_2": "#14111F", "BORDER": "#2A2638",
        "TEXT": "#F4F2FF", "TEXT_DIM": "#A9A6BD", "ACCENT": "#22E5FF", "ON_ACCENT": "#07060B",
        "TONAL": "#1C1830", "ON_TONAL": "#F4F2FF", "MASTER": "#FF2BD6", "REC": "#FF2BD6",
        "OK": "#3DFFA2",
        "DEEP": "#08070D", "LINE": "#1E1B2B", "LINE3": "#3A3550", "SOFT": "#C9C6DA",
        "CYAN": "#22E5FF", "PINK": "#FF2BD6", "VIOLET": "#9B7BFF", "WARN": "#FFC83D", "BAD": "#FF4D6D",
    },
    # Material Design 3, esquema oscuro (primario lila de referencia de M3).
    "material": {
        "BG": "#141218", "PANEL": "#1d1b20", "PANEL_2": "#2b2930", "BORDER": "#49454f",
        "TEXT": "#e6e0e9", "TEXT_DIM": "#cac4d0", "ACCENT": "#d0bcff", "ON_ACCENT": "#381e72",
        "TONAL": "#4a4458", "ON_TONAL": "#e8def8", "MASTER": "#ffb871", "REC": "#f2b8b5",
        "OK": "#a8dab5",
    },
}
ROW_STYLES_BY_THEME = {
    # (fondo, texto) por estado de fila. Tonos oscuros para no deslumbrar en cabina.
    "rekordbox": {
        "loaded": ("#173a22", "#7ddc8f"),    # verde: ya cargado (tachado)
        "next": ("#4a4000", "#ffe14d"),      # amarillo: siguiente sugerencia
        "wildcard": ("#4d2c00", "#ffb04d"),  # naranja: comodín
        "skipped": ("#4a1717", "#ff8a80"),   # rojo: sugerencia saltada
    },
    "neon": {
        "loaded": ("#0F2A1F", "#3DFFA2"),
        "next": ("#3A3300", "#FFE14D"),
        "wildcard": ("#3D2400", "#FFB04D"),
        "skipped": ("#3D0F1C", "#FF4D6D"),
    },
    "material": {
        "loaded": ("#1f3a2a", "#a8dab5"),
        "next": ("#433e00", "#f3e27a"),
        "wildcard": ("#4d2e00", "#ffb871"),
        "skipped": ("#5c1d1b", "#f2b8b5"),
    },
}

# Colores que solo define el tema neón; los demás temas usan estos (dibujos de la pantalla de inicio).
_EXTRA_DEFAULTS = {
    "DEEP": "#101010", "LINE": "#2a2a2a", "LINE3": "#444444", "SOFT": "#cfcfcf",
    "CYAN": "#2a8cff", "PINK": "#ff8a00", "VIOLET": "#9b7bff", "WARN": "#ffb300", "BAD": "#e53935",
}

THEMES = ("neon", "material", "rekordbox", "system")
DEFAULT_THEME = "neon"
current = DEFAULT_THEME

# Colores en uso (los cambia apply()).
BG = PANEL = PANEL_2 = BORDER = TEXT = TEXT_DIM = ACCENT = ON_ACCENT = TONAL = ON_TONAL = ""
MASTER = REC = OK = ""
DEEP = LINE = LINE3 = SOFT = CYAN = PINK = VIOLET = WARN = BAD = ""
ROW_STYLES: dict[str, tuple[str, str]] = {}

_REKORDBOX_QSS = """
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 9pt;
}}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
QFrame#deckPanel, QFrame#suggestionPanel {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 3px;
}}
QLabel {{ background: transparent; }}
QLabel[role="dim"] {{ color: {TEXT_DIM}; }}
QLabel[role="deckNum"] {{
    background: {ACCENT}; color: #ffffff; font-weight: bold;
    border-radius: 2px; padding: 0px 6px;
}}
QLabel[role="master"] {{
    color: #000000; background: {MASTER}; font-weight: bold; font-size: 8pt;
    border-radius: 2px; padding: 0px 4px;
}}
QLabel[role="bpm"] {{ font-size: 16pt; font-weight: bold; color: #ffffff; }}
QPushButton {{
    background: {PANEL_2}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: 3px; padding: 4px 10px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background: #333333; }}
QPushButton:checked {{ background: {REC}; color: #ffffff; border-color: {REC}; }}
QComboBox, QDoubleSpinBox {{
    background: {PANEL_2}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: 3px; padding: 2px 6px;
}}
QComboBox QAbstractItemView {{
    background: {PANEL}; color: {TEXT};
    selection-background-color: {ACCENT}; selection-color: #ffffff;
}}
QCheckBox {{ background: transparent; }}
QTableWidget {{
    background: {PANEL}; alternate-background-color: #191919;
    gridline-color: transparent; border: 1px solid {BORDER};
}}
QHeaderView::section {{
    background: {PANEL_2}; color: {TEXT_DIM};
    border: none; border-right: 1px solid {BORDER}; padding: 3px 6px;
}}
QTableWidget::item {{ padding: 2px 4px; }}
QScrollBar:vertical {{ background: {PANEL}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #444444; min-height: 24px; border-radius: 4px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QProgressBar {{ background: #0c0c0c; border: 1px solid {BORDER}; border-radius: 2px; }}
QProgressBar::chunk {{ background: {ACCENT}; }}
QStatusBar {{ background: {PANEL_2}; color: {TEXT_DIM}; }}
QMenuBar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {PANEL_2}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; }}
QMenu::item {{ padding: 5px 24px 5px 20px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #ffffff; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 3px; top: -1px; }}
QTabBar::tab {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 5px 16px; margin-right: 2px;
                border-top-left-radius: 3px; border-top-right-radius: 3px; }}
QTabBar::tab:selected {{ background: {PANEL_2}; color: #ffffff; border-bottom-color: {PANEL_2}; }}
QPushButton[role="tile"] {{ text-align: left; padding: 10px 14px; font-size: 10pt; border-radius: 6px; }}
QPushButton[role="bigToggle"] {{ font-size: 12pt; font-weight: bold; padding: 10px; border-radius: 6px; }}
QPushButton[role="bigToggle"]:checked {{ background: {OK}; border-color: {OK}; }}
QPushButton[role="primary"] {{ background: {MASTER}; color: #111111; font-weight: bold; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
"""

_MATERIAL_QSS = """
QWidget {{
    background: {BG}; color: {TEXT};
    font-family: "Roboto", "Segoe UI Variable Text", "Segoe UI", Arial, sans-serif;
    font-size: 10pt;
}}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: none; border-radius: 6px; padding: 6px 8px; }}
QLabel {{ background: transparent; }}
QLabel[role="dim"] {{ color: {TEXT_DIM}; }}
QFrame#deckPanel, QFrame#suggestionPanel {{
    background: {PANEL}; border: none; border-radius: 16px;
}}
QLabel[role="deckNum"] {{
    background: {ACCENT}; color: {ON_ACCENT}; font-weight: bold;
    border-radius: 10px; padding: 1px 9px;
}}
QLabel[role="master"] {{
    color: #2b1700; background: {MASTER}; font-weight: bold; font-size: 8pt;
    border-radius: 9px; padding: 1px 8px;
}}
QLabel[role="bpm"] {{ font-size: 18pt; font-weight: 500; color: {TEXT}; }}
QPushButton {{
    background: {TONAL}; color: {ON_TONAL};
    border: none; border-radius: 18px; padding: 8px 18px; font-weight: 500;
}}
QPushButton:hover {{ background: #5a536a; }}
QPushButton:pressed {{ background: #635b74; }}
QPushButton:disabled {{ background: #2b2930; color: #6f6a76; }}
QPushButton:checked {{ background: {REC}; color: #601410; }}
QToolButton {{ background: {TONAL}; color: {ON_TONAL}; border: none; border-radius: 15px; }}
QToolButton:hover {{ background: #5a536a; }}
QToolButton:disabled {{ background: #2b2930; color: #6f6a76; }}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: transparent; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: 8px; padding: 5px 10px;
    selection-background-color: {ACCENT}; selection-color: {ON_ACCENT};
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {TEXT_DIM}; }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border: 2px solid {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {PANEL_2}; color: {TEXT}; border: none; border-radius: 8px; padding: 4px;
    selection-background-color: {TONAL}; selection-color: {ON_TONAL}; outline: none;
}}
QCheckBox {{ background: transparent; spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 4px; border: 2px solid {TEXT_DIM}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QTableWidget, QListWidget, QPlainTextEdit {{
    background: {PANEL}; alternate-background-color: #211f26;
    gridline-color: transparent; border: none; border-radius: 12px;
    selection-background-color: {TONAL}; selection-color: {ON_TONAL};
}}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: {PANEL}; color: {TEXT_DIM}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 6px 8px; font-weight: 500;
}}
QTableWidget::item {{ padding: 3px 6px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; min-height: 28px; border-radius: 4px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QProgressBar {{ background: {PANEL_2}; border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; }}
QMenuBar {{ background: {BG}; padding: 2px 4px; }}
QMenuBar::item {{ padding: 6px 12px; background: transparent; border-radius: 14px; }}
QMenuBar::item:selected {{ background: {PANEL_2}; }}
QMenu {{ background: {PANEL_2}; border: none; border-radius: 10px; padding: 6px 0; }}
QMenu::item {{ padding: 8px 28px 8px 16px; border-radius: 0; }}
QMenu::item:selected {{ background: #36343b; }}
QMenu::item:checked {{ color: {ACCENT}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 6px 0; }}
QTabWidget::pane {{ border: none; top: 0; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {TEXT_DIM}; border: none;
    border-bottom: 3px solid transparent; padding: 10px 20px; margin: 0 2px; font-weight: 500;
}}
QTabBar::tab:hover {{ color: {TEXT}; background: {PANEL}; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QTabBar::tab:selected {{ color: {ACCENT}; border-bottom: 3px solid {ACCENT}; }}
QDockWidget {{ color: {TEXT_DIM}; }}
QDockWidget::title {{ background: {PANEL}; padding: 8px 12px; }}
QDialog {{ background: {BG}; }}
QMessageBox {{ background: {PANEL_2}; }}
QPushButton[role="tile"] {{
    text-align: left; padding: 14px 18px; font-size: 10pt; border-radius: 16px;
    background: {PANEL}; color: {TEXT};
}}
QPushButton[role="tile"]:hover {{ background: {PANEL_2}; }}
QPushButton[role="bigToggle"] {{
    font-size: 13pt; font-weight: 500; padding: 14px; border-radius: 28px;
    background: {TONAL}; color: {ON_TONAL};
}}
QPushButton[role="bigToggle"]:checked {{ background: {ACCENT}; color: {ON_ACCENT}; }}
QPushButton[role="primary"] {{ background: {ACCENT}; color: {ON_ACCENT}; }}
QPushButton[role="primary"]:hover {{ background: #e0d2ff; }}
QFrame#card {{ background: {PANEL}; border: none; border-radius: 16px; }}
"""


def rounded() -> bool:
    """Temas con esquinas redondeadas y sin bordes marcados (Material y Neón)."""
    return current in ("material", "neon")


def is_neon() -> bool:
    return current == "neon"


def apply(name: str | None) -> str:
    """Activa un tema: actualiza los colores del módulo y devuelve la hoja de estilos ("" = sistema)."""
    global current, ROW_STYLES
    name = name if name in THEMES else DEFAULT_THEME
    current = name
    pal = dict(_EXTRA_DEFAULTS)
    pal.update(PALETTES["rekordbox" if name == "system" else name])
    globals().update(pal)
    ROW_STYLES = ROW_STYLES_BY_THEME["rekordbox" if name == "system" else name]
    if name == "system":
        return ""
    if name == "neon":
        pal.update(FONT_UI=FONT_UI, FONT_TITLE=FONT_TITLE, FONT_MONO=FONT_MONO, GRID=_asset_url("grid.png"),
                   ARROW_DOWN=_asset_url("arrow_down.png"), SPIN_UP=_asset_url("spin_up.png"),
                   SPIN_DOWN=_asset_url("spin_down.png"), CHECK=_asset_url("check.png"))
        return _NEON_QSS.format(**pal)
    return (_MATERIAL_QSS if name == "material" else _REKORDBOX_QSS).format(**pal)


def install(app, name: str | None) -> None:
    """Aplica el tema a toda la aplicación: fuentes incluidas, hoja de estilos y paleta.

    La paleta hace falta además de la hoja de estilos: las ventanas sin hoja propia (y lo que Qt
    dibuja sin pasar por ella) toman de ahí el fondo y el texto."""
    from PySide6.QtGui import QColor, QFont, QPalette
    load_fonts()
    qss = apply(name)
    if current == "system":
        app.setPalette(app.style().standardPalette())
        app.setFont(QFont())
        app.setStyleSheet("")
        return
    pal = QPalette()
    for role, color in ((QPalette.Window, BG), (QPalette.Base, DEEP), (QPalette.AlternateBase, PANEL),
                        (QPalette.WindowText, TEXT), (QPalette.Text, TEXT), (QPalette.ButtonText, TEXT),
                        (QPalette.Button, PANEL_2), (QPalette.ToolTipBase, PANEL_2),
                        (QPalette.ToolTipText, TEXT), (QPalette.Highlight, ACCENT),
                        (QPalette.HighlightedText, ON_ACCENT), (QPalette.Link, CYAN),
                        (QPalette.PlaceholderText, TEXT_DIM)):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    if current == "neon":
        f = QFont(ui_family())
        f.setPointSizeF(10)
        app.setFont(f)
    app.setStyleSheet(qss)


# ---------------------------------------------------------------------------
# Fuentes de la web incluidas en la app (SIL OFL 1.1, ver ui/fonts/OFL.txt)
# ---------------------------------------------------------------------------
FONTS_DIR = Path(__file__).resolve().parent / "fonts"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
FONT_UI = '"Inter", "Segoe UI Variable Text", "Segoe UI", Arial, sans-serif'
FONT_TITLE = '"Unbounded", "Segoe UI Variable Display", "Segoe UI", Arial, sans-serif'
FONT_MONO = '"JetBrains Mono", "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace'
_loaded_families: set[str] | None = None


def load_fonts() -> set[str]:
    """Registra las fuentes de ``ui/fonts`` (una vez). Sin ellas se usan Segoe UI / Consolas."""
    global _loaded_families
    if _loaded_families is not None:
        return _loaded_families
    _loaded_families = set()
    try:
        from PySide6.QtGui import QFontDatabase
    except ImportError:
        return _loaded_families
    for path in sorted(FONTS_DIR.glob("*.ttf")) + sorted(FONTS_DIR.glob("*.otf")):
        fid = QFontDatabase.addApplicationFont(str(path))
        if fid >= 0:
            _loaded_families.update(QFontDatabase.applicationFontFamilies(fid))
    return _loaded_families


def _family(preferred: str, fallbacks: tuple[str, ...]) -> str:
    try:
        from PySide6.QtGui import QFontDatabase
        have = set(QFontDatabase.families())
    except Exception:  # noqa: BLE001  (sin Qt o sin aplicación)
        return preferred
    for f in (preferred,) + fallbacks:
        if f in have:
            return f
    return preferred


def ui_family() -> str:
    return _family("Inter", ("Segoe UI Variable Text", "Segoe UI"))


def title_family() -> str:
    return _family("Unbounded", ("Segoe UI Variable Display", "Segoe UI"))


def mono_family() -> str:
    return _family("JetBrains Mono", ("Cascadia Mono", "Consolas", "DejaVu Sans Mono"))


def _asset_url(name: str) -> str:
    """Imagen de ``ui/assets`` para la hoja de estilos (cuadrícula de 56 px del fondo, flechas, ✓)."""
    p = ASSETS_DIR / name
    return f'url("{p.as_posix()}")' if p.is_file() else "none"


# Neón (por defecto): la web en la ventana. Los contenedores son transparentes para que se vea la
# cuadrícula del fondo; las tarjetas (`QFrame#card`, `#deckPanel`, `#suggestionPanel`) tienen el
# panel oscuro con borde fino y esquinas de 20 px, como `.card` de la web.
_NEON_QSS = """
QWidget {{
    background: transparent; color: {TEXT};
    font-family: {FONT_UI}; font-size: 10pt;
}}
QMainWindow, QDialog, QMessageBox {{
    background-color: {BG}; background-image: {GRID};
}}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {LINE3}; border-radius: 8px; padding: 6px 9px; }}
QLabel {{ background: transparent; }}
QLabel[role="dim"] {{ color: {TEXT_DIM}; }}
QLabel[role="soft"] {{ color: {SOFT}; }}
QLabel[role="kicker"] {{ color: {TEXT_DIM}; font-family: {FONT_MONO}; font-size: 8pt; font-weight: 600; }}
QLabel[role="kickerCyan"] {{ color: {CYAN}; font-family: {FONT_MONO}; font-size: 8pt; font-weight: 600; }}
QLabel[role="title"] {{ font-family: {FONT_TITLE}; font-size: 16pt; font-weight: 700; color: {TEXT}; }}
QLabel[role="subtitle"] {{ font-family: {FONT_TITLE}; font-size: 11pt; font-weight: 600; color: {TEXT}; }}
QLabel[role="brand"] {{ font-family: {FONT_TITLE}; font-size: 13pt; font-weight: 700; color: {TEXT}; }}
QLabel[role="error"] {{ color: {BAD}; }}
QLabel[role="ok"] {{ color: {OK}; }}
QLabel[role="warn"] {{ color: {WARN}; }}
QLabel[role="pill"] {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 13px; padding: 4px 12px;
    color: {SOFT}; font-family: {FONT_MONO}; font-size: 8pt;
}}
QLabel[role="deckNum"] {{
    background: {CYAN}; color: {BG}; font-family: {FONT_MONO}; font-weight: 700;
    border-radius: 9px; padding: 1px 9px;
}}
QLabel[role="master"] {{
    background: {PINK}; color: {BG}; font-family: {FONT_MONO}; font-weight: 700; font-size: 8pt;
    border-radius: 8px; padding: 2px 8px; min-height: 12px;
}}
QLabel[role="bpm"] {{ color: {CYAN}; font-family: {FONT_MONO}; font-size: 20pt; font-weight: 700; }}
QLabel[role="value"] {{ font-weight: 600; font-size: 11pt; }}
QLabel[role="mono"] {{ font-family: {FONT_MONO}; color: {CYAN}; font-weight: 700; }}

QFrame#card, QFrame#deckPanel, QFrame#suggestionPanel, QGroupBox {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 20px;
}}
QFrame#loginCard {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 24px; }}
QFrame#segmented {{ background: {DEEP}; border: none; border-radius: 14px; }}
QFrame#header {{ background: transparent; border: none; border-bottom: 1px solid {LINE}; }}
QGroupBox {{ margin-top: 14px; padding: 14px 10px 10px 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 16px; padding: 0 6px; color: {TEXT_DIM};
                    font-family: {FONT_MONO}; font-size: 8pt; }}

QPushButton {{
    background: {PANEL_2}; color: {TEXT}; border: 1px solid {LINE3};
    border-radius: 17px; padding: 7px 16px; min-height: 20px; font-weight: 500;
}}
QPushButton:hover {{ border-color: {CYAN}; }}
QPushButton:pressed {{ background: #1C1830; }}
QPushButton:disabled {{ background: {PANEL}; color: #5C5870; border-color: {BORDER}; }}
QPushButton:checked {{ background: {PINK}; color: {BG}; border-color: {PINK}; font-weight: 600; }}
QPushButton:focus {{ outline: none; }}
QPushButton[role="primary"] {{ background: {PINK}; color: {BG}; border: 1px solid {PINK}; font-weight: 600; }}
QPushButton[role="primary"]:hover {{ background: #FF5CE0; border-color: #FF5CE0; }}
QPushButton[role="primary"]:disabled {{ background: #5A1F50; border-color: #5A1F50; color: #2A0F26; }}
QPushButton[role="cyan"] {{ background: {CYAN}; color: {BG}; border: 1px solid {CYAN}; font-weight: 600; }}
QPushButton[role="cyan"]:hover {{ background: #6BEFFF; border-color: #6BEFFF; }}
QPushButton[role="cyan"]:disabled {{ background: #12505A; border-color: #12505A; color: #08262B; }}
QPushButton[role="big"] {{ min-height: 30px; border-radius: 22px; font-size: 11pt; padding: 8px 20px; }}
QPushButton[role="link"] {{ background: transparent; border: none; color: {CYAN}; padding: 4px 0; text-align: left; }}
QPushButton[role="link"]:hover {{ color: {PINK}; }}
QPushButton[role="rec"] {{ background: transparent; color: {PINK}; border: 1px solid {PINK}; font-weight: 600; }}
QPushButton[role="rec"]:hover {{ background: #24102A; }}
QPushButton[role="rec"]:checked {{ background: {PINK}; color: {BG}; }}
QPushButton[role="chip"] {{
    background: {PANEL}; color: {SOFT}; border: 1px solid {BORDER}; border-radius: 13px;
    padding: 3px 12px; min-height: 18px; font-family: {FONT_MONO}; font-size: 8pt;
}}
QPushButton[role="chip"]:hover {{ border-color: {CYAN}; color: {TEXT}; }}
QPushButton[role="chip"]:checked {{ background: {CYAN}; color: {BG}; border-color: {CYAN}; font-weight: 700; }}
QPushButton[role="chip"][offline="true"] {{ color: {WARN}; border-color: #5A4A10; }}
QPushButton[role="seg"] {{
    background: transparent; border: none; border-radius: 10px; color: {SOFT};
    padding: 8px 14px; min-height: 22px; font-weight: 600;
}}
QPushButton[role="seg"]:hover {{ color: {TEXT}; }}
QPushButton[role="seg"]:checked {{ background: {CYAN}; color: {BG}; }}
QPushButton[role="tile"] {{
    text-align: left; padding: 14px 18px; font-size: 10pt; border-radius: 18px;
    background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER};
}}
QPushButton[role="tile"]:hover {{ background: {PANEL_2}; border-color: {CYAN}; }}
QPushButton[role="bigToggle"] {{
    font-family: {FONT_TITLE}; font-size: 11pt; font-weight: 600; padding: 14px; min-height: 26px;
    border-radius: 27px; background: {PANEL_2}; color: {TEXT}; border: 1px solid {LINE3};
}}
QPushButton[role="bigToggle"]:checked {{ background: {PINK}; color: {BG}; border-color: {PINK}; }}
QToolButton {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {LINE3}; border-radius: 14px; padding: 4px; }}
QToolButton:hover {{ border-color: {CYAN}; }}
QToolButton:checked {{ background: {CYAN}; color: {BG}; border-color: {CYAN}; }}
QToolButton:disabled {{ color: #5C5870; border-color: {BORDER}; }}

QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QTimeEdit {{
    background: {DEEP}; color: {TEXT}; border: 1px solid {LINE3}; border-radius: 12px;
    padding: 7px 12px; min-height: 18px;
    selection-background-color: {CYAN}; selection-color: {BG};
}}
QLineEdit[role="big"] {{ padding: 10px 14px; font-size: 11pt; }}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {{ border-color: #57506F; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {{ border: 1px solid {CYAN}; }}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled {{ color: #5C5870; border-color: {BORDER}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: {ARROW_DOWN}; width: 10px; height: 6px; margin-right: 10px; }}
QDoubleSpinBox::up-button, QSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::down-button {{
    background: transparent; border: none; width: 18px;
}}
QDoubleSpinBox::up-arrow, QSpinBox::up-arrow {{ image: {SPIN_UP}; width: 8px; height: 5px; }}
QDoubleSpinBox::down-arrow, QSpinBox::down-arrow {{ image: {SPIN_DOWN}; width: 8px; height: 5px; }}
QDoubleSpinBox::up-button, QSpinBox::up-button {{ subcontrol-position: top right; margin: 4px 8px 0 0; }}
QDoubleSpinBox::down-button, QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 8px 4px 0; }}
QComboBox QAbstractItemView {{
    background: {PANEL_2}; color: {TEXT}; border: 1px solid {LINE3}; border-radius: 10px; padding: 4px;
    selection-background-color: #1C1830; selection-color: {CYAN}; outline: none;
}}
QCheckBox, QRadioButton {{ background: transparent; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {LINE3}; background: {DEEP}; }}
QCheckBox::indicator:hover {{ border-color: {CYAN}; }}
QCheckBox::indicator:checked {{ background: {PINK}; border-color: {PINK}; image: {CHECK}; }}
QTableView::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {LINE3}; background: {DEEP}; }}
QTableView::indicator:hover {{ border-color: {CYAN}; }}
QTableView::indicator:checked {{ background: {PINK}; border-color: {PINK}; image: {CHECK}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {LINE3}; background: {DEEP}; }}
QRadioButton::indicator:checked {{ background: {CYAN}; border: 3px solid {DEEP}; }}

QTableWidget, QTableView {{
    background: transparent; alternate-background-color: #110F1A;
    gridline-color: transparent; border: none;
    selection-background-color: #1C1830; selection-color: {CYAN};
}}
QTableCornerButton::section {{ background: transparent; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {TEXT_DIM}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px 8px; font-family: {FONT_MONO}; font-size: 8pt; font-weight: 600;
}}
QTableWidget::item {{ padding: 3px 6px; }}
QListWidget, QListView, QPlainTextEdit, QTextEdit, QTreeView, QTreeWidget, QScrollArea[role="card"] {{
    background: {DEEP}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 14px;
    selection-background-color: #1C1830; selection-color: {CYAN};
}}
QPlainTextEdit, QTextEdit {{ padding: 6px; }}
QPlainTextEdit {{ font-family: {FONT_MONO}; font-size: 9pt; }}
QListWidget::item {{ padding: 8px 10px; border-radius: 10px; margin: 1px 4px; }}
QListWidget::item:hover {{ background: #120F1C; }}
QListWidget::item:selected {{ background: #1C1830; color: {CYAN}; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 6px 1px; }}
QScrollBar::handle:vertical {{ background: {LINE3}; min-height: 28px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: {CYAN}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px 6px; }}
QScrollBar::handle:horizontal {{ background: {LINE3}; min-width: 28px; border-radius: 3px; }}
QScrollBar::handle:horizontal:hover {{ background: {CYAN}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{ background: {DEEP}; border: none; border-radius: 4px; color: transparent; }}
QProgressBar::chunk {{ border-radius: 4px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN}, stop:1 {PINK}); }}
QSlider::groove:horizontal {{ height: 6px; background: {DEEP}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ border-radius: 3px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN}, stop:1 {PINK}); }}
QSlider::handle:horizontal {{ background: {TEXT}; border: 3px solid {CYAN}; width: 12px; height: 12px;
                              margin: -6px 0; border-radius: 9px; }}
QSlider::groove:vertical {{ width: 6px; background: {DEEP}; border-radius: 3px; }}
QSlider::handle:vertical {{ background: {TEXT}; border: 3px solid {CYAN}; width: 12px; height: 12px;
                            margin: 0 -6px; border-radius: 9px; }}
QSplitter::handle {{ background: transparent; }}

QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; }}
QMenuBar {{ background: transparent; padding: 2px 6px; }}
QMenuBar::item {{ padding: 5px 11px; background: transparent; border-radius: 12px; color: {SOFT}; }}
QMenuBar::item:selected {{ background: {PANEL_2}; color: {CYAN}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE3}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 8px; background: transparent; }}
QMenu::item:selected {{ background: #1C1830; color: {CYAN}; }}
QMenu::item:disabled {{ color: #5C5870; }}
QMenu::item:checked {{ color: {PINK}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 6px 8px; }}
QTabWidget::pane {{ border: none; top: 0; }}
QTabWidget::tab-bar {{ alignment: left; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: {DEEP}; color: {SOFT}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 7px 18px; margin: 0 6px 8px 0; font-weight: 600;
}}
QTabBar::tab:hover {{ color: {TEXT}; border-color: {LINE3}; }}
QTabBar::tab:selected {{ background: {CYAN}; color: {BG}; border-color: {CYAN}; }}
QDockWidget {{ color: {TEXT_DIM}; }}
QDockWidget::title {{ background: {PANEL}; padding: 8px 12px; border-bottom: 1px solid {BORDER}; }}
QDialogButtonBox QPushButton {{ min-width: 70px; }}
"""


def camelot_color(code: str) -> str | None:
    """Color de la rueda Camelot (1 = rojizo … 12, como un círculo de tonos). None si no aplica."""
    try:
        n = int(code[:-1])
        minor = code[-1].upper() == "A"
    except (ValueError, IndexError):
        return None
    hue = ((n - 1) / 12.0 + 0.95) % 1.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55 if minor else 0.40, 0.95)
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))


QSS = apply(DEFAULT_THEME)    # compatibilidad: hoja de estilos por defecto (y colores iniciales)
