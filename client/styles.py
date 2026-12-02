"""Стили оформления (QSS) в тёмной морской теме."""

APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #091124;
    color: #E2E8F0;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 14px;
}

QFrame#Card {
    background-color: #131F3A;
    border: 1px solid #24365C;
    border-radius: 14px;
}

QFrame#HeaderBar {
    background-color: #0E1730;
    border-bottom: 1px solid #1F2E52;
}

QLabel#TitleLabel {
    font-size: 28px;
    font-weight: 800;
    color: #38BDF8;
    background: transparent;
}

QLabel#SubtitleLabel {
    font-size: 14px;
    color: #94A3B8;
    background: transparent;
}

QLabel#SectionTitle {
    font-size: 17px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#RoomCodeLabel {
    font-size: 40px;
    font-weight: 800;
    letter-spacing: 8px;
    color: #38BDF8;
    background-color: #0B1326;
    border: 2px dashed #38BDF8;
    border-radius: 12px;
    padding: 12px 24px;
}

QLabel#StatusBadge {
    font-size: 15px;
    font-weight: 700;
    padding: 9px 16px;
    border-radius: 10px;
    background-color: #1A2744;
    border: 1px solid #2B3F6B;
    color: #E2E8F0;
}

QPushButton {
    background-color: #1B355C;
    color: #F8FAFC;
    border: 1px solid #2B4E82;
    border-radius: 9px;
    padding: 8px 15px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #25487B;
    border-color: #38BDF8;
}

QPushButton:pressed {
    background-color: #142847;
}

QPushButton:disabled {
    background-color: #141E33;
    color: #64748B;
    border-color: #212D45;
}

QPushButton#PrimaryBtn {
    background-color: #0284C7;
    border-color: #38BDF8;
    color: #FFFFFF;
}

QPushButton#PrimaryBtn:hover {
    background-color: #0EA5E9;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #0369A1;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #1B355C;
    color: #64748B;
    border-color: #23304A;
}

QPushButton#SuccessBtn {
    background-color: #15803D;
    border-color: #22C55E;
    color: #FFFFFF;
}

QPushButton#SuccessBtn:hover {
    background-color: #16A34A;
}

QPushButton#SuccessBtn:disabled {
    background-color: #142B26;
    color: #64748B;
    border-color: #223A34;
}

QPushButton#DangerBtn {
    background-color: #991B1B;
    border-color: #EF4444;
    color: #FFFFFF;
}

QPushButton#DangerBtn:hover {
    background-color: #DC2626;
}

QPushButton[selected="true"] {
    background-color: #0284C7;
    border: 2px solid #7DD3FC;
    color: #FFFFFF;
}

QLineEdit, QComboBox {
    background-color: #0B1326;
    color: #F8FAFC;
    border: 1px solid #2E4066;
    border-radius: 8px;
    padding: 8px 12px;
    selection-background-color: #0284C7;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #38BDF8;
}

QLineEdit:disabled {
    background-color: #111A30;
    color: #64748B;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #0B1326;
    color: #F8FAFC;
    border: 1px solid #2E4066;
    selection-background-color: #0284C7;
}

QTextEdit, QListWidget {
    background-color: #0B1326;
    color: #CBD5E1;
    border: 1px solid #24365C;
    border-radius: 10px;
    padding: 8px;
}

QScrollBar:vertical {
    background: #0B1326;
    width: 9px;
    margin: 4px 2px 4px 0px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #2B4570;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #38BDF8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QCheckBox {
    spacing: 8px;
    background: transparent;
    color: #CBD5E1;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #3B5580;
    background-color: #0B1326;
}

QCheckBox::indicator:checked {
    background-color: #0284C7;
    border-color: #38BDF8;
}

QMessageBox {
    background-color: #131F3A;
}

QMessageBox QLabel {
    background: transparent;
    color: #E2E8F0;
}

QDialog {
    background-color: #091124;
    color: #E2E8F0;
}

QSlider::groove:horizontal {
    border: 1px solid #24365C;
    height: 7px;
    background: #0B1326;
    border-radius: 4px;
}

QSlider::sub-page:horizontal {
    background: #0284C7;
    border-radius: 4px;
}

QSlider::handle:horizontal {
    background: #38BDF8;
    border: 2px solid #0E1730;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 8px;
}

QSlider::handle:horizontal:hover {
    background: #7DD3FC;
}

QToolTip {
    background-color: #0B1326;
    color: #F8FAFC;
    border: 1px solid #38BDF8;
    padding: 5px 8px;
    border-radius: 6px;
}
"""
