"""Thème sombre anthracite, sans dégradé, coins quasi droits, icônes monochromes."""
from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

BG = "#1b1c1f"; PANEL = "#232427"; RAISED = "#2c2d31"; BORDER = "#36373c"
TEXT = "#d8d9dd"; MUTED = "#8c8e96"; ACCENT = "#9db8d2"; WARN = "#d9a35b"; ERR = "#d9685b"; OK = "#7fb58a"

QSS = f"""
* {{ font-family: "Inter", "Noto Sans", "DejaVu Sans"; font-size: 12px; color: {TEXT}; outline: 0; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#panel {{ background: {PANEL}; }}
QWidget {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
QPushButton, QToolButton {{ background: {RAISED}; border: 1px solid {BORDER}; padding: 5px 10px; border-radius: 2px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {MUTED}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: #5c5e65; border-color: #2c2d31; }}
QPushButton#primary {{ background: {ACCENT}; color: #14181c; border-color: {ACCENT}; font-weight: 600; }}
QPushButton#primary:disabled {{ background: #3a4550; color: #6d7780; border-color: #3a4550; }}
QPushButton#danger {{ border-color: {ERR}; }}
QToolButton:checked, QPushButton:checked {{ background: {BORDER}; border-color: {ACCENT}; }}
QToolButton#mode {{ border: none; border-bottom: 2px solid transparent; background: transparent; padding: 10px 18px;
  font-size: 13px; color: {MUTED}; border-radius: 0; }}
QToolButton#mode:checked {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; background: transparent; }}
QToolButton#mode:hover {{ color: {TEXT}; }}
QToolButton#flat {{ border: none; background: transparent; padding: 4px; }}
QToolButton#flat:hover {{ background: {RAISED}; }}
QToolButton#flat:checked {{ background: {BORDER}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {BG}; border: 1px solid {BORDER};
  padding: 4px 6px; border-radius: 2px; selection-background-color: {ACCENT}; selection-color: #101418; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {BORDER}; selection-background-color: {BORDER}; }}
QSlider::groove:horizontal {{ height: 2px; background: {BORDER}; }}
QSlider::sub-page:horizontal {{ background: #5d6f80; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 10px; height: 10px; margin: -5px 0; border-radius: 5px; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT}; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }} QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle {{ background: {BORDER}; border-radius: 2px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: {BG}; }} QSplitter::handle:horizontal {{ width: 3px; }} QSplitter::handle:vertical {{ height: 3px; }}
QListView, QTreeView, QTableView {{ background: {BG}; border: none; }}
QListView::item:selected, QTreeView::item:selected {{ background: #34404b; }}
QStatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 0 8px; }}
QProgressBar {{ background: {BG}; border: 1px solid {BORDER}; height: 8px; text-align: center; border-radius: 0; }}
QProgressBar::chunk {{ background: {ACCENT}; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid {MUTED}; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QGroupBox {{ border: 1px solid {BORDER}; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {MUTED}; }}
QMenu {{ background: {RAISED}; border: 1px solid {BORDER}; }} QMenu::item {{ padding: 5px 20px; }}
QMenu::item:selected {{ background: {BORDER}; }}
QLabel#h {{ color: {MUTED}; font-size: 11px; letter-spacing: 1px; }}
QLabel#banner {{ background: {WARN}; color: #1b1c1f; padding: 3px 10px; font-weight: 600; }}
"""

# icônes monochromes 24x24, trait 1.6
_SVG = {
 "scan": '<rect x="3" y="7" width="18" height="10" rx="1"/><path d="M6 12h12M3 17v2h18v-2"/>',
 "develop": '<circle cx="12" cy="12" r="8"/><path d="M12 4v16M4 12h8"/>',
 "library": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
 "export": '<path d="M12 3v12M7 8l5-5 5 5M4 15v5h16v-5"/>',
 "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
 "one": '<path d="M9 8l3-2v12"/><rect x="3" y="3" width="18" height="18" rx="1"/>',
 "crop": '<path d="M6 2v16h16M2 6h16v16"/>',
 "rot_l": '<path d="M4 9a8 8 0 1 1-1 5M4 4v5h5"/>',
 "rot_r": '<path d="M20 9a8 8 0 1 0 1 5M20 4v5h-5"/>',
 "flip_h": '<path d="M12 3v18M8 7L3 12l5 5V7zM16 7l5 5-5 5V7z"/>',
 "flip_v": '<path d="M3 12h18M7 8L12 3l5 5H7zM7 16l5 5 5-5H7z"/>',
 "neg": '<rect x="3" y="3" width="18" height="18" rx="1"/><path d="M12 3v18M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
 "split": '<rect x="3" y="4" width="18" height="16"/><path d="M12 4v16"/>',
 "side": '<rect x="3" y="5" width="8" height="14"/><rect x="13" y="5" width="8" height="14"/>',
 "clip": '<path d="M3 20L9 6l4 8 3-5 5 11z"/>',
 "pipette": '<path d="M14 4l6 6-3 1-8 8H5v-4l8-8zM13 7l4 4"/>',
 "star": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
 "flag": '<path d="M6 21V4M6 5h12l-2 4 2 4H6"/>',
 "undo": '<path d="M9 7L4 12l5 5M4 12h11a5 5 0 0 1 0 10h-2"/>',
 "redo": '<path d="M15 7l5 5-5 5M20 12H9a5 5 0 0 0 0 10h2"/>',
 "full": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
 "folder": '<path d="M3 6h7l2 2h9v11H3z"/>',
 "plus": '<path d="M12 5v14M5 12h14"/>',
 "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
 "hist": '<path d="M4 20V10M9 20V4M14 20v-8M19 20V7"/>',
 "eject": '<path d="M5 15l7-9 7 9zM5 19h14"/>',
 "check": '<path d="M5 12l5 5 9-10"/>',
 "refresh": '<path d="M20 12a8 8 0 1 1-3-6.2M20 4v5h-5"/>',
 "lock": '<rect x="5" y="11" width="14" height="9"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
}


def icon(name: str, color: str = TEXT, size: int = 18) -> QIcon:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
           f'{_SVG.get(name, "").replace("currentColor", color)}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    ic = QIcon()
    for s in (size, size * 2):
        pm = QPixmap(s, s); pm.fill(Qt.transparent)
        p = QPainter(pm); r.render(p); p.end()
        ic.addPixmap(pm)
    return ic


def apply(app):
    from PySide6.QtGui import QPalette
    f = QFont("Inter", 10); app.setFont(f)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in ((QPalette.Window, PANEL), (QPalette.WindowText, TEXT), (QPalette.Base, BG), (QPalette.AlternateBase, PANEL),
                      (QPalette.Text, TEXT), (QPalette.Button, RAISED), (QPalette.ButtonText, TEXT), (QPalette.ToolTipBase, RAISED),
                      (QPalette.ToolTipText, TEXT), (QPalette.Highlight, "#34404b"), (QPalette.HighlightedText, TEXT),
                      (QPalette.PlaceholderText, MUTED)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
