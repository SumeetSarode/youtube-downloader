"""Application stylesheet. Colours chosen for WCAG 2.2 AA contrast on white."""

from pathlib import Path

CHEVRON = (Path(__file__).parent / "assets" / "chevron-down.svg").as_posix()
CHECK = (Path(__file__).parent / "assets" / "check.svg").as_posix()

GREEN = "#1a7f37"  # white text on this = 5.1:1
GREEN_HOVER = "#156d2e"
TEXT = "#1f2328"
MUTED = "#57606a"  # 6.4:1 on white
BORDER = "#d0d7de"
SURFACE = "#f6f8fa"
STRONG_BORDER = "#8c959f"  # 3.2:1 on white: enough to see a drop target's edge
DANGER = "#b42318"

STYLESHEET = f"""
QWidget {{ font-size: 14px; color: {TEXT}; background: white; }}
QMainWindow, QScrollArea, #list {{ background: {SURFACE}; }}
#header {{ background: white; border-bottom: 1px solid {BORDER}; }}
#logo {{ font-size: 22px; font-weight: 700; color: {GREEN}; padding: 0 14px 0 20px; }}
QTabWidget {{ background: white; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabBar {{ background: white; }}
QTabBar::tab {{
    padding: 12px 22px; margin-right: 4px; background: white; color: {MUTED};
    border: none; border-bottom: 3px solid transparent; font-weight: 600;
}}
QTabBar::tab:selected {{ color: {GREEN}; border-bottom: 3px solid {GREEN}; }}
QTabBar::tab:hover:!selected {{ color: {TEXT}; background: {SURFACE}; }}
#dropzone {{ border: 2px dashed {STRONG_BORDER}; border-radius: 10px; background: white; }}
#dropzone[dragging="true"] {{ border-color: {GREEN}; background: #f0faf3; }}
#dropzone QLabel {{ background: transparent; }}
#dropTitle {{ font-size: 16px; font-weight: 600; }}
#heading {{ font-size: 20px; font-weight: 700; }}
QListWidget {{ background: white; border: 1px solid {BORDER}; border-radius: 6px; }}
QListWidget::item {{ padding: 8px 6px; }}
QListWidget::item:selected {{ background: #dcf2e3; color: {TEXT}; }}
QListWidget::item:hover {{ background: {SURFACE}; }}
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
QPushButton:disabled {{ color: {MUTED}; background: {SURFACE}; }}
QPushButton#primary:disabled {{ color: {MUTED}; background: {BORDER}; }}
QPushButton#danger {{ color: {DANGER}; }}

#card {{ background: white; border: 1px solid {BORDER}; border-radius: 8px; }}
#card QLabel {{ background: transparent; }}
#cardTitle {{ font-weight: 600; }}
#card #thumb {{
    background: {SURFACE}; border-radius: 4px; color: {MUTED}; font-weight: 600;
}}
#error {{ color: {DANGER}; }}
QStatusBar {{ background: white; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QStatusBar QLabel {{ background: transparent; color: {MUTED}; }}
QCheckBox {{ background: transparent; spacing: 8px; }}
QCheckBox:disabled {{ color: {MUTED}; }}
QCheckBox::indicator, QListView::indicator {{
    width: 18px; height: 18px; border: 2px solid {MUTED}; border-radius: 4px; background: white;
}}
QCheckBox::indicator:checked, QListView::indicator:checked {{
    background: {GREEN}; border-color: {GREEN}; image: url({CHECK});
}}
QCheckBox::indicator:focus {{ border-color: {GREEN}; }}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; background: {SURFACE}; }}
QComboBox:disabled {{ color: {MUTED}; background: {SURFACE}; }}

QProgressBar {{
    border: none; border-radius: 4px; background: {BORDER}; height: 8px; text-align: center;
}}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 4px; }}
"""
