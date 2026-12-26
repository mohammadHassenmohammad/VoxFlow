"""Clean, restrained graphite visual theme inspired by Linear / Windows 11 native tools."""

from __future__ import annotations

PALETTE = {
    "bg_window": "#111214",
    "bg_sidebar": "#15171B",
    "bg_card": "#1A1D22",
    "bg_card_hover": "#21252C",
    "bg_input": "#121418",
    "border": "#2B3039",
    "border_subtle": "#23272F",
    "text_primary": "#F0F2F5",
    "text_secondary": "#959CA8",
    "text_muted": "#646B78",
    "accent": "#6E8FF5",
    "accent_hover": "#86A2F7",
    "accent_dim": "#1D2436",
    "success": "#4CC38A",
    "success_dim": "#14261E",
    "warning": "#E5A944",
    "warning_dim": "#2B2214",
    "danger": "#E55C5C",
    "danger_dim": "#2C1818",
    "recording": "#EF5B5B",
    "processing": "#7B9BF5",
}


APP_STYLESHEET = f"""
QWidget {{
    color: {PALETTE["text_primary"]};
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 13px;
    selection-background-color: {PALETTE["accent_dim"]};
    selection-color: {PALETTE["text_primary"]};
}}

QMainWindow, QDialog {{
    background-color: {PALETTE["bg_window"]};
}}

#Sidebar {{
    background-color: {PALETTE["bg_sidebar"]};
    border-right: 1px solid {PALETTE["border_subtle"]};
}}

#BrandTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {PALETTE["text_primary"]};
    letter-spacing: 0.2px;
}}

#BrandSubtitle {{
    font-size: 11px;
    font-weight: 500;
    color: {PALETTE["text_muted"]};
}}

QPushButton#NavButton {{
    background-color: transparent;
    border: none;
    border-left: 2px solid transparent;
    border-radius: 6px;
    padding: 8px 12px;
    text-align: left;
    color: {PALETTE["text_secondary"]};
    font-weight: 500;
    font-size: 13px;
}}

QPushButton#NavButton:hover {{
    background-color: rgba(255, 255, 255, 0.04);
    color: {PALETTE["text_primary"]};
}}

QPushButton#NavButton:checked {{
    background-color: rgba(255, 255, 255, 0.07);
    border-left: 2px solid {PALETTE["text_primary"]};
    color: {PALETTE["text_primary"]};
    font-weight: 600;
}}

QFrame#Card {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border_subtle"]};
    border-radius: 10px;
}}

QFrame#CardHighlight {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 10px;
}}

QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 600;
    color: {PALETTE["text_primary"]};
    letter-spacing: -0.2px;
}}

QLabel#PageSubtitle {{
    font-size: 13px;
    color: {PALETTE["text_secondary"]};
}}

QLabel#SectionTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {PALETTE["text_primary"]};
}}

QLabel#StatValue {{
    font-size: 18px;
    font-weight: 600;
    color: {PALETTE["text_primary"]};
}}

QLabel#StatLabel {{
    font-size: 11px;
    font-weight: 500;
    color: {PALETTE["text_muted"]};
}}

QLabel#MutedText {{
    color: {PALETTE["text_secondary"]};
    font-size: 12px;
}}

QLabel#Badge {{
    background-color: {PALETTE["bg_input"]};
    color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 6px;
    padding: 4px 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}}

QPushButton {{
    background-color: {PALETTE["bg_card_hover"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 7px;
    padding: 6px 13px;
    color: {PALETTE["text_primary"]};
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: #292E36;
    border-color: #383F4B;
}}

QPushButton:pressed {{
    background-color: {PALETTE["bg_card"]};
}}

QPushButton:disabled {{
    color: {PALETTE["text_muted"]};
    background-color: {PALETTE["bg_input"]};
    border-color: {PALETTE["border_subtle"]};
}}

QPushButton#PrimaryButton {{
    background-color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["text_primary"]};
    color: #111214;
    font-weight: 600;
    padding: 7px 15px;
}}

QPushButton#PrimaryButton:hover {{
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #2E323A;
    border-color: #2E323A;
    color: #777E8B;
}}

QPushButton#RecordButton {{
    background-color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["text_primary"]};
    color: #111214;
    font-weight: 600;
    padding: 8px 18px;
    border-radius: 7px;
}}

QPushButton#RecordButton:hover {{
    background-color: #FFFFFF;
}}

QPushButton#RecordButton[recording="true"] {{
    background-color: {PALETTE["danger_dim"]};
    border: 1px solid {PALETTE["recording"]};
    color: #FF8C8C;
}}

QPushButton#DangerButton {{
    background-color: transparent;
    border: 1px solid rgba(229, 92, 92, 0.35);
    color: #F08A8A;
}}

QPushButton#DangerButton:hover {{
    background-color: {PALETTE["danger_dim"]};
    border-color: {PALETTE["danger"]};
}}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
    background-color: {PALETTE["bg_input"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 7px;
    padding: 6px 10px;
    color: {PALETTE["text_primary"]};
}}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {PALETTE["accent"]};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    color: {PALETTE["text_primary"]};
    selection-background-color: #2B3039;
    selection-color: {PALETTE["text_primary"]};
    outline: 0;
}}

QCheckBox {{
    spacing: 8px;
    color: {PALETTE["text_primary"]};
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {PALETTE["border"]};
    background-color: {PALETTE["bg_input"]};
}}

QCheckBox::indicator:checked {{
    background-color: {PALETTE["text_primary"]};
    border-color: {PALETTE["text_primary"]};
}}

QTableWidget {{
    background-color: {PALETTE["bg_input"]};
    border: 1px solid {PALETTE["border_subtle"]};
    border-radius: 8px;
    gridline-color: {PALETTE["border_subtle"]};
    color: {PALETTE["text_primary"]};
}}

QTableWidget::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {PALETTE["border_subtle"]};
}}

QTableWidget::item:selected {{
    background-color: #252A33;
    color: {PALETTE["text_primary"]};
}}

QHeaderView::section {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text_secondary"]};
    border: none;
    border-bottom: 1px solid {PALETTE["border"]};
    padding: 7px 10px;
    font-weight: 500;
    font-size: 12px;
}}

QProgressBar {{
    background-color: {PALETTE["bg_input"]};
    border: 1px solid {PALETTE["border_subtle"]};
    border-radius: 5px;
    text-align: center;
    color: {PALETTE["text_primary"]};
    font-size: 11px;
    min-height: 16px;
}}

QProgressBar::chunk {{
    background-color: {PALETTE["accent"]};
    border-radius: 4px;
}}

QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 7px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: #303540;
    border-radius: 3px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: #424957;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QToolTip {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    color: {PALETTE["text_primary"]};
    padding: 5px 8px;
    border-radius: 6px;
}}
"""
