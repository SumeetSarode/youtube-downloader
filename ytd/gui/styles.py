"""Application stylesheet. Colours chosen for WCAG 2.2 AA contrast on white."""

from pathlib import Path

CHEVRON = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()

GREEN = "#1a7f37"  # white text on this = 5.1:1
GREEN_HOVER = "#156d2e"
TEXT = "#1f2328"
MUTED = "#57606a"  # 6.4:1 on white
BORDER = "#d0d7de"
SURFACE = "#f6f8fa"
DANGER = "#b42318"

STYLESHEET = f"""
QWidget {{ font-size: 14px; color: {TEXT}; background: white; }}
QMainWindow, QScrollArea, #list {{ background: {SURFACE}; }}
#header {{ background: white; border-bottom: 1px solid {BORDER}; }}
#logo {{ font-size: 22px; font-weight: 700; color: {GREEN}; }}
#tagline, #muted {{ color: {MUTED}; }}
#empty {{ color: {MUTED}; font-size: 15px; background: transparent; }}

QLineEdit, QComboBox {{
    border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 10px; background: white;
}}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({CHEVRON}); width: 12px; height: 8px; }}
QComboBox QAbstractItemView {{ border: 1px solid {BORDER}; selection-background-color: {GREEN}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus {{ border: 2px solid {GREEN}; padding: 7px 9px; }}

QPushButton {{
    border: 1px solid {BORDER}; border-radius: 6px; padding: 8px 14px; background: white;
}}
QPushButton:hover {{ background: {SURFACE}; }}
QPushButton:focus {{ border: 2px solid {GREEN}; padding: 7px 13px; }}
QPushButton#primary {{
    background: {GREEN}; color: white; border: none; font-weight: 600; padding: 9px 22px;
}}
QPushButton#primary:hover {{ background: {GREEN_HOVER}; }}
QPushButton#danger {{ color: {DANGER}; }}

#card {{ background: white; border: 1px solid {BORDER}; border-radius: 8px; }}
#card QLabel {{ background: transparent; }}
#cardTitle {{ font-weight: 600; }}
#thumb {{ background: {SURFACE}; border-radius: 4px; }}
#error {{ color: {DANGER}; }}

QProgressBar {{
    border: none; border-radius: 4px; background: {BORDER}; height: 8px; text-align: center;
}}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 4px; }}
"""
