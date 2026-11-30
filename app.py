"""
Logic Lab Studio PRO v3.0 — PyQt6 Aurora Glass Arayüzü
• Kayıpsız (Lossless FlateDecode) 300+ DPI Vektör-Netliğinde PDF Rapor Üretici
• 1..6 Bit (Maks. 64 Hücre) Etkileşimli Görsel Karnaugh Haritası (K-Map) & Pre-Lab Cebirsel Çözüm Motoru
• 1..12 Çoklu Çıkış Sentezi (7-Segment a..g, Tam Toplayıcı, Gray Kod vb.)
• Kapı Kısıtlamalı Sentez (AND, OR, NOT, NAND, NOR, XOR, XNOR + 2-Girişli 74xx Modu)
• Numaralı (1→2→3) SimulIDE Şema Çizici, Yakınlaştırma (Zoom/Pan) ve Föy SS Okuyucu (Ctrl+V)
"""

from __future__ import annotations

import ctypes
import html
import io
import json
import os
import sys
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from PIL import Image, ImageGrab
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from kmap_solver import KMapResult, solve_and_render_kmap
from logic_engine import (
    ALL_GATE_TYPES,
    MAX_OUTPUTS,
    SEQUENTIAL_TEMPLATES,
    SequentialStepResult,
    SynthesizedCircuit,
    build_circuit_from_netlist,
    build_sequential_latex_table,
    build_sequential_prelab_report,
    build_student_wiring_guide,
    build_truth_table_latex,
    evaluate_equations_to_table,
    format_circuit_as_netlist_text,
    generate_characteristic_test_steps,
    generate_default_sequential_steps,
    is_netlist_text,
    parse_netlist_text,
    simulate_sequential_timeline,
    synthesize_from_truth_table,
)
from pdf_exporter import render_prelab_summary_pages, save_lossless_highres_pdf
from schematic_renderer import (
    LED_PALETTES,
    RenderOptions,
    create_contact_sheet,
    export_simulide_sim1,
    render_circuit_state,
)
from vision_ocr import detect_default_api_key, extract_logic_from_image

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"

# Yüksek çözünürlüklü PDF ve PNG dışa aktarma çarpanı (300+ DPI keskinlik!)
HI_DPI_EXPORT_SCALE = 2.6

# Hazır 4-Bit BCD -> 7-Segment Gösterge Doğruluk Tablosu (0..9 rakamlar, 10..15 = 'X' Don't Care)
BCD_7SEG_PATTERNS: Dict[str, List[str]] = {
    "a": ["1", "0", "1", "1", "0", "1", "1", "1", "1", "1", "X", "X", "X", "X", "X", "X"],
    "b": ["1", "1", "1", "1", "1", "0", "0", "1", "1", "1", "X", "X", "X", "X", "X", "X"],
    "c": ["1", "1", "0", "1", "1", "1", "1", "1", "1", "1", "X", "X", "X", "X", "X", "X"],
    "d": ["1", "0", "1", "1", "0", "1", "1", "0", "1", "1", "X", "X", "X", "X", "X", "X"],
    "e": ["1", "0", "1", "0", "0", "0", "1", "0", "1", "0", "X", "X", "X", "X", "X", "X"],
    "f": ["1", "0", "0", "0", "1", "1", "1", "0", "1", "1", "X", "X", "X", "X", "X", "X"],
    "g": ["0", "0", "1", "1", "1", "1", "1", "0", "1", "1", "X", "X", "X", "X", "X", "X"],
}


def pil_to_qimage(pil_img: Image.Image) -> QImage:
    rgb = pil_img.convert("RGBA")
    data = rgb.tobytes("raw", "RGBA")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()


def pil_to_qpixmap(pil_img: Image.Image) -> QPixmap:
    return QPixmap.fromImage(pil_to_qimage(pil_img))


def make_app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, QColor("#6366f1"))
    grad.setColorAt(0.55, QColor("#3b82f6"))
    grad.setColorAt(1.0, QColor("#06b6d4"))
    p.setBrush(grad)
    p.setPen(QPen(QColor(255, 255, 255, 70), 2))
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)

    # Küçük NAND kapısı sembolü
    p.setPen(QPen(Qt.GlobalColor.white, 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(18, 20)
    path.lineTo(31, 20)
    path.arcTo(19, 20, 24, 24, 90, -180)
    path.lineTo(18, 44)
    path.closeSubpath()
    p.drawPath(path)
    p.drawEllipse(QPointF(47.5, 32.0), 3.2, 3.2)
    p.drawLine(11, 26, 18, 26)
    p.drawLine(11, 38, 18, 38)
    p.drawLine(51, 32, 56, 32)
    p.end()
    return QIcon(pm)


# ==============================================================================
# ÖZEL AURORA GLASS BİLEŞENLERİ (MODERN TOGGLE SWITCH, PILL CHIP, ZOOM CANVAS)
# ==============================================================================

class AuroraCentralWidget(QWidget):
    """Arka planda zarif uzay mavisi + mor/camgöbeği ambiyans ışığı (Aurora Glow) çizen ana zemin."""

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#060913"))
        bg.setColorAt(0.5, QColor("#0a1020"))
        bg.setColorAt(1.0, QColor("#070d19"))
        p.fillRect(self.rect(), bg)

        # Sol-üst İndigo Aurora Işığı
        g1 = QRadialGradient(QPointF(w * 0.14, h * 0.08), max(w, h) * 0.45)
        g1.setColorAt(0.0, QColor(99, 102, 241, 42))
        g1.setColorAt(1.0, QColor(99, 102, 241, 0))
        p.fillRect(self.rect(), g1)

        # Sağ-alt Camgöbeği/Zümrüt Aurora Işığı
        g2 = QRadialGradient(QPointF(w * 0.88, h * 0.90), max(w, h) * 0.48)
        g2.setColorAt(0.0, QColor(6, 182, 212, 34))
        g2.setColorAt(1.0, QColor(6, 182, 212, 0))
        p.fillRect(self.rect(), g2)
        p.end()


class ModernToggleSwitch(QWidget):
    """iOS / macOS tarzı yumuşak yuvarlak anahtar (eski kutu checkbox yerine!)."""

    toggled = pyqtSignal(bool)

    def __init__(self, text: str, checked: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._text = text
        self._hovered = False
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(28)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool, emit_signal: bool = False) -> None:
        if self._checked != bool(val):
            self._checked = bool(val)
            self.update()
            if emit_signal:
                self.toggled.emit(self._checked)

    def enterEvent(self, _e) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        sw_w, sw_h = 38.0, 20.0
        sy = (self.height() - sw_h) / 2.0
        track_rect = QRectF(2.0, sy, sw_w, sw_h)

        if self._checked:
            grad = QLinearGradient(2, sy, 2 + sw_w, sy)
            grad.setColorAt(0.0, QColor("#6366f1"))
            grad.setColorAt(1.0, QColor("#06b6d4"))
            p.setBrush(grad)
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(QColor("#26344d" if self._hovered else "#1b263b"))
            p.setPen(QPen(QColor("#334666"), 1.0))

        p.drawRoundedRect(track_rect, sw_h / 2.0, sw_h / 2.0)

        knob_r = 7.5
        kx = (2.0 + sw_w - knob_r - 3.0) if self._checked else (2.0 + knob_r + 3.0)
        ky = sy + sw_h / 2.0
        p.setBrush(QColor("#ffffff"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(kx, ky), knob_r, knob_r)

        p.setPen(QColor("#f1f5f9" if (self._checked or self._hovered) else "#cbd5e1"))
        f = QFont("Segoe UI", 9)
        if self._checked:
            f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(
            QRectF(sw_w + 11, 0, self.width() - sw_w - 12, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._text,
        )
        p.end()


class GatePillButton(QPushButton):
    """Lojik kapı seçimi için parlayan modern kapsül buton."""

    def __init__(self, gate_name: str, checked: bool = False) -> None:
        super().__init__(gate_name)
        self.gate_name = gate_name
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(32)
        self._refresh_label()
        self.toggled.connect(lambda _: self._refresh_label())

    def _refresh_label(self) -> None:
        self.setText(f"✓ {self.gate_name}" if self.isChecked() else self.gate_name)
        self.setProperty("gateOn", "true" if self.isChecked() else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class InteractiveCanvasWidget(QWidget):
    """
    Fare tekerleği ile yakınlaştırma (Zoom), sürükleyerek kaydırma (Pan) ve
    piksel-hassasiyetli sol/sağ tıklama destekleyen pürüzsüz görsel tuvali.
    """

    leftClickedLogical = pyqtSignal(float, float)
    rightClickedLogical = pyqtSignal(float, float)

    def __init__(self, placeholder: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pil_img: Optional[Image.Image] = None
        self._pixmap: Optional[QPixmap] = None
        self._zoom: float = 1.0  # 1.0 = Pencereye tam sığdır (Fit)
        self._pan = QPointF(0.0, 0.0)
        self._dragging = False
        self._drag_start = QPointF(0.0, 0.0)
        self._moved_dist = 0.0
        self._placeholder = placeholder
        self._draw_rect = QRectF(0, 0, 1, 1)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_pil_image(self, img: Optional[Image.Image], reset_view: bool = False) -> None:
        self._pil_img = img
        self._pixmap = pil_to_qpixmap(img) if img is not None else None
        if reset_view:
            self._zoom = 1.0
            self._pan = QPointF(0.0, 0.0)
        self.update()

    def zoom_by(self, factor: float) -> None:
        self._zoom = max(0.5, min(4.0, self._zoom * factor))
        if abs(self._zoom - 1.0) < 0.05:
            self._pan = QPointF(0.0, 0.0)
        self.update()

    def reset_zoom(self) -> None:
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self.update()

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_by(1.15)
        elif delta < 0:
            self.zoom_by(1.0 / 1.15)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._dragging = True
            self._drag_start = event.position()
            self._moved_dist = 0.0
        elif event.button() == Qt.MouseButton.RightButton:
            lx, ly = self._to_logical(event.position())
            if lx is not None:
                self.rightClickedLogical.emit(lx, ly)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            delta = event.position() - self._drag_start
            self._moved_dist += abs(delta.x()) + abs(delta.y())
            if self._zoom > 1.02 or event.buttons() & Qt.MouseButton.MiddleButton:
                self._pan += delta
                self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
                self.update()
            self._drag_start = event.position()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if self._moved_dist < 6.0:
                lx, ly = self._to_logical(event.position())
                if lx is not None:
                    self.leftClickedLogical.emit(lx, ly)
        elif event.button() == Qt.MouseButton.MiddleButton:
            self._dragging = False
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def _to_logical(self, pos: QPointF) -> Tuple[Optional[float], Optional[float]]:
        if self._pixmap is None or self._draw_rect.width() <= 1:
            return None, None
        if not self._draw_rect.contains(pos):
            return None, None
        rx = (pos.x() - self._draw_rect.left()) / self._draw_rect.width()
        ry = (pos.y() - self._draw_rect.top()) / self._draw_rect.height()
        return rx * self._pixmap.width(), ry * self._pixmap.height()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )

        # Yuvarlatılmış koyu stüdyo tuval çerçevesi
        r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        clip = QPainterPath()
        clip.addRoundedRect(r, 14.0, 14.0)
        p.setClipPath(clip)

        bg = QLinearGradient(0, 0, 0, self.height())
        bg.setColorAt(0.0, QColor("#0b1222"))
        bg.setColorAt(1.0, QColor("#080e1b"))
        p.fillRect(r, bg)

        if self._pixmap is not None and not self._pixmap.isNull():
            pad = 16.0
            aw = max(40.0, self.width() - 2 * pad)
            ah = max(40.0, self.height() - 2 * pad)
            iw, ih = float(self._pixmap.width()), float(self._pixmap.height())
            fit_scale = min(aw / iw, ah / ih)
            eff_scale = fit_scale * self._zoom
            dw, dh = iw * eff_scale, ih * eff_scale
            dx = (self.width() - dw) / 2.0 + self._pan.x()
            dy = (self.height() - dh) / 2.0 + self._pan.y()
            self._draw_rect = QRectF(dx, dy, dw, dh)

            # Görselin arkasına hafif yumuşak gölge
            shadow_r = QRectF(dx - 3, dy + 4, dw + 6, dh + 6)
            p.setBrush(QColor(0, 0, 0, 95))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(shadow_r, 10.0, 10.0)

            img_clip = QPainterPath()
            img_clip.addRoundedRect(self._draw_rect, 8.0, 8.0)
            p.save()
            p.setClipPath(img_clip)
            p.drawPixmap(self._draw_rect, self._pixmap, QRectF(0, 0, iw, ih))
            p.restore()

            # Yakınlaştırma göstergesi (sağ üst köşede şık yarı-saydam kapsül)
            if abs(self._zoom - 1.0) > 0.03:
                z_txt = f"🔍 %{int(round(self._zoom * 100))}"
                z_box = QRectF(self.width() - 88, 12, 76, 24)
                p.setBrush(QColor(15, 23, 42, 210))
                p.setPen(QPen(QColor(99, 102, 241, 160), 1))
                p.drawRoundedRect(z_box, 12, 12)
                p.setPen(QColor("#e2e8f0"))
                p.setFont(QFont("Segoe UI Semibold", 8))
                p.drawText(z_box, Qt.AlignmentFlag.AlignCenter, z_txt)
        else:
            p.setPen(QColor("#64748b"))
            p.setFont(QFont("Segoe UI", 11))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._placeholder)

        p.setClipping(False)
        p.setPen(QPen(QColor(148, 163, 184, 38), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14.0, 14.0)
        p.end()


# ==============================================================================
# GLOBAL AURORA GLASS QSS STİL ŞABLONU
# ==============================================================================

STUDIO_QSS = """
QMainWindow {
    background-color: #060913;
    color: #f8fafc;
    font-family: 'Segoe UI';
}
QFrame#TopHeaderCard {
    background-color: rgba(15, 23, 42, 225);
    border: 1px solid rgba(148, 163, 184, 42);
    border-radius: 16px;
}
QFrame#GlassPanel {
    background-color: rgba(15, 23, 42, 215);
    border: 1px solid rgba(148, 163, 184, 38);
    border-radius: 16px;
}
QFrame#SubGlassCard {
    background-color: rgba(22, 33, 58, 190);
    border: 1px solid rgba(99, 102, 241, 45);
    border-radius: 12px;
}
QFrame#SegmentedBar {
    background-color: rgba(9, 14, 26, 230);
    border: 1px solid rgba(148, 163, 184, 38);
    border-radius: 13px;
}
QLabel {
    color: #f1f5f9;
    background: transparent;
}
QLineEdit, QPlainTextEdit {
    background-color: rgba(8, 13, 25, 235);
    color: #f8fafc;
    border: 1px solid rgba(148, 163, 184, 48);
    border-radius: 9px;
    padding: 5px 9px;
    selection-background-color: #6366f1;
}
QLineEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #6366f1;
    background-color: rgba(11, 18, 35, 250);
}
QComboBox {
    background-color: rgba(8, 13, 25, 235);
    color: #f8fafc;
    border: 1px solid rgba(148, 163, 184, 48);
    border-radius: 9px;
    padding: 5px 10px;
    font-size: 9pt;
    font-weight: 600;
}
QComboBox:hover {
    border: 1px solid #6366f1;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #0f172a;
    color: #f8fafc;
    border: 1px solid #334155;
    selection-background-color: #4f46e5;
    selection-color: #ffffff;
    outline: 0;
    padding: 4px;
}
/* Birincil Gradyan Butonlar */
QPushButton#BtnViolet {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #6366f1);
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 9pt;
}
QPushButton#BtnViolet:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9d71f9, stop:1 #7577f5);
}
QPushButton#BtnBlue {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3b82f6, stop:1 #0284c7);
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 9pt;
}
QPushButton#BtnBlue:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #60a5fa, stop:1 #0ea5e9);
}
QPushButton#BtnEmerald {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #10b981, stop:1 #059669);
    color: #ffffff;
    border: none;
    border-radius: 11px;
    padding: 9px 16px;
    font-weight: 700;
    font-size: 9.5pt;
}
QPushButton#BtnEmerald:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #34d399, stop:1 #10b981);
}
QPushButton#BtnEmerald:disabled {
    background: #1e293b;
    color: #64748b;
}
QPushButton#BtnGhost {
    background-color: rgba(30, 41, 59, 195);
    color: #e2e8f0;
    border: 1px solid rgba(148, 163, 184, 38);
    border-radius: 8px;
    padding: 4px 7px;
    font-weight: 600;
    font-size: 8.2pt;
}
QPushButton#BtnGhost:hover {
    background-color: rgba(59, 130, 246, 170);
    border: 1px solid #60a5fa;
    color: #ffffff;
}
/* Kapı Seçim Kapsülleri */
QPushButton[gateOn="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4f46e5, stop:1 #0284c7);
    color: #ffffff;
    border: 1px solid #60a5fa;
    border-radius: 9px;
    font-weight: 700;
    font-size: 8.5pt;
}
QPushButton[gateOn="false"] {
    background-color: rgba(15, 23, 42, 200);
    color: #94a3b8;
    border: 1px solid rgba(148, 163, 184, 35);
    border-radius: 9px;
    font-weight: 600;
    font-size: 8.5pt;
}
QPushButton[gateOn="false"]:hover {
    background-color: rgba(30, 41, 59, 240);
    color: #f1f5f9;
}
/* Sekme Kapsülleri */
QPushButton[segActive="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #3b82f6);
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 700;
    font-size: 9.5pt;
}
QPushButton[segActive="false"] {
    background: transparent;
    color: #94a3b8;
    border: none;
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 9.5pt;
}
QPushButton[segActive="false"]:hover {
    background-color: rgba(30, 41, 59, 160);
    color: #f1f5f9;
}
/* Modern Doğruluk Tablosu */
QTableWidget {
    background-color: rgba(8, 13, 25, 235);
    alternate-background-color: rgba(15, 23, 42, 220);
    color: #e2e8f0;
    gridline-color: rgba(148, 163, 184, 24);
    border: 1px solid rgba(148, 163, 184, 38);
    border-radius: 12px;
    selection-background-color: rgba(79, 70, 229, 185);
    selection-color: #ffffff;
    font-family: 'Consolas';
    font-size: 10pt;
}
QHeaderView::section {
    background-color: #131e35;
    color: #93c5fd;
    border: none;
    border-bottom: 1px solid rgba(99, 102, 241, 90);
    border-right: 1px solid rgba(148, 163, 184, 22);
    padding: 6px 4px;
    font-family: 'Segoe UI Semibold';
    font-size: 8.5pt;
}
QTextBrowser {
    background-color: rgba(8, 13, 25, 235);
    color: #e2e8f0;
    border: 1px solid rgba(148, 163, 184, 38);
    border-radius: 12px;
    padding: 8px;
}
QScrollArea {
    background: transparent;
    border: none;
}
QSplitter::handle {
    background-color: rgba(148, 163, 184, 18);
    width: 5px;
    margin: 6px 1px;
    border-radius: 2px;
}
QSplitter::handle:hover {
    background-color: rgba(99, 102, 241, 140);
}
/* İnce Modern Kaydırma Çubukları */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: rgba(148, 163, 184, 75);
    min-height: 28px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(99, 102, 241, 180);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: rgba(148, 163, 184, 75);
    min-width: 28px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(99, 102, 241, 180);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
"""


# ==============================================================================
# PRE-LAB VE KURULUM REHBERİ İÇİN ZENGİN RENKLİ HTML BİÇİMLENDİRİCİ
# ==============================================================================

def _format_rich_report_html(raw_text: str, accent_hex: str = "#6366f1") -> str:
    body_lines: List[str] = []
    for ln in raw_text.splitlines():
        esc = html.escape(ln)
        s = ln.strip()
        if s.startswith("==="):
            continue
        if "PRE-LAB KARNAUGH" in s or "ÖĞRENCİ ADIM ADIM" in s or "HAZIR LaTeX" in s:
            body_lines.append(
                f"<div style='background:rgba(99,102,241,0.18); border-left:4px solid {accent_hex}; "
                f"padding:8px 12px; margin:8px 0 6px 0; border-radius:6px; font-family:Segoe UI Semibold; "
                f"font-size:10pt; color:#f8fafc;'>{esc}</div>"
            )
        elif s.startswith(("\\begin", "\\end", "\\hline", "\\caption", "\\label")):
            body_lines.append(
                f"<div style='color:#c084fc; font-weight:bold; white-space:pre-wrap;'>{esc}</div>"
            )
        elif s.startswith(("1)", "2)", "3)", "4)", "5)", "6)")):
            body_lines.append(
                f"<div style='margin-top:8px; font-family:Segoe UI Semibold; font-size:9.5pt; color:#93c5fd;'>{esc}</div>"
            )
        elif s.startswith("★"):
            body_lines.append(
                f"<div style='background:rgba(16,185,129,0.13); border:1px solid rgba(16,185,129,0.35); "
                f"padding:5px 10px; margin:4px 0; border-radius:6px; color:#6ee7b7; font-weight:bold;'>{esc}</div>"
            )
        elif s.startswith("●"):
            body_lines.append(
                f"<div style='margin-top:6px; color:#fcd34d; font-weight:bold;'>{esc}</div>"
            )
        elif s.startswith("[") and "NOLU KAPI" in s:
            body_lines.append(
                f"<div style='margin-top:6px; color:#38bdf8; font-weight:bold;'>{esc}</div>"
            )
        elif not s:
            body_lines.append("<div style='height:5px;'></div>")
        else:
            body_lines.append(f"<div style='color:#cbd5e1; white-space:pre-wrap;'>{esc}</div>")

    return (
        "<div style='font-family:Consolas, Segoe UI; font-size:9.5pt; line-height:1.42;'>"
        + "".join(body_lines)
        + "</div>"
    )


# ==============================================================================
# ANA PENCERE (LOGIC LAB STUDIO PRO v3.0)
# ==============================================================================

class LogicLabStudioWindow(QMainWindow):
    ocrFinished = pyqtSignal(object, object)
    exportFinished = pyqtSignal(bool, str, int)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Logic Lab Studio PRO — 6-Bit K-Map Çözücü, Çoklu Çıkış Sentezi & 300-DPI Rapor Üretici")
        self.setWindowIcon(make_app_icon())
        self.resize(1540, 920)
        self.setMinimumSize(1200, 740)

        self.cfg = self._load_config()

        # Durum değişkenleri (Varsayılan: 4 girişli klasik Pre-Lab örneği)
        self.input_names: List[str] = ["A", "B", "C", "D"]
        self.input_modes: Dict[str, str] = {v: "switch" for v in self.input_names}
        self.output_names: List[str] = ["F"]
        self.table_outputs: Dict[str, List[str]] = {
            "F": ["1", "1", "1", "0", "0", "1", "0", "1", "1", "0", "1", "0", "0", "1", "0", "X"]
        }
        self.selected_rows: Set[int] = set(range(16))
        self.current_row: int = 5
        self.circuit: Optional[SynthesizedCircuit] = None

        # Ardışıl (Flip-Flop / Latch / Geri Beslemeli Kapı Şeması) durum belleği
        self.is_sequential_mode: bool = False
        self.seq_steps: List[Tuple[Dict[str, int], str]] = []
        self.seq_results: List[SequentialStepResult] = []
        self.live_seq_override: bool = False
        self.live_seq_bits: Dict[str, int] = {}
        self.live_seq_signals: Dict[str, int] = {}

        self.active_tab: str = "schematic"
        self.active_kmap_output: str = "F"
        self.kmap_results: Dict[str, KMapResult] = {}

        self.current_pil_image: Optional[Image.Image] = None
        self.current_hitboxes: Dict[str, Tuple[int, int, int, int]] = {}
        self.kmap_pil_image: Optional[Image.Image] = None
        self.kmap_cell_hitboxes: Dict[int, Tuple[int, int, int, int]] = {}

        self._updating_table = False
        self._raw_prelab_text = ""
        self._raw_guide_text = ""

        self._autoplay_timer = QTimer(self)
        self._autoplay_timer.setInterval(750)
        self._autoplay_timer.timeout.connect(lambda: self._step_state(1))
        self._push_release_timers: Dict[str, Tuple[QTimer, int]] = {}

        self.ocrFinished.connect(self._apply_ocr_result)
        self.exportFinished.connect(self._on_export_finished)

        self._build_ui()
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=True)

        # Kısayol: Pencerenin herhangi bir yerinde Ctrl+V ile SS okuma
        self._paste_shortcut = QShortcut(QKeySequence("Ctrl+V"), self)
        self._paste_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._paste_shortcut.activated.connect(self._smart_ctrl_v)

        self._apply_win11_dark_titlebar()

    def _apply_win11_dark_titlebar(self) -> None:
        if os.name != "nt":
            return
        try:
            hwnd = int(self.winId())
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    def _load_config(self) -> dict:
        defaults = {
            "gemini_api_key": detect_default_api_key(),
            "last_export_dir": str(Path.home() / "Desktop"),
        }
        if CONFIG_PATH.is_file():
            try:
                loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    defaults.update(loaded)
                    if not defaults.get("gemini_api_key"):
                        defaults["gemini_api_key"] = detect_default_api_key()
            except Exception:
                pass
        return defaults

    def _save_config(self) -> None:
        try:
            self.cfg["gemini_api_key"] = self.api_key_edit.text().strip()
            CONFIG_PATH.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _set_status(self, text: str, color: str = "#10b981") -> None:
        self.status_badge.setText(text)
        self.status_badge.setStyleSheet(
            f"background-color: rgba(15,23,42,200); color: {color}; "
            f"border: 1px solid {color}; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 8.5pt;"
        )
        self.status_badge.setVisible(bool(text))

    # ==========================================================================
    # AURORA GLASS ARAYÜZ İNŞASI
    # ==========================================================================

    def _build_ui(self) -> None:
        central = AuroraCentralWidget()
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(14, 12, 14, 12)
        root_lay.setSpacing(10)

        # --- ÜST KOMUT & FÖY OKUMA BARI ---
        top_card = QFrame()
        top_card.setObjectName("TopHeaderCard")
        top_lay = QHBoxLayout(top_card)
        top_lay.setContentsMargins(16, 10, 16, 10)
        top_lay.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(make_app_icon().pixmap(40, 40))
        top_lay.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        t_row = QHBoxLayout()
        t_row.setSpacing(8)
        lbl_main = QLabel("Logic Lab Studio")
        lbl_main.setStyleSheet("font-size: 15pt; font-weight: 700; color: #f8fafc;")
        t_row.addWidget(lbl_main)

        pro_pill = QLabel("PRO 3.0")
        pro_pill.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #6366f1,stop:1 #06b6d4); "
            "color: white; font-size: 8pt; font-weight: 700; padding: 2px 8px; border-radius: 8px;"
        )
        t_row.addWidget(pro_pill)
        t_row.addStretch()
        title_box.addLayout(t_row)

        lbl_sub = QLabel(
            "6-Bit Karnaugh Çözücü & Pre-Lab Motoru  •  12 Çıkışlı Kapı Sentezi  •  300-DPI Kayıpsız PDF & SimulIDE Üretici"
        )
        lbl_sub.setStyleSheet("font-size: 8.8pt; color: #94a3b8;")
        title_box.addWidget(lbl_sub)
        top_lay.addLayout(title_box, 1)

        self.status_badge = QLabel("")
        self.status_badge.setVisible(False)
        top_lay.addWidget(self.status_badge)

        btn_paste = QPushButton("📋 Panodan SS Yapıştır (Ctrl+V)")
        btn_paste.setObjectName("BtnViolet")
        btn_paste.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_paste.clicked.connect(self.paste_screenshot_from_clipboard)
        top_lay.addWidget(btn_paste)

        btn_open_img = QPushButton("📂 Föy Görseli Seç...")
        btn_open_img.setObjectName("BtnBlue")
        btn_open_img.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_open_img.clicked.connect(self.upload_screenshot_file)
        top_lay.addWidget(btn_open_img)

        key_lbl = QLabel("SS Okuma Key (Opsiyonel):")
        key_lbl.setStyleSheet("color: #94a3b8; font-size: 8.2pt;")
        top_lay.addWidget(key_lbl)

        self.api_key_edit = QLineEdit(self.cfg.get("gemini_api_key", ""))
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Sadece fotoğraftan okumak için")
        self.api_key_edit.setToolTip("Uygulamanın tüm özellikleri API anahtarı olmadan çalışır. Sadece Ctrl+V ile ekran görüntüsünden tablo okumak istersen gerekir.")
        self.api_key_edit.setFixedWidth(165)
        top_lay.addWidget(self.api_key_edit)

        root_lay.addWidget(top_card)

        # --- ESNEK 3 SÜTUNLU SPLITTER (SOL KONTROLLER | ORTA TABLO | SAĞ STÜDYO) ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_middle_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([465, 345, 730])

        root_lay.addWidget(splitter, 1)

    def _make_section_title(self, num: str, title: str) -> QHBoxLayout:
        lay = QHBoxLayout()
        lay.setSpacing(7)
        badge = QLabel(num)
        badge.setFixedSize(20, 20)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366f1,stop:1 #3b82f6); "
            "color: white; font-size: 8.5pt; font-weight: 700; border-radius: 6px;"
        )
        lay.addWidget(badge)
        lbl = QLabel(title)
        lbl.setStyleSheet("font-size: 9.8pt; font-weight: 700; color: #f8fafc;")
        lay.addWidget(lbl)
        lay.addStretch()
        return lay

    def _build_left_panel(self) -> QFrame:
        outer = QFrame()
        outer.setObjectName("GlassPanel")
        outer.setMinimumWidth(420)
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(4, 4, 4, 4)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        host = QWidget()
        host.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # 1. Giriş / Çoklu Çıkış Yapısı
        lay.addLayout(self._make_section_title("1", "Giriş (1–6 Bit) & Çoklu Çıkış (1–12)"))

        combo_row = QHBoxLayout()
        combo_row.setSpacing(6)
        self.num_vars_combo = QComboBox()
        self.num_vars_combo.addItems([
            "1 Bit (2 Durum)",
            "2 Bit (4 Durum)",
            "3 Bit (8 Durum)",
            "4 Bit (16 Durum)",
            "5 Bit (32 Durum)",
            "6 Bit (64 Durum)",
        ])
        self.num_vars_combo.setCurrentIndex(3)
        self.num_vars_combo.currentIndexChanged.connect(self._on_num_vars_changed)
        combo_row.addWidget(self.num_vars_combo, 1)

        self.num_outs_combo = QComboBox()
        self.num_outs_combo.addItems([f"{k} Çıkış" for k in range(1, MAX_OUTPUTS + 1)])
        self.num_outs_combo.setCurrentIndex(0)
        self.num_outs_combo.currentIndexChanged.connect(self._on_num_outs_changed)
        combo_row.addWidget(self.num_outs_combo, 1)
        lay.addLayout(combo_row)

        io_grid = QGridLayout()
        io_grid.setHorizontalSpacing(6)
        io_grid.setVerticalSpacing(5)
        lbl_in = QLabel("Girişler:")
        lbl_in.setStyleSheet("color:#94a3b8; font-size:8.5pt;")
        self.in_names_edit = QLineEdit("A, B, C, D")
        self.in_names_edit.setFont(QFont("Consolas", 9))

        lbl_out = QLabel("Çıkışlar:")
        lbl_out.setStyleSheet("color:#94a3b8; font-size:8.5pt;")
        self.out_names_edit = QLineEdit("F")
        self.out_names_edit.setFont(QFont("Consolas", 9))

        btn_apply_io = QPushButton("Uygula")
        btn_apply_io.setObjectName("BtnViolet")
        btn_apply_io.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_apply_io.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        btn_apply_io.clicked.connect(self._apply_io_names)

        io_grid.addWidget(lbl_in, 0, 0)
        io_grid.addWidget(self.in_names_edit, 0, 1)
        io_grid.addWidget(lbl_out, 1, 0)
        io_grid.addWidget(self.out_names_edit, 1, 1)
        io_grid.addWidget(btn_apply_io, 0, 2, 2, 1)
        lay.addLayout(io_grid)

        # Hızlı Kombinasyonel Şablon Kapsülleri
        tpl_row = QHBoxLayout()
        tpl_row.setSpacing(4)
        for lbl, mode in [
            ("1 Çıkış", "single"),
            ("Toplayıcı", "adder"),
            ("4-Bit Gray", "quad"),
            ("7-Segment (a..g)", "7seg"),
        ]:
            b = QPushButton(lbl)
            b.setObjectName("BtnGhost")
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.clicked.connect(lambda _=False, m=mode: self._apply_quick_template(m))
            tpl_row.addWidget(b)
        lay.addLayout(tpl_row)

        # Hızlı Ardışıl (Flip-Flop & Latch) Şablon Kapsülleri!
        seq_lbl = QLabel("🔁 Hazır Flip-Flop & Latch Devreleri (veya Ctrl+V ile Şema SS Yapıştır):")
        seq_lbl.setStyleSheet("color:#a5b4fc; font-size:8pt; font-weight:600;")
        lay.addWidget(seq_lbl)

        seq_tpl_row = QHBoxLayout()
        seq_tpl_row.setSpacing(4)
        for s_lbl, s_key in [
            ("JK Master-Slave", "jk_ms_pr_cr"),
            ("SR NOR", "sr_nor_latch"),
            ("D Latch", "d_latch"),
            ("D FF", "d_ms_ff"),
            ("T FF", "t_ff"),
        ]:
            sb = QPushButton(s_lbl)
            sb.setObjectName("BtnGhost")
            sb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            sb.clicked.connect(lambda _=False, k=s_key: self._apply_sequential_template(k))
            seq_tpl_row.addWidget(sb)
        lay.addLayout(seq_tpl_row)

        # 2. Denklem, Minterm veya Kapı Netlist Editörü
        lay.addLayout(self._make_section_title("2", "Boolean Denklemi, Minterm veya Kapı Netlisti"))
        hint_eq = QLabel("Örn: F = m(1,3,7)+d(2)  veya  Flip-Flop: G1 = NAND(Q', J, CLK) @0")
        hint_eq.setWordWrap(True)
        hint_eq.setStyleSheet("color:#94a3b8; font-size:8pt;")
        lay.addWidget(hint_eq)

        self.eq_edit = QPlainTextEdit()
        self.eq_edit.setFont(QFont("Consolas", 9))
        self.eq_edit.setFixedHeight(86)
        lay.addWidget(self.eq_edit)

        btn_synth_eq = QPushButton("⚡ Denklem / Netlist'ten Tablo ve Devre Üret")
        btn_synth_eq.setObjectName("BtnBlue")
        btn_synth_eq.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_synth_eq.clicked.connect(self.apply_equation_input)
        lay.addWidget(btn_synth_eq)

        # 3. İzin Verilen Kapılar (Parlayan Kapsül Butonlar!)
        lay.addLayout(self._make_section_title("3", "Kullanılacak Lojik Kapılar (Sen Seç)"))

        gate_card = QFrame()
        gate_card.setObjectName("SubGlassCard")
        g_lay = QVBoxLayout(gate_card)
        g_lay.setContentsMargins(10, 9, 10, 9)
        g_lay.setSpacing(7)

        g_grid = QGridLayout()
        g_grid.setSpacing(6)
        self.gate_buttons: Dict[str, GatePillButton] = {}
        default_on = {"AND", "OR", "NOT"}
        for idx, gname in enumerate(ALL_GATE_TYPES):
            gb = GatePillButton(gname, checked=(gname in default_on))
            gb.clicked.connect(lambda _: self.resynthesize_and_render())
            self.gate_buttons[gname] = gb
            g_grid.addWidget(gb, idx // 4, idx % 4)
        g_lay.addLayout(g_grid)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(4)
        for label, gset in [
            ("AND+OR+NOT", {"AND", "OR", "NOT"}),
            ("Sadece NAND", {"NAND"}),
            ("Sadece NOR", {"NOR"}),
            ("XOR Dahil", {"AND", "OR", "NOT", "XOR"}),
        ]:
            pb = QPushButton(label)
            pb.setObjectName("BtnGhost")
            pb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            pb.clicked.connect(lambda _=False, gs=gset: self._set_gate_preset(gs))
            preset_row.addWidget(pb)
        g_lay.addLayout(preset_row)

        self.sw_two_input = ModernToggleSwitch("Kapıları en fazla 2 girişli (74xx entegre) kullan", False)
        self.sw_two_input.toggled.connect(lambda _: self.resynthesize_and_render())
        g_lay.addWidget(self.sw_two_input)
        lay.addWidget(gate_card)

        # 4. SimulIDE Görünüm & Giriş Bazlı Eleman Seçenekleri
        lay.addLayout(self._make_section_title("4", "Devre Elemanları & SimulIDE Ayarları"))

        in_mode_card = QFrame()
        in_mode_card.setObjectName("SubGlassCard")
        im_lay = QVBoxLayout(in_mode_card)
        im_lay.setContentsMargins(10, 8, 10, 9)
        im_lay.setSpacing(6)

        im_hdr = QHBoxLayout()
        im_hdr.setSpacing(5)
        im_lbl = QLabel("Giriş Türleri (Tek Tek Seç):")
        im_lbl.setStyleSheet("color:#e2e8f0; font-size:8.6pt; font-weight:700;")
        im_hdr.addWidget(im_lbl)
        im_hdr.addStretch()

        btn_all_spdt = QPushButton("Tümü SPDT")
        btn_all_spdt.setObjectName("BtnGhost")
        btn_all_spdt.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_all_spdt.clicked.connect(lambda: self._set_all_input_modes("switch"))
        im_hdr.addWidget(btn_all_spdt)

        btn_all_pb = QPushButton("Tümü Push")
        btn_all_pb.setObjectName("BtnGhost")
        btn_all_pb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_all_pb.clicked.connect(lambda: self._set_all_input_modes("push_button"))
        im_hdr.addWidget(btn_all_pb)
        im_lay.addLayout(im_hdr)

        im_sub = QLabel("Kapsüle tıkla veya şemada sağ tıkla: 🔀 SPDT ↔ 🔘 Push + 1kΩ")
        im_sub.setWordWrap(True)
        im_sub.setStyleSheet("color:#94a3b8; font-size:7.8pt;")
        im_lay.addWidget(im_sub)

        self.input_modes_host = QWidget()
        self.input_modes_grid = QGridLayout(self.input_modes_host)
        self.input_modes_grid.setContentsMargins(0, 0, 0, 0)
        self.input_modes_grid.setSpacing(6)
        im_lay.addWidget(self.input_modes_host)
        lay.addWidget(in_mode_card)

        comp_grid = QGridLayout()
        comp_grid.setSpacing(6)
        l2 = QLabel("Çıkış LED Rengi:")
        l2.setStyleSheet("color:#94a3b8; font-size:8.5pt;")
        self.led_color_combo = QComboBox()
        self.led_color_combo.addItems([f"{c} LED (330 Ω + GND)" for c in LED_PALETTES.keys()])
        self.led_color_combo.currentIndexChanged.connect(lambda _: self.render_current_state())

        comp_grid.addWidget(l2, 0, 0)
        comp_grid.addWidget(self.led_color_combo, 0, 1)
        lay.addLayout(comp_grid)

        self.sw_chrome = ModernToggleSwitch("SimulIDE üst çubuğu ve bileşen ağacını göster", False)
        self.sw_chrome.toggled.connect(lambda _: self.render_current_state())
        lay.addWidget(self.sw_chrome)

        self.sw_anim = ModernToggleSwitch("Canlı voltaj kablo renkleri (5V Kırmızı / 0V Mavi)", False)
        self.sw_anim.toggled.connect(lambda _: self.render_current_state())
        lay.addWidget(self.sw_anim)

        self.sw_banner = ModernToggleSwitch("Alt şeritte durum numarası ve özeti göster", False)
        self.sw_banner.toggled.connect(lambda _: self.render_current_state())
        lay.addWidget(self.sw_banner)

        lay.addStretch(1)
        scroll.setWidget(host)
        outer_lay.addWidget(scroll)
        return outer

    def _build_middle_panel(self) -> QFrame:
        mid = QFrame()
        mid.setObjectName("GlassPanel")
        mid.setMinimumWidth(335)
        lay = QVBoxLayout(mid)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        self.lbl_middle_title = QLabel("Doğruluk Tablosu (Truth Table)")
        self.lbl_middle_title.setStyleSheet("font-size: 10.5pt; font-weight: 700; color: #f8fafc;")
        hdr.addWidget(self.lbl_middle_title)
        hdr.addStretch()

        self.sel_count_lbl = QLabel("Seçili: 16/16")
        self.sel_count_lbl.setStyleSheet(
            "background: rgba(16,185,129,0.16); color: #34d399; border: 1px solid rgba(16,185,129,0.4); "
            "border-radius: 9px; padding: 2px 9px; font-weight: 700; font-size: 8.5pt;"
        )
        hdr.addWidget(self.sel_count_lbl)
        lay.addLayout(hdr)

        self.lbl_middle_hint = QLabel("• 'SS' hücresine tıkla: SS alınacak durumları seç/kaldır\n• Çıkış hücresine tıkla: 0 → 1 → X döndür")
        self.lbl_middle_hint.setStyleSheet("color: #94a3b8; font-size: 8.2pt;")
        lay.addWidget(self.lbl_middle_hint)

        # Ardışıl (Flip-Flop) Moduna Özel Saat Darbesi & Adım Yönetimi Barı
        self.seq_controls_bar = QWidget()
        sc_lay = QHBoxLayout(self.seq_controls_bar)
        sc_lay.setContentsMargins(0, 0, 0, 0)
        sc_lay.setSpacing(5)

        btn_clk_pulse = QPushButton("⚡ CLK Darbesi")
        btn_clk_pulse.setObjectName("BtnBlue")
        btn_clk_pulse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_clk_pulse.setToolTip("Saat (CLK/EN) girişine tam bir yükselen + düşen kenar darbesi uygular ve Q çıkışını günceller.")
        btn_clk_pulse.clicked.connect(self._pulse_clock_step)
        sc_lay.addWidget(btn_clk_pulse, 1)

        self.btn_seq_2n = QPushButton("🔢 2^N Tablo")
        self.btn_seq_2n.setObjectName("BtnGhost")
        self.btn_seq_2n.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_seq_2n.setToolTip("Tüm 2^N ikili giriş kombinasyonlarını (örn. 5 giriş = 32 durum) listeler.")
        self.btn_seq_2n.clicked.connect(self._reset_seq_timeline)
        sc_lay.addWidget(self.btn_seq_2n)

        btn_seq_char = QPushButton("🔁 Clock Test")
        btn_seq_char.setObjectName("BtnGhost")
        btn_seq_char.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_seq_char.setToolTip("Hold, Set, Reset ve Toggle saat darbelerini adım adım test eden kompakt diziyi yükler.")
        btn_seq_char.clicked.connect(self._load_characteristic_seq_test)
        sc_lay.addWidget(btn_seq_char)

        btn_add_step = QPushButton("➕ Ekle")
        btn_add_step.setObjectName("BtnGhost")
        btn_add_step.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_add_step.clicked.connect(self._append_current_seq_step)
        sc_lay.addWidget(btn_add_step)

        self.seq_controls_bar.setVisible(False)
        lay.addWidget(self.seq_controls_bar)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(5)
        for txt, mode in [("Tümünü Seç", "all"), ("Çıkışı 1 Olanlar", "ones"), ("Temizle", "none")]:
            b = QPushButton(txt)
            b.setObjectName("BtnGhost")
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.clicked.connect(lambda _=False, m=mode: self._select_rows_preset(m))
            sel_row.addWidget(b)
        lay.addLayout(sel_row)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.cellClicked.connect(self._on_table_cell_clicked)
        self.table.currentCellChanged.connect(self._on_table_row_changed)
        lay.addWidget(self.table, 1)

        # Doğrudan Overleaf / Rapor İçin LaTeX Tabular Kopyalama Barı
        latex_row = QHBoxLayout()
        latex_row.setSpacing(6)
        btn_ltx_tab = QPushButton("📋 LaTeX Tabular Kopyala")
        btn_ltx_tab.setObjectName("BtnViolet")
        btn_ltx_tab.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ltx_tab.setToolTip("Doğruluk tablosunun saf \\begin{tabular}...\\end{tabular} LaTeX kodunu kopyalar.")
        btn_ltx_tab.clicked.connect(lambda: self._copy_latex_table(wrap_env=False))
        latex_row.addWidget(btn_ltx_tab, 1)

        btn_ltx_full = QPushButton("📐 Tam LaTeX (table)")
        btn_ltx_full.setObjectName("BtnGhost")
        btn_ltx_full.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ltx_full.setToolTip("\\begin{table} + \\caption + Boolean denklemleri ile tam LaTeX kodunu kopyalar.")
        btn_ltx_full.clicked.connect(lambda: self._copy_latex_table(wrap_env=True))
        latex_row.addWidget(btn_ltx_full)
        lay.addLayout(latex_row)

        return mid

    def _build_right_panel(self) -> QFrame:
        right = QFrame()
        right.setObjectName("GlassPanel")
        lay = QVBoxLayout(right)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(9)

        # 1) Segmented Sekme Çubuğu
        seg_bar = QFrame()
        seg_bar.setObjectName("SegmentedBar")
        seg_lay = QHBoxLayout(seg_bar)
        seg_lay.setContentsMargins(5, 5, 5, 5)
        seg_lay.setSpacing(6)

        self.tab_btns: Dict[str, QPushButton] = {}
        for key, label in [
            ("schematic", "🔌 SimulIDE Devre Şeması"),
            ("kmap", "🗺️ Karnaugh Haritası (6-Bit K-Map)"),
            ("prelab", "📝 Pre-Lab Çözüm && 1→2→3 Kurulum"),
        ]:
            b = QPushButton(label)
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setProperty("segActive", "true" if key == "schematic" else "false")
            b.clicked.connect(lambda _=False, k=key: self._switch_tab(k))
            seg_lay.addWidget(b, 1)
            self.tab_btns[key] = b

        lay.addWidget(seg_bar)

        # 2) Canlı Sentez Özeti Cam Kartı
        info_card = QFrame()
        info_card.setObjectName("SubGlassCard")
        ic_lay = QVBoxLayout(info_card)
        ic_lay.setContentsMargins(12, 8, 12, 8)
        ic_lay.setSpacing(2)

        self.lbl_sop_eq = QLabel("En Sade SOP: —")
        self.lbl_sop_eq.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.lbl_sop_eq.setStyleSheet("font-family: Consolas; font-size: 10pt; font-weight: 700; color: #38bdf8;")
        ic_lay.addWidget(self.lbl_sop_eq)

        self.lbl_mapped_eq = QLabel("Seçilen Kapılarla: —")
        self.lbl_mapped_eq.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.lbl_mapped_eq.setStyleSheet("font-family: Consolas; font-size: 9pt; color: #cbd5e1;")
        ic_lay.addWidget(self.lbl_mapped_eq)

        self.lbl_bom = QLabel("Devre Özeti: —")
        self.lbl_bom.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.lbl_bom.setStyleSheet("font-size: 8.8pt; font-weight: 600; color: #34d399;")
        ic_lay.addWidget(self.lbl_bom)

        lay.addWidget(info_card)

        # 3) Sekmeli İçerik Yığını (QStackedWidget)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._create_schematic_page())
        self.stack.addWidget(self._create_kmap_page())
        self.stack.addWidget(self._create_prelab_page())
        lay.addWidget(self.stack, 1)

        # 4) Alt Toplu Dışa Aktarma Aksiyon Barı
        exp_row = QHBoxLayout()
        exp_row.setSpacing(8)

        self.btn_export_zip = QPushButton("📸 Tüm Paketi Kaydet (SS + K-Map + Pre-Lab + ZIP)")
        self.btn_export_zip.setObjectName("BtnEmerald")
        self.btn_export_zip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_export_zip.clicked.connect(self.export_selected_screenshots)
        exp_row.addWidget(self.btn_export_zip, 1)

        btn_pdf = QPushButton("📄 300-DPI Net PDF Raporu")
        btn_pdf.setObjectName("BtnBlue")
        btn_pdf.setMinimumHeight(40)
        btn_pdf.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_pdf.clicked.connect(self.export_pdf_report)
        exp_row.addWidget(btn_pdf)

        btn_sim1 = QPushButton("🔌 SimulIDE (.sim1)")
        btn_sim1.setObjectName("BtnGhost")
        btn_sim1.setMinimumHeight(40)
        btn_sim1.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_sim1.clicked.connect(self.export_sim1_file)
        exp_row.addWidget(btn_sim1)

        lay.addLayout(exp_row)
        return right

    def _create_schematic_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        self.schematic_canvas = InteractiveCanvasWidget("SimulIDE Devre Şeması Hazırlanıyor...")
        self.schematic_canvas.leftClickedLogical.connect(self._on_schematic_clicked)
        self.schematic_canvas.rightClickedLogical.connect(self._on_schematic_right_clicked)
        lay.addWidget(self.schematic_canvas, 1)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        for txt, fn in [
            ("⏮ İlk (0)", lambda: self._step_state(0, absolute=True)),
            ("◀ Önceki", lambda: self._step_state(-1)),
            ("Sonraki ▶", lambda: self._step_state(1)),
        ]:
            b = QPushButton(txt)
            b.setObjectName("BtnGhost")
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.clicked.connect(fn)
            nav.addWidget(b)

        self.btn_autoplay = QPushButton("▶ Otomatik Gez")
        self.btn_autoplay.setObjectName("BtnGhost")
        self.btn_autoplay.setStyleSheet("color: #fbbf24;")
        self.btn_autoplay.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_autoplay.clicked.connect(self._toggle_autoplay)
        nav.addWidget(self.btn_autoplay)

        tip = QLabel("💡 Sol Tık: 0/1  •  Sağ Tık: SPDT ↔ Push  •  Tekerlek: Zoom")
        tip.setStyleSheet("color: #94a3b8; font-size: 8.2pt;")
        nav.addWidget(tip, 1)

        for z_lbl, z_fn in [("🔍−", lambda: self.schematic_canvas.zoom_by(1 / 1.2)), ("Sığdır", self.schematic_canvas.reset_zoom), ("🔍+", lambda: self.schematic_canvas.zoom_by(1.2))]:
            zb = QPushButton(z_lbl)
            zb.setObjectName("BtnGhost")
            zb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            zb.clicked.connect(z_fn)
            nav.addWidget(zb)

        btn_copy_ss = QPushButton("📋 Şema SS Kopyala")
        btn_copy_ss.setObjectName("BtnViolet")
        btn_copy_ss.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_copy_ss.clicked.connect(self.copy_current_ss_to_clipboard)
        nav.addWidget(btn_copy_ss)

        lay.addLayout(nav)
        return page

    def _create_kmap_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        # Üst Çıkış Seçici Kapsüller + Hızlı Doldurma
        top_bar = QFrame()
        top_bar.setObjectName("SubGlassCard")
        tb_lay = QHBoxLayout(top_bar)
        tb_lay.setContentsMargins(10, 6, 10, 6)
        tb_lay.setSpacing(6)

        lbl_k = QLabel("Aktif Çıkış Haritası:")
        lbl_k.setStyleSheet("color: #94a3b8; font-weight: 600; font-size: 8.5pt;")
        tb_lay.addWidget(lbl_k)

        self.kmap_pills_host = QWidget()
        self.kmap_pills_lay = QHBoxLayout(self.kmap_pills_host)
        self.kmap_pills_lay.setContentsMargins(0, 0, 0, 0)
        self.kmap_pills_lay.setSpacing(5)
        tb_lay.addWidget(self.kmap_pills_host, 1)

        for lbl, val in [("Sıfırla (0)", "0"), ("Tümü 1", "1"), ("Tümü X", "X")]:
            fb = QPushButton(lbl)
            fb.setObjectName("BtnGhost")
            fb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            fb.clicked.connect(lambda _=False, v=val: self._fill_active_kmap(v))
            tb_lay.addWidget(fb)

        lay.addWidget(top_bar)

        self.kmap_canvas = InteractiveCanvasWidget("Karnaugh Haritası Hazırlanıyor...")
        self.kmap_canvas.leftClickedLogical.connect(self._on_kmap_left_clicked)
        self.kmap_canvas.rightClickedLogical.connect(self._on_kmap_right_clicked)
        lay.addWidget(self.kmap_canvas, 1)

        bot = QHBoxLayout()
        bot.setSpacing(6)
        ktip = QLabel("🖱️ Sol Tık: 0→1→X  •  Sağ Tık: X  •  Tekerlek: Zoom")
        ktip.setStyleSheet("color: #94a3b8; font-size: 8.2pt;")
        bot.addWidget(ktip, 1)

        for z_lbl, z_fn in [("🔍−", lambda: self.kmap_canvas.zoom_by(1 / 1.2)), ("Sığdır", self.kmap_canvas.reset_zoom), ("🔍+", lambda: self.kmap_canvas.zoom_by(1.2))]:
            zb = QPushButton(z_lbl)
            zb.setObjectName("BtnGhost")
            zb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            zb.clicked.connect(z_fn)
            bot.addWidget(zb)

        btn_copy_km = QPushButton("📋 K-Map Kopyala")
        btn_copy_km.setObjectName("BtnGhost")
        btn_copy_km.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_copy_km.clicked.connect(self.copy_current_kmap_to_clipboard)
        bot.addWidget(btn_copy_km)

        btn_save_km = QPushButton("💾 PNG Kaydet")
        btn_save_km.setObjectName("BtnGhost")
        btn_save_km.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_save_km.clicked.connect(self.save_single_kmap_png)
        bot.addWidget(btn_save_km)

        btn_all_km = QPushButton("📚 K-Map Paketi İndir")
        btn_all_km.setObjectName("BtnViolet")
        btn_all_km.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_all_km.clicked.connect(self.export_all_kmaps_bundle)
        bot.addWidget(btn_all_km)

        lay.addLayout(bot)
        return page

    def _create_prelab_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)

        hdr = QHBoxLayout()
        lbl_info = QLabel(
            "📐 Sol: Pre-Lab K-Map & Boolean Çözüm Motoru (Tüm Çıkışlar)     |     🔧 Sağ: Öğrenci 1→2→3 Breadboard & 74xx Kurulum Rehberi"
        )
        lbl_info.setStyleSheet("color: #93c5fd; font-weight: 600; font-size: 8.8pt;")
        hdr.addWidget(lbl_info, 1)

        btn_cp_pre = QPushButton("📋 Pre-Lab Çözümünü Kopyala")
        btn_cp_pre.setObjectName("BtnViolet")
        btn_cp_pre.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cp_pre.clicked.connect(self._copy_prelab_derivation)
        hdr.addWidget(btn_cp_pre)

        btn_cp_ltx = QPushButton("📋 LaTeX Tabular Kopyala")
        btn_cp_ltx.setObjectName("BtnBlue")
        btn_cp_ltx.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cp_ltx.clicked.connect(lambda: self._copy_latex_table(wrap_env=False))
        hdr.addWidget(btn_cp_ltx)

        btn_cp_guide = QPushButton("📋 Kurulum Rehberini Kopyala")
        btn_cp_guide.setObjectName("BtnGhost")
        btn_cp_guide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cp_guide.clicked.connect(self._copy_wiring_guide)
        hdr.addWidget(btn_cp_guide)
        lay.addLayout(hdr)

        dual_split = QSplitter(Qt.Orientation.Horizontal)
        self.prelab_browser = QTextBrowser()
        self.guide_browser = QTextBrowser()
        dual_split.addWidget(self.prelab_browser)
        dual_split.addWidget(self.guide_browser)
        dual_split.setSizes([500, 500])
        lay.addWidget(dual_split, 1)
        return page

    def _switch_tab(self, key: str) -> None:
        self.active_tab = key
        idx_map = {"schematic": 0, "kmap": 1, "prelab": 2}
        self.stack.setCurrentIndex(idx_map.get(key, 0))
        for k, b in self.tab_btns.items():
            b.setProperty("segActive", "true" if k == key else "false")
            b.style().unpolish(b)
            b.style().polish(b)
        if key == "kmap":
            self._render_active_kmap()

    # ==========================================================================
    # GİRİŞ / ÇOKLU ÇIKIŞ, ŞABLONLAR VE TABLO MANTIĞI
    # ==========================================================================

    def _avoid_io_name_clash(self) -> None:
        in_set = set(self.input_names)
        updated = []
        for idx, oname in enumerate(self.output_names):
            if oname in in_set:
                cand = "Y" if len(self.output_names) == 1 else f"Y{idx + 1}"
                while cand in in_set or cand in updated:
                    cand += "_"
                self.table_outputs[cand] = self.table_outputs.pop(oname, ["0"] * (1 << len(self.input_names)))
                if self.active_kmap_output == oname:
                    self.active_kmap_output = cand
                updated.append(cand)
            else:
                updated.append(oname)
        self.output_names = updated
        self.out_names_edit.setText(", ".join(self.output_names))

    def _exit_sequential_mode(self) -> None:
        self._cancel_all_push_timers()
        self.is_sequential_mode = False
        self.live_seq_override = False
        self.seq_controls_bar.setVisible(False)
        self.lbl_middle_title.setText("Doğruluk Tablosu (Truth Table)")
        self.lbl_middle_hint.setText("• 'SS' hücresine tıkla: SS alınacak durumları seç/kaldır\n• Çıkış hücresine tıkla: 0 → 1 → X döndür")

    def _apply_sequential_template(self, tpl_key: str) -> None:
        tpl = SEQUENTIAL_TEMPLATES.get(tpl_key)
        if not tpl:
            return
        circ = build_circuit_from_netlist(
            inputs=tpl["inputs"],  # type: ignore[arg-type]
            outputs=tpl["outputs"],  # type: ignore[arg-type]
            gates_spec=tpl["gates"],  # type: ignore[arg-type]
            output_drivers=tpl["output_drivers"],  # type: ignore[arg-type]
            title=str(tpl.get("title", "Flip-Flop Devresi")),
            force_sequential=True,
        )
        self._load_sequential_circuit(
            circ,
            ocr_steps=None,
            input_modes_hint=tpl.get("input_modes"),  # type: ignore[arg-type]
        )
        self._switch_tab("schematic")
        self._set_status(f"✓ {circ.circuit_title} yüklendi — CLK ve anahtarlarla canlı test edebilirsin!")

    def _find_default_seq_start_row(self) -> int:
        """Pr/Cr gibi aktif-düşük asenkron uçlar varsa ilk normal çalışma satırını (Pr=1, Cr=1, CLK=0) seçer."""
        if not self.seq_results:
            return 0
        upper_map = {v.upper(): v for v in self.input_names}
        pr_v = next((upper_map[k] for k in ("PR", "PRE", "PRESET", "SD") if k in upper_map), None)
        cr_v = next((upper_map[k] for k in ("CR", "CLR", "CLEAR", "RST", "RESET", "RD") if k in upper_map), None)
        clk_v = next((upper_map[k] for k in ("CLK", "CLOCK", "CP", "C", "EN", "E") if k in upper_map), None)
        for idx, sr in enumerate(self.seq_results):
            if pr_v and sr.input_bits.get(pr_v, 1) == 0:
                continue
            if cr_v and sr.input_bits.get(cr_v, 1) == 0:
                continue
            if clk_v and sr.input_bits.get(clk_v, 0) == 1:
                continue
            return idx
        return 0

    def _load_sequential_circuit(
        self,
        circ: SynthesizedCircuit,
        ocr_steps: Optional[List[dict]] = None,
        input_modes_hint: Optional[Dict[str, str]] = None,
        sync_netlist_box: bool = True,
    ) -> None:
        self._cancel_all_push_timers()
        self.is_sequential_mode = True
        self.live_seq_override = False
        self.circuit = circ
        self.input_names = list(circ.input_names)
        self.output_names = list(circ.output_names)

        self.in_names_edit.setText(", ".join(self.input_names))
        self.out_names_edit.setText(", ".join(self.output_names))
        self.num_vars_combo.blockSignals(True)
        self.num_vars_combo.setCurrentIndex(max(0, min(5, len(self.input_names) - 1)))
        self.num_vars_combo.blockSignals(False)
        self.num_outs_combo.blockSignals(True)
        self.num_outs_combo.setCurrentIndex(max(0, min(MAX_OUTPUTS - 1, len(self.output_names) - 1)))
        self.num_outs_combo.blockSignals(False)

        # Varsayılan anahtar türleri: CLK/EN Push Button, diğerleri SPDT (veya şablon ipucu)
        new_modes: Dict[str, str] = {}
        for v in self.input_names:
            if input_modes_hint and input_modes_hint.get(v) in ("switch", "push_button"):
                new_modes[v] = input_modes_hint[v]
            elif v.upper() in ("CLK", "CLOCK", "CP", "EN"):
                new_modes[v] = "push_button"
            else:
                new_modes[v] = "switch"
        self.input_modes = new_modes
        self._rebuild_input_mode_pills()

        # Kullanılan kapı kapsüllerini görsel olarak işaretle
        used_gt = set(circ.gate_counts.keys())
        for gname, btn in self.gate_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(gname in used_gt)
            btn._refresh_label()
            btn.blockSignals(False)

        if sync_netlist_box:
            self.eq_edit.setPlainText(format_circuit_as_netlist_text(circ))

        self.seq_steps = generate_default_sequential_steps(circ, ocr_steps=ocr_steps)
        self.seq_results = simulate_sequential_timeline(circ, self.seq_steps)
        self.selected_rows = set(range(len(self.seq_results)))
        self.current_row = self._find_default_seq_start_row()
        if self.seq_results:
            sr0 = self.seq_results[self.current_row]
            self.live_seq_bits = dict(sr0.input_bits)
            self.live_seq_signals = dict(sr0.signal_values)

        total_2n = 1 << min(6, len(self.input_names))
        self.btn_seq_2n.setText(f"🔢 {total_2n} Durum")
        self.seq_controls_bar.setVisible(True)
        self.lbl_middle_title.setText(f"🔁 Ardışıl Durum Tablosu ({len(self.seq_results)} Durum)")
        self.lbl_middle_hint.setText(
            "• Giriş hücresine tıkla: 0↔1 değiştir (tüm adımlar güncellenir)\n"
            "• Şemada anahtarlara tıkla veya ⚡ CLK Darbesi ver!"
        )

        title_str = circ.circuit_title or "Ardışıl Flip-Flop / Latch Devresi"
        map_str = "  ;  ".join(f"{k} = {v}" for k, v in circ.minimized_equations.items())
        self.lbl_sop_eq.setText(f"Ardışıl Devre:  {title_str}")
        self.lbl_mapped_eq.setText(f"Çıkış Mandalları:  {map_str[:145]}")
        self._update_bom_label()
        self._rebuild_kmap_output_pills()
        self._rebuild_table_widget()
        self._update_prelab_and_guide_browsers()
        self.render_current_state()
        self._render_active_kmap()

    def _recompute_seq_timeline(self, select_row: Optional[int] = None) -> None:
        if self.circuit is None or not self.is_sequential_mode:
            return
        self.seq_results = simulate_sequential_timeline(self.circuit, self.seq_steps)
        self.selected_rows = {r for r in self.selected_rows if r < len(self.seq_results)}
        if not self.selected_rows and self.seq_results:
            self.selected_rows = set(range(len(self.seq_results)))
        if select_row is not None:
            self.current_row = max(0, min(select_row, len(self.seq_results) - 1))
        else:
            self.current_row = max(0, min(self.current_row, len(self.seq_results) - 1))
        self.live_seq_override = False
        if self.seq_results:
            sr = self.seq_results[self.current_row]
            self.live_seq_bits = dict(sr.input_bits)
            self.live_seq_signals = dict(sr.signal_values)
        self._refresh_table_rows()
        self._update_prelab_and_guide_browsers()
        self.render_current_state()

    def _pulse_clock_step(self) -> None:
        if self.circuit is None or not self.is_sequential_mode:
            return
        clk_v = next(
            (v for v in self.input_names if v.upper() in ("CLK", "CLOCK", "CP", "C", "EN", "E")),
            self.input_names[0],
        )
        base_bits = dict(self.live_seq_bits) if self.live_seq_bits else {v: 0 for v in self.input_names}
        hi_bits = dict(base_bits)
        hi_bits[clk_v] = 1
        lo_bits = dict(base_bits)
        lo_bits[clk_v] = 0
        in_desc = ", ".join(f"{k}={v}" for k, v in base_bits.items() if k != clk_v)
        self.seq_steps.append((hi_bits, f"Darbe ↑ ({clk_v}=1 | {in_desc})"))
        self.seq_steps.append((lo_bits, f"Darbe ↓ ({clk_v}=0 | Çıkış Aktarımı)"))
        new_last = len(self.seq_steps) - 1
        self.selected_rows.update({new_last - 1, new_last})
        self._recompute_seq_timeline(select_row=new_last)
        sr_end = self.seq_results[-1]
        out_str = ", ".join(f"{k}={v}" for k, v in sr_end.output_values.items())
        self._set_status(f"⚡ {clk_v} darbesi (0→1→0) uygulandı → {out_str}")

    def _append_current_seq_step(self) -> None:
        if self.circuit is None or not self.is_sequential_mode:
            return
        cur_bits = dict(self.live_seq_bits) if self.live_seq_bits else {v: 0 for v in self.input_names}
        desc = "Canlı Durum (" + ", ".join(f"{k}={v}" for k, v in cur_bits.items()) + ")"
        self.seq_steps.append((cur_bits, desc))
        new_idx = len(self.seq_steps) - 1
        self.selected_rows.add(new_idx)
        self._recompute_seq_timeline(select_row=new_idx)
        self._set_status(f"✓ Adım #{new_idx:02d} tabloya eklendi!")

    def _reset_seq_timeline(self) -> None:
        if self.circuit is None or not self.is_sequential_mode:
            return
        self.seq_steps = generate_default_sequential_steps(self.circuit)
        self.selected_rows = set(range(len(self.seq_steps)))
        self.lbl_middle_title.setText(f"🔁 Ardışıl Durum Tablosu ({len(self.seq_steps)} Durum)")
        self._recompute_seq_timeline(select_row=self._find_default_seq_start_row())
        self._set_status(f"✓ Tüm {len(self.seq_steps)} ikili giriş durumu listelendi!")

    def _load_characteristic_seq_test(self) -> None:
        if self.circuit is None or not self.is_sequential_mode:
            return
        self.seq_steps = generate_characteristic_test_steps(self.circuit)
        self.selected_rows = set(range(len(self.seq_steps)))
        self.lbl_middle_title.setText(f"🔁 Karakteristik Test Dizisi ({len(self.seq_steps)} Adım)")
        self._recompute_seq_timeline(select_row=0)
        self._set_status("✓ Hold / Set / Reset / Toggle saat darbesi test dizisi yüklendi!")

    def _on_num_vars_changed(self, _idx: int = 0) -> None:
        self._exit_sequential_mode()
        n = self.num_vars_combo.currentIndex() + 1
        default_vars = ["A", "B", "C", "D", "E", "F"][:n]
        self.input_names = default_vars
        self.in_names_edit.setText(", ".join(default_vars))
        self._avoid_io_name_clash()
        self._resize_table_rows()
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=True)

    def _on_num_outs_changed(self, _idx: int = 0) -> None:
        self._exit_sequential_mode()
        target_cnt = self.num_outs_combo.currentIndex() + 1
        num_rows = 1 << len(self.input_names)
        prefix = "Y" if "F" in self.input_names else "F"
        if target_cnt == 1:
            new_outs = [prefix]
        else:
            new_outs = []
            for i in range(target_cnt):
                if i < len(self.output_names) and self.output_names[i] not in self.input_names:
                    new_outs.append(self.output_names[i])
                else:
                    cand = f"{prefix}{i + 1}"
                    while cand in new_outs or cand in self.input_names:
                        cand += "_"
                    new_outs.append(cand)

        new_tbl: Dict[str, List[str]] = {}
        old_vals = list(self.table_outputs.values())
        for idx, oname in enumerate(new_outs):
            if oname in self.table_outputs:
                col = list(self.table_outputs[oname])
            elif idx < len(old_vals):
                col = list(old_vals[idx])
            else:
                col = ["0"] * num_rows
            if len(col) < num_rows:
                col.extend(["0"] * (num_rows - len(col)))
            new_tbl[oname] = col[:num_rows]

        self.output_names = new_outs
        self.out_names_edit.setText(", ".join(new_outs))
        self.table_outputs = new_tbl
        if self.active_kmap_output not in self.output_names:
            self.active_kmap_output = self.output_names[0]
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=True)

    def _apply_io_names(self) -> None:
        self._exit_sequential_mode()
        raw_in = [x.strip() for x in self.in_names_edit.text().replace(";", ",").split(",") if x.strip()]
        if not (1 <= len(raw_in) <= 6):
            QMessageBox.warning(self, "Giriş Sayısı", "En az 1, en fazla 6 giriş değişkeni (maks. 64 durum) girebilirsiniz.")
            return
        raw_out = [x.strip() for x in self.out_names_edit.text().replace(";", ",").split(",") if x.strip()]
        if not (1 <= len(raw_out) <= MAX_OUTPUTS):
            QMessageBox.warning(self, "Çıkış Sayısı", f"En az 1, en fazla {MAX_OUTPUTS} çıkış ismi girebilirsiniz.")
            return

        dedup_out: List[str] = []
        for idx, o in enumerate(raw_out):
            dedup_out.append(o if o not in dedup_out else f"{o}_{idx + 1}")

        self.input_names = raw_in
        self.num_vars_combo.blockSignals(True)
        self.num_vars_combo.setCurrentIndex(len(raw_in) - 1)
        self.num_vars_combo.blockSignals(False)

        old_table = self.table_outputs
        self.output_names = dedup_out
        self.num_outs_combo.blockSignals(True)
        self.num_outs_combo.setCurrentIndex(len(dedup_out) - 1)
        self.num_outs_combo.blockSignals(False)
        self.out_names_edit.setText(", ".join(dedup_out))

        num_rows = 1 << len(self.input_names)
        new_table: Dict[str, List[str]] = {}
        old_cols = list(old_table.values())
        for idx, oname in enumerate(self.output_names):
            if oname in old_table:
                col = list(old_table[oname])
            elif idx < len(old_cols):
                col = list(old_cols[idx])
            else:
                col = ["0"] * num_rows
            if len(col) < num_rows:
                col.extend(["0"] * (num_rows - len(col)))
            new_table[oname] = col[:num_rows]

        self.table_outputs = new_table
        if self.active_kmap_output not in self.output_names:
            self.active_kmap_output = self.output_names[0]
        self._resize_table_rows()
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=True)

    def _apply_quick_template(self, mode: str) -> None:
        self._exit_sequential_mode()
        if mode == "single":
            self.input_names = ["A", "B", "C", "D"]
            self.output_names = ["F"]
            self.table_outputs = {
                "F": ["1", "1", "1", "0", "0", "1", "0", "1", "1", "0", "1", "0", "0", "1", "0", "X"]
            }
        elif mode == "adder":
            self.input_names = ["A", "B", "Cin"]
            self.output_names = ["S", "Cout"]
            self.table_outputs = {
                "S": ["0", "1", "1", "0", "1", "0", "0", "1"],
                "Cout": ["0", "0", "0", "1", "0", "1", "1", "1"],
            }
        elif mode == "quad":
            self.input_names = ["A", "B", "C", "D"]
            self.output_names = ["Y3", "Y2", "Y1", "Y0"]
            self.table_outputs = {
                "Y3": [str((r >> 3) & 1) for r in range(16)],
                "Y2": [str(((r >> 3) ^ (r >> 2)) & 1) for r in range(16)],
                "Y1": [str(((r >> 2) ^ (r >> 1)) & 1) for r in range(16)],
                "Y0": [str(((r >> 1) ^ r) & 1) for r in range(16)],
            }
        elif mode == "7seg":
            self.input_names = ["A", "B", "C", "D"]
            self.output_names = ["a", "b", "c", "d", "e", "f", "g"]
            self.table_outputs = {k: list(v) for k, v in BCD_7SEG_PATTERNS.items()}

        self.in_names_edit.setText(", ".join(self.input_names))
        self.out_names_edit.setText(", ".join(self.output_names))
        self.num_vars_combo.blockSignals(True)
        self.num_vars_combo.setCurrentIndex(len(self.input_names) - 1)
        self.num_vars_combo.blockSignals(False)
        self.num_outs_combo.blockSignals(True)
        self.num_outs_combo.setCurrentIndex(len(self.output_names) - 1)
        self.num_outs_combo.blockSignals(False)

        self.active_kmap_output = self.output_names[0]
        self.selected_rows = set(range(1 << len(self.input_names)))
        self.current_row = 0
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=True)

    def _resize_table_rows(self) -> None:
        num_rows = 1 << len(self.input_names)
        for oname in list(self.output_names):
            col = self.table_outputs.get(oname, [])
            if len(col) < num_rows:
                col = col + ["0"] * (num_rows - len(col))
            self.table_outputs[oname] = col[:num_rows]
        self.selected_rows = {r for r in self.selected_rows if r < num_rows}
        if not self.selected_rows:
            self.selected_rows = set(range(num_rows))
        self.current_row = min(self.current_row, num_rows - 1)

    def _rebuild_table_widget(self) -> None:
        self._updating_table = True
        if self.is_sequential_mode:
            headers = ["SS", "#"] + list(self.input_names) + [f"● {o}" for o in self.output_names] + ["Durum"]
        else:
            headers = ["SS", "#"] + list(self.input_names) + [f"● {o}" for o in self.output_names]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 32)
        self.table.setColumnWidth(1, 34)

        if self.is_sequential_mode:
            for c in range(2, len(headers) - 1):
                hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(c, 34)
            hdr.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
        else:
            many_cols = len(headers) > 9
            for c in range(2, len(headers)):
                if many_cols:
                    hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                    self.table.setColumnWidth(c, 44 if c >= 2 + len(self.input_names) else 34)
                else:
                    hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)

        self._updating_table = False
        self._refresh_table_rows()

    def _refresh_table_rows(self) -> None:
        self._updating_table = True
        num_vars = len(self.input_names)
        f_bold = QFont("Consolas", 10, QFont.Weight.Bold)
        f_reg = QFont("Consolas", 10)
        f_note = QFont("Segoe UI", 8)

        if self.is_sequential_mode:
            num_rows = len(self.seq_results)
            self.table.setRowCount(num_rows)
            for r, sr in enumerate(self.seq_results):
                is_sel = r in self.selected_rows
                chk_item = QTableWidgetItem("☑" if is_sel else "☐")
                chk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                chk_item.setForeground(QColor("#60a5fa" if is_sel else "#64748b"))
                chk_item.setFont(f_bold)
                self.table.setItem(r, 0, chk_item)

                idx_item = QTableWidgetItem(f"{r:02d}")
                idx_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                idx_item.setForeground(QColor("#94a3b8"))
                idx_item.setFont(f_reg)
                self.table.setItem(r, 1, idx_item)

                for i, vname in enumerate(self.input_names):
                    b_val = sr.input_bits.get(vname, 0)
                    b_item = QTableWidgetItem(str(b_val))
                    b_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    b_item.setForeground(QColor("#38bdf8" if b_val == 1 else "#64748b"))
                    b_item.setFont(f_bold if b_val == 1 else f_reg)
                    self.table.setItem(r, 2 + i, b_item)

                for o_i, oname in enumerate(self.output_names):
                    oval = str(sr.output_values.get(oname, 0))
                    o_item = QTableWidgetItem(oval)
                    o_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    o_item.setFont(f_bold)
                    if oval == "1":
                        o_item.setForeground(QColor("#34d399"))
                        o_item.setBackground(QColor(16, 185, 129, 36))
                    else:
                        o_item.setForeground(QColor("#94a3b8"))
                    self.table.setItem(r, 2 + num_vars + o_i, o_item)

                note_item = QTableWidgetItem(sr.note)
                note_item.setForeground(QColor("#cbd5e1"))
                note_item.setFont(f_note)
                note_item.setToolTip(sr.note)
                self.table.setItem(r, 2 + num_vars + len(self.output_names), note_item)

            if 0 <= self.current_row < num_rows:
                self.table.selectRow(self.current_row)
            self.sel_count_lbl.setText(f"Seçili: {len(self.selected_rows)}/{num_rows}")
            self._updating_table = False
            return

        num_rows = 1 << num_vars
        self.table.setRowCount(num_rows)

        for r in range(num_rows):
            is_sel = r in self.selected_rows
            chk_item = QTableWidgetItem("☑" if is_sel else "☐")
            chk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_item.setForeground(QColor("#60a5fa" if is_sel else "#64748b"))
            chk_item.setFont(f_bold)
            self.table.setItem(r, 0, chk_item)

            idx_item = QTableWidgetItem(f"{r:02d}")
            idx_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            idx_item.setForeground(QColor("#64748b"))
            idx_item.setFont(f_reg)
            self.table.setItem(r, 1, idx_item)

            for i in range(num_vars):
                b_val = (r >> (num_vars - 1 - i)) & 1
                b_item = QTableWidgetItem(str(b_val))
                b_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                b_item.setForeground(QColor("#e2e8f0" if b_val == 1 else "#64748b"))
                b_item.setFont(f_reg)
                self.table.setItem(r, 2 + i, b_item)

            for o_i, oname in enumerate(self.output_names):
                oval = self.table_outputs[oname][r].upper()
                o_item = QTableWidgetItem(oval)
                o_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                o_item.setFont(f_bold)
                if oval == "1":
                    o_item.setForeground(QColor("#34d399"))
                    o_item.setBackground(QColor(16, 185, 129, 36))
                elif oval == "X":
                    o_item.setForeground(QColor("#fbbf24"))
                    o_item.setBackground(QColor(245, 158, 11, 36))
                else:
                    o_item.setForeground(QColor("#94a3b8"))
                self.table.setItem(r, 2 + num_vars + o_i, o_item)

        if 0 <= self.current_row < num_rows:
            self.table.selectRow(self.current_row)
        self.sel_count_lbl.setText(f"Seçili: {len(self.selected_rows)}/{num_rows}")
        self._updating_table = False

    def _on_table_cell_clicked(self, row: int, col: int) -> None:
        if self._updating_table:
            return
        num_in = len(self.input_names)
        if col == 0:
            if row in self.selected_rows:
                self.selected_rows.remove(row)
            else:
                self.selected_rows.add(row)
            self._refresh_table_rows()
            return

        if self.is_sequential_mode:
            if 2 <= col < 2 + num_in and 0 <= row < len(self.seq_steps):
                vname = self.input_names[col - 2]
                cur_bits, cur_note = self.seq_steps[row]
                updated_bits = dict(cur_bits)
                updated_bits[vname] = 1 - updated_bits.get(vname, 0)
                self.seq_steps[row] = (updated_bits, cur_note)
                self._recompute_seq_timeline(select_row=row)
            elif 0 <= row < len(self.seq_results):
                self.current_row = row
                self.live_seq_override = False
                sr = self.seq_results[row]
                self.live_seq_bits = dict(sr.input_bits)
                self.live_seq_signals = dict(sr.signal_values)
                self.render_current_state()
            return

        if col >= 2 + num_in:
            out_idx = col - (2 + num_in)
            if 0 <= out_idx < len(self.output_names):
                oname = self.output_names[out_idx]
                cur = self.table_outputs[oname][row].upper()
                self.table_outputs[oname][row] = "1" if cur == "0" else ("X" if cur == "1" else "0")
                self.current_row = row
                self.active_kmap_output = oname
                self._refresh_table_rows()
                self.resynthesize_and_render(sync_eq_box=True)

    def _on_table_row_changed(self, current_row: int, _cc: int, _pr: int, _pc: int) -> None:
        if self._updating_table or current_row < 0:
            return
        if current_row != self.current_row:
            self._cancel_all_push_timers()
            self.current_row = current_row
            if self.is_sequential_mode and 0 <= current_row < len(self.seq_results):
                self.live_seq_override = False
                sr = self.seq_results[current_row]
                self.live_seq_bits = dict(sr.input_bits)
                self.live_seq_signals = dict(sr.signal_values)
            self.render_current_state()

    def _select_rows_preset(self, mode: str) -> None:
        if self.is_sequential_mode:
            num_rows = len(self.seq_results)
            if mode == "all":
                self.selected_rows = set(range(num_rows))
            elif mode == "none":
                self.selected_rows = set()
            elif mode == "ones":
                first_out = self.output_names[0] if self.output_names else "Q"
                self.selected_rows = {
                    r for r, sr in enumerate(self.seq_results)
                    if sr.output_values.get(first_out, 0) == 1
                }
            self._refresh_table_rows()
            return

        num_rows = 1 << len(self.input_names)
        if mode == "all":
            self.selected_rows = set(range(num_rows))
        elif mode == "none":
            self.selected_rows = set()
        elif mode == "ones":
            self.selected_rows = {
                r for r in range(num_rows)
                if any(self.table_outputs[o][r] == "1" for o in self.output_names)
            }
        self._refresh_table_rows()

    def _set_gate_preset(self, gate_set: Set[str]) -> None:
        for gname, btn in self.gate_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(gname in gate_set)
            btn._refresh_label()
            btn.blockSignals(False)
        if not self.is_sequential_mode:
            self.resynthesize_and_render()

    def apply_equation_input(self) -> None:
        raw = self.eq_edit.toPlainText().strip()
        if is_netlist_text(raw):
            try:
                circ = parse_netlist_text(raw)
            except Exception as exc:
                QMessageBox.critical(self, "Kapı Netlist Hatası", str(exc))
                return
            self._load_sequential_circuit(circ, sync_netlist_box=False)
            self._set_status(f"✓ Kapı netlistinden '{circ.circuit_title}' devresi kuruldu!")
            return

        self._exit_sequential_mode()
        in_names = [x.strip() for x in self.in_names_edit.text().replace(";", ",").split(",") if x.strip()]
        if not (1 <= len(in_names) <= 6):
            QMessageBox.warning(self, "Giriş Değişkenleri", "Lütfen 1 ile 6 arasında giriş değişkeni belirtin.")
            return
        try:
            out_names, table = evaluate_equations_to_table(raw, in_names)
        except Exception as exc:
            QMessageBox.critical(self, "Denklem Hatası", str(exc))
            return

        self.input_names = in_names
        self.num_vars_combo.blockSignals(True)
        self.num_vars_combo.setCurrentIndex(len(in_names) - 1)
        self.num_vars_combo.blockSignals(False)

        self.output_names = out_names
        self.num_outs_combo.blockSignals(True)
        self.num_outs_combo.setCurrentIndex(len(out_names) - 1)
        self.num_outs_combo.blockSignals(False)
        self.out_names_edit.setText(", ".join(out_names))

        self.table_outputs = table
        if self.active_kmap_output not in out_names:
            self.active_kmap_output = out_names[0]
        self.selected_rows = set(range(1 << len(in_names)))
        self.current_row = 0
        self._rebuild_table_widget()
        self.resynthesize_and_render(sync_eq_box=False)

    # ==========================================================================
    # SENTEZ, KARNAUGH HARİTASI VE PRE-LAB RAPOR MOTORU
    # ==========================================================================

    def _sync_input_modes_and_pills(self) -> None:
        prev_vals = list(self.input_modes.values())
        fallback_mode = "push_button" if (prev_vals and all(m == "push_button" for m in prev_vals)) else "switch"
        self.input_modes = {
            v: (self.input_modes[v] if self.input_modes.get(v) in ("switch", "push_button") else fallback_mode)
            for v in self.input_names
        }
        self._rebuild_input_mode_pills()

    def _rebuild_input_mode_pills(self) -> None:
        while self.input_modes_grid.count():
            item = self.input_modes_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        for idx, vname in enumerate(self.input_names):
            m = self.input_modes.get(vname, "switch")
            is_pb = (m == "push_button")
            txt = f"{vname}: 🔘 Push + 1kΩ" if is_pb else f"{vname}: 🔀 SPDT"
            btn = QPushButton(txt)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setFixedHeight(30)
            btn.setToolTip(
                f"'{vname}' girişini SPDT Anahtar (+5V / GND) veya Push Button (+5V + 1 kΩ + GND) olarak değiştirir."
            )
            if is_pb:
                btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #059669,stop:1 #0d9488); "
                    "color: #ffffff; border: 1px solid #34d399; border-radius: 8px; font-weight: 700; font-size: 8.4pt; padding: 3px 8px; } "
                    "QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #10b981,stop:1 #14b8a6); }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #4f46e5,stop:1 #0284c7); "
                    "color: #ffffff; border: 1px solid #60a5fa; border-radius: 8px; font-weight: 700; font-size: 8.4pt; padding: 3px 8px; } "
                    "QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366f1,stop:1 #0ea5e9); }"
                )
            btn.clicked.connect(lambda _=False, vn=vname: self._toggle_single_input_mode(vn))
            self.input_modes_grid.addWidget(btn, idx // 2, idx % 2)

    def _toggle_single_input_mode(self, var_name: str) -> None:
        cur = self.input_modes.get(var_name, "switch")
        new_mode = "push_button" if cur == "switch" else "switch"
        self.input_modes[var_name] = new_mode
        self._rebuild_input_mode_pills()
        self._update_bom_label()
        self.render_current_state()
        lbl = "Push Button (+ 1 kΩ + GND)" if new_mode == "push_button" else "SPDT Anahtar (+5V / GND)"
        self._set_status(f"✓ '{var_name}' girişi {lbl} olarak ayarlandı!")

    def _set_all_input_modes(self, mode: str) -> None:
        self.input_modes = {v: mode for v in self.input_names}
        self._rebuild_input_mode_pills()
        self._update_bom_label()
        self.render_current_state()
        lbl = "Push Button (+ 1 kΩ + GND)" if mode == "push_button" else "SPDT Anahtar (+5V / GND)"
        self._set_status(f"✓ Tüm girişler {lbl} olarak ayarlandı!")

    def _update_bom_label(self) -> None:
        if self.circuit is None:
            return
        gate_parts = [f"{cnt}× {gt}" for gt, cnt in sorted(self.circuit.gate_counts.items())]
        spdt_cnt = sum(1 for v in self.input_names if self.input_modes.get(v, "switch") == "switch")
        pb_cnt = len(self.input_names) - spdt_cnt
        if spdt_cnt and pb_cnt:
            sw_lbl = f"{spdt_cnt} SPDT + {pb_cnt} Push Button"
        elif pb_cnt:
            sw_lbl = "Push Button + 1kΩ"
        else:
            sw_lbl = "SPDT Anahtar"
        self.lbl_bom.setText(
            f"Devre Özeti: {', '.join(gate_parts) if gate_parts else 'Doğrudan Hat'} "
            f"(Toplam {len(self.circuit.gates)} Kapı)   •   "
            f"{len(self.input_names)} Giriş ({sw_lbl})   •   "
            f"{len(self.output_names)} Çıkış (330Ω + LED + GND)"
        )

    def _get_render_options(self) -> RenderOptions:
        modes_copy = {v: self.input_modes.get(v, "switch") for v in self.input_names}
        default_comp = "push_button" if (modes_copy and all(m == "push_button" for m in modes_copy.values())) else "switch"
        led_col = self.led_color_combo.currentText().split()[0].strip() or "Sarı"
        return RenderOptions(
            input_component=default_comp,
            input_modes=modes_copy,
            led_color=led_col,
            animate_wires=self.sw_anim.isChecked(),
            show_simulide_chrome=self.sw_chrome.isChecked(),
            show_state_banner=self.sw_banner.isChecked(),
        )

    def resynthesize_and_render(self, sync_eq_box: bool = False) -> None:
        if self.is_sequential_mode and self.circuit is not None:
            self._update_bom_label()
            self._update_prelab_and_guide_browsers()
            self.render_current_state()
            return
        allowed = [g for g, btn in self.gate_buttons.items() if btn.isChecked()]
        max_fi = 2 if self.sw_two_input.isChecked() else None
        try:
            self.circuit = synthesize_from_truth_table(
                input_names=self.input_names,
                output_names=self.output_names,
                table_outputs=self.table_outputs,
                allowed_gates=allowed,
                max_fanin=max_fi,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Kapı Kısıtlaması Uyarısı", str(exc))
            return

        self._sync_input_modes_and_pills()

        # Ekran önizlemesi için hızlı 1.5x Retina keskinliğinde K-Map üret
        self.kmap_results = {}
        for oname in self.output_names:
            self.kmap_results[oname] = solve_and_render_kmap(
                self.input_names, oname, self.table_outputs[oname], output_scale=1.5
            )
        if self.active_kmap_output not in self.output_names:
            self.active_kmap_output = self.output_names[0]

        sop_str = "  ;  ".join(f"{k} = {v}" for k, v in self.circuit.minimized_equations.items())
        map_str = "  ;  ".join(f"{k} = {v}" for k, v in self.circuit.mapped_equations.items())
        self.lbl_sop_eq.setText(f"En Sade SOP:  {sop_str[:145]}{'...' if len(sop_str) > 145 else ''}")
        self.lbl_mapped_eq.setText(f"Seçilen Kapılarla:  {map_str[:145]}{'...' if len(map_str) > 145 else ''}")

        self._update_bom_label()

        if sync_eq_box:
            self.eq_edit.setPlainText("\n".join(f"{k} = {v}" for k, v in self.circuit.minimized_equations.items()))

        self._rebuild_kmap_output_pills()
        self._update_prelab_and_guide_browsers()
        self.render_current_state()
        self._render_active_kmap()

    def _rebuild_kmap_output_pills(self) -> None:
        while self.kmap_pills_lay.count():
            item = self.kmap_pills_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        for oname in self.output_names:
            is_sel = (oname == self.active_kmap_output)
            km = self.kmap_results.get(oname)
            grp_cnt = len(km.groups) if km else 0
            lbl = f"{oname} ({grp_cnt} Grup)" if len(self.output_names) <= 5 else oname
            btn = QPushButton(lbl)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            if is_sel:
                btn.setStyleSheet(
                    "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #6366f1,stop:1 #3b82f6); "
                    "color: #ffffff; border: none; border-radius: 8px; padding: 4px 11px; font-weight: 700; font-size: 8.5pt;"
                )
            else:
                btn.setStyleSheet(
                    "background-color: rgba(30,41,59,190); color: #cbd5e1; border: 1px solid rgba(148,163,184,35); "
                    "border-radius: 8px; padding: 4px 11px; font-weight: 600; font-size: 8.5pt;"
                )
            btn.clicked.connect(lambda _=False, o=oname: self._select_kmap_output(o))
            self.kmap_pills_lay.addWidget(btn)
        self.kmap_pills_lay.addStretch(1)

    def _select_kmap_output(self, out_name: str) -> None:
        self.active_kmap_output = out_name
        self._rebuild_kmap_output_pills()
        self._render_active_kmap()

    def _render_active_kmap(self) -> None:
        if self.is_sequential_mode:
            self.kmap_pil_image = None
            self.kmap_cell_hitboxes = {}
            self.kmap_canvas._placeholder = (
                "🔁 Ardışıl Devre / Flip-Flop Modu Aktif\n\n"
                "Flip-Flop ve Latch devrelerinde çıkış Q(t+1), önceki bellek durumuna Q(t) ve saat kenarına (CLK) bağlıdır.\n"
                "Adım adım durum geçiş tablosu ve kapı analizi için '📝 Pre-Lab Çözüm' veya '🔌 SimulIDE Devre Şeması' sekmesini kullanın."
            )
            self.kmap_canvas.set_pil_image(None)
            return
        self.kmap_canvas._placeholder = "Karnaugh Haritası Hazırlanıyor..."
        km = self.kmap_results.get(self.active_kmap_output)
        if km is None and self.output_names:
            km = self.kmap_results.get(self.output_names[0])
        if km is None:
            return
        self.kmap_pil_image = km.image
        self.kmap_cell_hitboxes = km.cell_hitboxes
        self.kmap_canvas.set_pil_image(km.image)

    def _hit_test_kmap(self, lx: float, ly: float) -> Optional[int]:
        if self.is_sequential_mode:
            return None
        for m_idx, (x0, y0, x1, y1) in self.kmap_cell_hitboxes.items():
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                return m_idx
        return None

    def _on_kmap_left_clicked(self, lx: float, ly: float) -> None:
        m_idx = self._hit_test_kmap(lx, ly)
        if m_idx is None:
            return
        oname = self.active_kmap_output
        cur = self.table_outputs[oname][m_idx].upper()
        self.table_outputs[oname][m_idx] = "1" if cur == "0" else ("X" if cur == "1" else "0")
        self.current_row = m_idx
        self._refresh_table_rows()
        self.resynthesize_and_render(sync_eq_box=True)

    def _on_kmap_right_clicked(self, lx: float, ly: float) -> None:
        m_idx = self._hit_test_kmap(lx, ly)
        if m_idx is None:
            return
        oname = self.active_kmap_output
        cur = self.table_outputs[oname][m_idx].upper()
        self.table_outputs[oname][m_idx] = "0" if cur == "X" else "X"
        self.current_row = m_idx
        self._refresh_table_rows()
        self.resynthesize_and_render(sync_eq_box=True)

    def _fill_active_kmap(self, val: str) -> None:
        if self.is_sequential_mode:
            return
        num_rows = 1 << len(self.input_names)
        self.table_outputs[self.active_kmap_output] = [val] * num_rows
        self._refresh_table_rows()
        self.resynthesize_and_render(sync_eq_box=True)

    def _build_full_prelab_report(self) -> str:
        if self.is_sequential_mode and self.circuit is not None:
            return build_sequential_prelab_report(self.circuit, self.seq_results)
        sections = [km.prelab_text for oname in self.output_names if (km := self.kmap_results.get(oname))]
        return "\n\n\n".join(sections)

    def _update_prelab_and_guide_browsers(self) -> None:
        if self.circuit is None:
            return
        opts = self._get_render_options()
        self._raw_guide_text = build_student_wiring_guide(
            self.circuit,
            input_mode=opts.input_component,
            resistor_ohms=opts.resistor_ohms,
            led_color=opts.led_color,
            input_modes=opts.input_modes,
        )
        self._raw_prelab_text = self._build_full_prelab_report()
        if self.is_sequential_mode:
            self._raw_latex_text = build_sequential_latex_table(
                self.circuit,
                self.seq_results,
                wrap_table_env=True,
            )
        else:
            self._raw_latex_text = build_truth_table_latex(
                self.input_names,
                self.output_names,
                self.table_outputs,
                minimized_equations=self.circuit.minimized_equations,
                wrap_table_env=True,
            )

        combined_prelab_and_latex = (
            self._raw_prelab_text
            + "\n\n========================================================================\n"
            + "   PRE-LAB & RAPOR İÇİN HAZIR LaTeX TABLOSU (tabular)\n"
            + "========================================================================\n"
            + self._raw_latex_text
        )
        self.prelab_browser.setHtml(_format_rich_report_html(combined_prelab_and_latex, "#6366f1"))
        self.guide_browser.setHtml(_format_rich_report_html(self._raw_guide_text, "#10b981"))

    def _copy_latex_table(self, wrap_env: bool = False) -> None:
        if self.is_sequential_mode and self.circuit is not None:
            ltx = build_sequential_latex_table(self.circuit, self.seq_results, wrap_table_env=wrap_env)
        else:
            eqs = self.circuit.minimized_equations if self.circuit else None
            ltx = build_truth_table_latex(
                self.input_names,
                self.output_names,
                self.table_outputs,
                minimized_equations=eqs,
                wrap_table_env=wrap_env,
            )
        QApplication.clipboard().setText(ltx)
        kind_str = "Tam LaTeX table" if wrap_env else "LaTeX tabular"
        self._set_status(f"✓ {kind_str} kodu panoya kopyalandı!")

    def _copy_prelab_derivation(self) -> None:
        if self._raw_prelab_text:
            QApplication.clipboard().setText(self._raw_prelab_text)
            self._set_status("✓ Pre-Lab K-Map çözümü panoya kopyalandı!")

    def _copy_wiring_guide(self) -> None:
        if self._raw_guide_text:
            QApplication.clipboard().setText(self._raw_guide_text)
            self._set_status("✓ 1→2→3 Kurulum rehberi panoya kopyalandı!")

    # ==========================================================================
    # SIMULIDE CANLI ŞEMA ÇİZİMİ VE ANAHTAR ETKİLEŞİMİ
    # ==========================================================================

    def _render_state_for_index(self, row_idx: int, scale: float) -> Tuple[Image.Image, Dict[str, Tuple[int, int, int, int]]]:
        assert self.circuit is not None
        opts = self._get_render_options()
        if self.is_sequential_mode:
            if self.live_seq_override and row_idx == self.current_row and self.live_seq_signals:
                res = render_circuit_state(
                    self.circuit,
                    row_idx,
                    opts,
                    output_scale=scale,
                    explicit_input_bits=self.live_seq_bits,
                    explicit_signals=self.live_seq_signals,
                    step_label="Canlı Durum",
                )
                return res.image, res.switch_hitboxes
            if 0 <= row_idx < len(self.seq_results):
                sr = self.seq_results[row_idx]
                res = render_circuit_state(
                    self.circuit,
                    row_idx,
                    opts,
                    output_scale=scale,
                    explicit_input_bits=sr.input_bits,
                    explicit_signals=sr.signal_values,
                    step_label=f"Adım #{row_idx:02d} — {sr.note}",
                )
                return res.image, res.switch_hitboxes
        res = render_circuit_state(self.circuit, row_idx, opts, output_scale=scale)
        return res.image, res.switch_hitboxes

    def render_current_state(self) -> None:
        if self.circuit is None:
            return
        self._update_prelab_and_guide_browsers()
        img, hitboxes = self._render_state_for_index(self.current_row, 1.5)
        self.current_pil_image = img
        self.current_hitboxes = hitboxes
        self.schematic_canvas.set_pil_image(img)

    def _cancel_all_push_timers(self) -> None:
        for tmr, _ in list(self._push_release_timers.values()):
            tmr.stop()
            tmr.deleteLater()
        self._push_release_timers.clear()

    def _get_live_input_bit(self, vname: str) -> int:
        if self.is_sequential_mode:
            if self.live_seq_bits and vname in self.live_seq_bits:
                return int(self.live_seq_bits[vname])
            if 0 <= self.current_row < len(self.seq_results):
                return int(self.seq_results[self.current_row].input_bits.get(vname, 0))
            return 0
        if vname not in self.input_names:
            return 0
        idx = self.input_names.index(vname)
        bit_pos = len(self.input_names) - 1 - idx
        return (self.current_row >> bit_pos) & 1

    def _apply_input_bit_value(self, vname: str, new_val: int) -> Dict[str, int]:
        if self.circuit is None or vname not in self.input_names:
            return {}
        val_clean = 1 if new_val else 0
        if self.is_sequential_mode:
            if not self.live_seq_bits:
                self.live_seq_bits = {v: self._get_live_input_bit(v) for v in self.input_names}
            self.live_seq_bits[vname] = val_clean
            new_sig, new_out = self.circuit.evaluate_state(
                self.live_seq_bits,
                prev_signals=self.live_seq_signals or None,
            )
            self.live_seq_signals = new_sig
            self.live_seq_override = True
            for r_i, (s_bits, _) in enumerate(self.seq_steps):
                if all(s_bits.get(k, 0) == self.live_seq_bits.get(k, 0) for k in self.input_names):
                    self.current_row = r_i
                    self._updating_table = True
                    self.table.selectRow(r_i)
                    self._updating_table = False
                    break
            self.render_current_state()
            return new_out

        idx = self.input_names.index(vname)
        bit_pos = len(self.input_names) - 1 - idx
        if val_clean == 1:
            self.current_row |= (1 << bit_pos)
        else:
            self.current_row &= ~(1 << bit_pos)
        self._updating_table = True
        self.table.selectRow(self.current_row)
        self._updating_table = False
        self.render_current_state()
        _, ovals = self.circuit.evaluate_state(
            {self.input_names[i]: (self.current_row >> (len(self.input_names) - 1 - i)) & 1 for i in range(len(self.input_names))}
        )
        return ovals

    def _release_push_button(self, vname: str, orig_val: int) -> None:
        entry = self._push_release_timers.pop(vname, None)
        if entry is not None:
            entry[0].stop()
            entry[0].deleteLater()
        if self.circuit is None or vname not in self.input_names:
            return
        new_out = self._apply_input_bit_value(vname, orig_val)
        out_txt = ", ".join(f"{k}={v}" for k, v in new_out.items())
        self._set_status(f"🔘 '{vname}' butonu bırakıldı ({vname}={orig_val})  →  {out_txt}")

    def _on_schematic_clicked(self, lx: float, ly: float) -> None:
        if self.circuit is None:
            return
        for vname in self.input_names:
            box = self.current_hitboxes.get(vname)
            if box and box[0] <= lx <= box[2] and box[1] <= ly <= box[3]:
                is_pb = (self.input_modes.get(vname, "switch") == "push_button")
                if is_pb:
                    # Push Button: Tıkla-bırak (momentary) — basınca değişir, 1.5 sn sonra orijinal durumuna döner!
                    if vname in self._push_release_timers:
                        tmr_old, orig_val = self._push_release_timers.pop(vname)
                        tmr_old.stop()
                        tmr_old.deleteLater()
                        self._release_push_button(vname, orig_val)
                    else:
                        orig_val = self._get_live_input_bit(vname)
                        pressed_val = 1 - orig_val
                        new_out = self._apply_input_bit_value(vname, pressed_val)
                        tmr = QTimer(self)
                        tmr.setSingleShot(True)
                        tmr.timeout.connect(lambda vn=vname, ov=orig_val: self._release_push_button(vn, ov))
                        self._push_release_timers[vname] = (tmr, orig_val)
                        tmr.start(1500)
                        out_txt = ", ".join(f"{k}={v}" for k, v in new_out.items())
                        self._set_status(
                            f"🔘 '{vname}' basıldı ({vname}={pressed_val}, 1.5 sn sonra bırakılacak)  →  {out_txt}",
                            "#38bdf8",
                        )
                else:
                    # SPDT Anahtar: Kalıcı (toggle) — tekrar tıklayana kadar konumunu korur
                    cur_val = self._get_live_input_bit(vname)
                    new_out = self._apply_input_bit_value(vname, 1 - cur_val)
                    if self.is_sequential_mode:
                        out_txt = ", ".join(f"{k}={v}" for k, v in new_out.items())
                        lock_warn = ""
                        if self.live_seq_bits.get("Pr", 1) == 0 or self.live_seq_bits.get("Cr", 1) == 0:
                            lock_warn = "  (⚠ Pr/Cr=0 aktif — J/K/CLK için 1 yap)"
                        self._set_status(f"🔀 {vname}={1 - cur_val}  →  {out_txt}{lock_warn}")
                break

    def _on_schematic_right_clicked(self, lx: float, ly: float) -> None:
        if self.circuit is None:
            return
        for vname in self.input_names:
            box = self.current_hitboxes.get(vname)
            if box and box[0] <= lx <= box[2] and box[1] <= ly <= box[3]:
                if vname in self._push_release_timers:
                    tmr_old, _ = self._push_release_timers.pop(vname)
                    tmr_old.stop()
                    tmr_old.deleteLater()
                self._toggle_single_input_mode(vname)
                break

    def _step_state(self, delta: int, absolute: bool = False) -> None:
        self._cancel_all_push_timers()
        num_rows = len(self.seq_results) if self.is_sequential_mode else (1 << len(self.input_names))
        if num_rows <= 0:
            return
        self.current_row = delta if absolute else ((self.current_row + delta) % num_rows)
        if self.is_sequential_mode and 0 <= self.current_row < len(self.seq_results):
            self.live_seq_override = False
            sr = self.seq_results[self.current_row]
            self.live_seq_bits = dict(sr.input_bits)
            self.live_seq_signals = dict(sr.signal_values)
        self._updating_table = True
        self.table.selectRow(self.current_row)
        self._updating_table = False
        self.render_current_state()

    def _toggle_autoplay(self) -> None:
        if self._autoplay_timer.isActive():
            self._autoplay_timer.stop()
            self.btn_autoplay.setText("▶ Otomatik Gez")
        else:
            self._autoplay_timer.start()
            self.btn_autoplay.setText("⏸ Durdur")

    # ==========================================================================
    # EKRAN GÖRÜNTÜSÜ (SS) OKUMA — CTRL+V VEYA DOSYADAN GEMINI VISION OCR
    # ==========================================================================

    def _smart_ctrl_v(self) -> None:
        cb = QGuiApplication.clipboard()
        qimg = cb.image()
        if not qimg.isNull():
            self.paste_screenshot_from_clipboard()
            return
        fw = QApplication.focusWidget()
        if isinstance(fw, QLineEdit):
            fw.paste()
        elif isinstance(fw, QPlainTextEdit):
            fw.paste()
        else:
            self.paste_screenshot_from_clipboard()

    def paste_screenshot_from_clipboard(self) -> None:
        try:
            clip = ImageGrab.grabclipboard()
        except Exception as exc:
            QMessageBox.warning(self, "Pano Hatası", f"Pano okunamadı: {exc}")
            return

        if isinstance(clip, Image.Image):
            self._process_ocr_image(clip)
        elif isinstance(clip, list) and clip:
            first = Path(clip[0])
            if first.is_file() and first.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
                self._process_ocr_image(Image.open(first))
            else:
                QMessageBox.information(self, "Görsel Bulunamadı", "Panoda bir ekran görüntüsü yok. Win+Shift+S ile SS alıp tekrar basın.")
        else:
            QMessageBox.information(self, "Görsel Bulunamadı", "Panoda ekran görüntüsü bulunamadı. Önce Win+Shift+S ile föyün SS'ini alın.")

    def upload_screenshot_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Föy / Doğruluk Tablosu / Karnaugh Haritası / Denklem Görseli Seçin",
            self.cfg.get("last_export_dir", str(Path.home() / "Desktop")),
            "Görsel Dosyaları (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path:
            return
        try:
            self._process_ocr_image(Image.open(path))
        except Exception as exc:
            QMessageBox.critical(self, "Görsel Hatası", f"Görsel açılamadı: {exc}")

    def _process_ocr_image(self, img: Image.Image) -> None:
        self._save_config()
        api_key = self.api_key_edit.text().strip()
        if not api_key:
            QMessageBox.warning(
                self,
                "API Anahtarı Gerekli",
                "Görselden otomatik tablo/K-Map/denklem okumak için sağ üstteki kutuya Gemini API anahtarınızı girin.",
            )
            return

        self._set_status("⏳ Föy SS okunuyor (AI)...", "#f59e0b")
        snap = img.copy()

        def worker():
            parsed, err = extract_logic_from_image(snap, api_key)
            self.ocrFinished.emit(parsed, err)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_ocr_result(self, parsed: Optional[dict], err: Optional[str]) -> None:
        if err or not isinstance(parsed, dict):
            self._set_status("⚠ Okuma hatası", "#ef4444")
            QMessageBox.warning(self, "SS Okuma Sonucu", err or "Görsel çözümlenemedi.")
            return

        # A) GÖRSELDE FLIP-FLOP / LATCH VEYA KAPI ŞEMASI (NETLIST) VARSA DOĞRUDAN ARDIŞIL SİMÜLASYONA AL!
        gates_list = parsed.get("gates")
        if isinstance(gates_list, list) and len(gates_list) >= 1:
            seq_ins = [str(x).strip() for x in (parsed.get("inputs") or []) if str(x).strip()] or ["J", "K", "CLK"]
            seq_outs = [str(x).strip() for x in (parsed.get("outputs") or []) if str(x).strip()] or ["Q", "Q'"]
            out_drvs = parsed.get("output_drivers") if isinstance(parsed.get("output_drivers"), dict) else {}
            title_str = str(parsed.get("title") or parsed.get("summary") or "Görselden Okunan Flip-Flop / Kapı Devresi")
            try:
                circ = build_circuit_from_netlist(
                    inputs=seq_ins,
                    outputs=seq_outs,
                    gates_spec=gates_list,
                    output_drivers=out_drvs,  # type: ignore[arg-type]
                    title=title_str,
                    force_sequential=(str(parsed.get("circuit_mode", "")).lower() == "sequential" or None),
                )
            except Exception as exc:
                QMessageBox.warning(self, "Şema Çözümleme Hatası", f"Kapı şeması okunurken hata oluştu: {exc}")
                return

            ocr_steps = parsed.get("test_sequence") if isinstance(parsed.get("test_sequence"), list) else None
            modes_hint = parsed.get("input_modes") if isinstance(parsed.get("input_modes"), dict) else None
            self._load_sequential_circuit(circ, ocr_steps=ocr_steps, input_modes_hint=modes_hint)
            self._switch_tab("schematic")
            summary = str(parsed.get("summary", title_str))[:46]
            self._set_status(f"✓ Flip-Flop / Şema tanındı: {summary}")
            return

        # B) KOMBİNASYONEL MOD (TRUTH TABLE / K-MAP / DENKLEM)
        self._exit_sequential_mode()
        in_vars = [str(x).strip() for x in (parsed.get("inputs") or []) if str(x).strip()][:6] or ["A", "B", "C"]
        out_vars = [str(x).strip() for x in (parsed.get("outputs") or []) if str(x).strip()][:MAX_OUTPUTS] or ["F"]

        allowed_from_ss = [str(g).upper() for g in (parsed.get("allowed_gates") or []) if str(g).upper() in ALL_GATE_TYPES]
        if allowed_from_ss:
            for gname, btn in self.gate_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(gname in allowed_from_ss)
                btn._refresh_label()
                btn.blockSignals(False)

        tt = parsed.get("truth_table") or {}
        eqs = parsed.get("equations") or []
        num_rows = 1 << len(in_vars)

        self.input_names = in_vars
        self.in_names_edit.setText(", ".join(in_vars))
        self.num_vars_combo.blockSignals(True)
        self.num_vars_combo.setCurrentIndex(len(in_vars) - 1)
        self.num_vars_combo.blockSignals(False)

        if isinstance(tt, dict) and any(isinstance(v, list) and len(v) == num_rows for v in tt.values()):
            new_table: Dict[str, List[str]] = {}
            valid_outs: List[str] = []
            for oname in out_vars:
                if oname in tt and len(tt[oname]) == num_rows:
                    valid_outs.append(oname)
                    new_table[oname] = [str(x).upper() if str(x).upper() in ("0", "1", "X") else "0" for x in tt[oname]]
            if not valid_outs:
                for k, v in list(tt.items())[:MAX_OUTPUTS]:
                    if isinstance(v, list) and len(v) == num_rows:
                        valid_outs.append(str(k))
                        new_table[str(k)] = [str(x).upper() if str(x).upper() in ("0", "1", "X") else "0" for x in v]

            self.output_names = valid_outs
            self.num_outs_combo.blockSignals(True)
            self.num_outs_combo.setCurrentIndex(len(valid_outs) - 1)
            self.num_outs_combo.blockSignals(False)
            self.out_names_edit.setText(", ".join(valid_outs))
            self.table_outputs = new_table
            self.active_kmap_output = valid_outs[0]
            self.selected_rows = set(range(num_rows))
            self.current_row = 0
            self._rebuild_table_widget()
            self.resynthesize_and_render(sync_eq_box=True)
        elif eqs:
            self.eq_edit.setPlainText("\n".join(str(e) for e in eqs[:MAX_OUTPUTS]))
            self.apply_equation_input()
        else:
            QMessageBox.warning(self, "Eksik Veri", "Görselde geçerli bir doğruluk tablosu, K-Map veya denklem bulunamadı.")
            self._set_status("")
            return

        summary = str(parsed.get("summary", "SS başarıyla aktarıldı!"))[:40]
        self._set_status(f"✓ {summary}")

    # ==========================================================================
    # 300+ DPI KAYIPSIZ PDF, 4K PNG, ZIP VE .sim1 DIŞA AKTARMA
    # ==========================================================================

    def copy_current_ss_to_clipboard(self) -> None:
        if self.circuit is None:
            return
        hi_img, _ = self._render_state_for_index(self.current_row, HI_DPI_EXPORT_SCALE)
        QApplication.clipboard().setImage(pil_to_qimage(hi_img))
        self._set_status(f"✓ Durum #{self.current_row:02d} yüksek çözünürlüklü olarak panoya kopyalandı!")

    def copy_current_kmap_to_clipboard(self) -> None:
        if self.is_sequential_mode:
            QMessageBox.information(self, "Ardışıl Devre Modu", "Flip-Flop modunda K-Map yerine Şema SS veya LaTeX Adım Tablosu kopyalayabilirsiniz.")
            return
        hi_km = solve_and_render_kmap(
            self.input_names,
            self.active_kmap_output,
            self.table_outputs[self.active_kmap_output],
            output_scale=HI_DPI_EXPORT_SCALE,
        ).image
        QApplication.clipboard().setImage(pil_to_qimage(hi_km))
        self._set_status(f"✓ '{self.active_kmap_output}' Karnaugh haritası (300-DPI) panoya kopyalandı!")

    def save_single_kmap_png(self) -> None:
        out_png, _ = QFileDialog.getSaveFileName(
            self,
            f"'{self.active_kmap_output}' Karnaugh Haritasını Kaydet (300-DPI PNG)",
            str(Path(self.cfg.get("last_export_dir", str(Path.home() / "Desktop"))) / f"KMap_{self.active_kmap_output}_{len(self.input_names)}Bit.png"),
            "PNG Görseli (*.png)",
        )
        if not out_png:
            return
        self.cfg["last_export_dir"] = str(Path(out_png).parent)
        self._save_config()
        hi_km = solve_and_render_kmap(
            self.input_names,
            self.active_kmap_output,
            self.table_outputs[self.active_kmap_output],
            output_scale=HI_DPI_EXPORT_SCALE,
        )
        hi_km.image.save(out_png, format="PNG")
        self._set_status(f"✓ KMap_{self.active_kmap_output}.png (300-DPI) kaydedildi!")

    def export_all_kmaps_bundle(self) -> None:
        base_dir = QFileDialog.getExistingDirectory(
            self,
            "Tüm Karnaugh Haritaları ve Pre-Lab Paketinin Kaydedileceği Klasörü Seçin",
            self.cfg.get("last_export_dir", str(Path.home() / "Desktop")),
        )
        if not base_dir:
            return
        self.cfg["last_export_dir"] = base_dir
        self._save_config()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        folder = Path(base_dir) / f"PreLab_Karnaugh_Paketi_{stamp}"
        folder.mkdir(parents=True, exist_ok=True)

        pdf_pages: List[Tuple[str, Image.Image]] = []
        for oname in self.output_names:
            hi_km = solve_and_render_kmap(
                self.input_names, oname, self.table_outputs[oname], output_scale=HI_DPI_EXPORT_SCALE
            )
            safe_name = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in oname)
            hi_km.image.save(folder / f"KMap_{safe_name}.png", format="PNG")
            pdf_pages.append((f"Karnaugh Map - {oname}", hi_km.image))

        pdf_pages.extend(
            render_prelab_summary_pages(
                f"Girişler: {', '.join(self.input_names)}  |  Çıkışlar: {', '.join(self.output_names)}",
                self._raw_prelab_text,
                self._raw_guide_text,
            )
        )

        if pdf_pages:
            save_lossless_highres_pdf(folder / "Tum_Karnaugh_ve_PreLab_300DPI.pdf", pdf_pages)

        (folder / "PreLab_Boolean_Cozum_Adimlari.txt").write_text(self._raw_prelab_text, encoding="utf-8")
        (folder / "Truth_Table_LaTeX.tex").write_text(getattr(self, "_raw_latex_text", ""), encoding="utf-8")
        self._set_status(f"✓ {len(self.output_names)} K-Map + 300-DPI PDF paketi kaydedildi!")
        if os.name == "nt" and folder.is_dir():
            os.startfile(str(folder))

    def _sorted_target_rows(self) -> List[int]:
        rows = sorted(self.selected_rows)
        if not rows:
            QMessageBox.warning(self, "Durum Seçilmedi", "Lütfen ortadaki tablodan en az bir satırı ('SS' sütunu ☑) seçin.")
        return rows

    def export_selected_screenshots(self) -> None:
        if self.circuit is None:
            return
        rows = self._sorted_target_rows()
        if not rows:
            return

        base_dir = QFileDialog.getExistingDirectory(
            self,
            "Simülasyon SS + K-Map + 300-DPI PDF Paketinin Kaydedileceği Klasörü Seçin",
            self.cfg.get("last_export_dir", str(Path.home() / "Desktop")),
        )
        if not base_dir:
            return
        self.cfg["last_export_dir"] = base_dir
        self._save_config()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_folder = Path(base_dir) / f"LogicLab_Paket_{stamp}"
        out_folder.mkdir(parents=True, exist_ok=True)

        opts = self._get_render_options()
        circuit_snap = self.circuit
        is_seq_snap = self.is_sequential_mode
        seq_res_snap = list(self.seq_results)
        table_snap = {k: list(v) for k, v in self.table_outputs.items()}
        prelab_snap = self._raw_prelab_text
        guide_snap = self._raw_guide_text
        latex_snap = getattr(self, "_raw_latex_text", "")

        self.btn_export_zip.setEnabled(False)
        self.btn_export_zip.setText("⏳ 300-DPI SS'ler, Rapor ve PDF Üretiliyor...")

        def worker():
            try:
                rendered_imgs: List[Image.Image] = []
                saved_files: List[Path] = []
                pdf_pages: List[Tuple[str, Image.Image]] = []
                num_in = len(circuit_snap.input_names)

                # 1) Kombinasyonel modda tüm çıkışların 300-DPI Karnaugh Haritaları
                if not is_seq_snap:
                    for oname in circuit_snap.output_names:
                        hi_km = solve_and_render_kmap(
                            circuit_snap.input_names, oname, table_snap[oname], output_scale=HI_DPI_EXPORT_SCALE
                        )
                        safe_o = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in oname)
                        kp = out_folder / f"KMap_{safe_o}.png"
                        hi_km.image.save(kp, format="PNG")
                        saved_files.append(kp)
                        pdf_pages.append((f"Karnaugh Map - {oname}", hi_km.image))

                # 2) Pre-Lab ve Kurulum Özeti Görsel Rapor Sayfaları
                pdf_pages.extend(
                    render_prelab_summary_pages(
                        f"Girişler: {', '.join(circuit_snap.input_names)}  |  Çıkışlar: {', '.join(circuit_snap.output_names)}",
                        prelab_snap,
                        guide_snap,
                    )
                )

                # 3) Seçili her satırın / adımın 300-DPI SimulIDE simülasyon SS'i
                for r in rows:
                    if is_seq_snap and 0 <= r < len(seq_res_snap):
                        sr = seq_res_snap[r]
                        res = render_circuit_state(
                            circuit_snap,
                            r,
                            opts,
                            output_scale=HI_DPI_EXPORT_SCALE,
                            explicit_input_bits=sr.input_bits,
                            explicit_signals=sr.signal_values,
                            step_label=f"Adım #{r:02d} — {sr.note}",
                        )
                        bits_str = "".join(str(sr.input_bits.get(v, 0)) for v in circuit_snap.input_names)
                        ovals = sr.output_values
                        prefix_lbl = "Adim"
                        page_lbl = f"Seq Step #{r:02d} ({bits_str}) - {sr.note}"
                    else:
                        res = render_circuit_state(circuit_snap, r, opts, output_scale=HI_DPI_EXPORT_SCALE)
                        bits_str = format(r, f"0{num_in}b")
                        _, ovals = circuit_snap.evaluate_state(
                            {circuit_snap.input_names[i]: (r >> (num_in - 1 - i)) & 1 for i in range(num_in)}
                        )
                        prefix_lbl = "Durum"
                        page_lbl = f"State #{r:02d} ({bits_str})"

                    out_tag = "_".join(
                        f"{k.replace(chr(39), 'n')}{v}" for k, v in list(ovals.items())[:4]
                    )
                    if len(ovals) > 4:
                        out_tag += f"_+{len(ovals) - 4}out"
                    fname = f"{prefix_lbl}_{r:02d}_{bits_str}_{out_tag}.png"
                    fpath = out_folder / fname
                    res.image.save(fpath, format="PNG")
                    rendered_imgs.append(res.image)
                    saved_files.append(fpath)
                    pdf_pages.append((page_lbl, res.image))

                # 4) 4K Özet Paftası + Kayıpsız 300-DPI PDF Raporu
                sheet = create_contact_sheet(rendered_imgs, cols=2 if len(rendered_imgs) > 1 else 1)
                sheet_path = out_folder / "_Toplu_Simulasyon_Paftasi_4K.png"
                sheet.save(sheet_path, format="PNG")
                saved_files.append(sheet_path)

                pdf_path = out_folder / "_LogicLab_Tam_Rapor_300DPI.pdf"
                save_lossless_highres_pdf(pdf_path, pdf_pages)
                saved_files.append(pdf_path)

                # 5) TXT Rehberler ve .sim1 Dosyası
                pre_path = out_folder / "PreLab_Karnaugh_ve_Boolean_Cozum.txt"
                pre_path.write_text(prelab_snap, encoding="utf-8")
                saved_files.append(pre_path)

                guide_path = out_folder / "Devre_Kurulum_Rehberi_1_2_3.txt"
                guide_path.write_text(guide_snap, encoding="utf-8")
                saved_files.append(guide_path)

                sim1_path = out_folder / "devre_semasi.sim1"
                sim1_path.write_text(export_simulide_sim1(circuit_snap, opts), encoding="utf-8")
                saved_files.append(sim1_path)

                ltx_path = out_folder / "Truth_Table_LaTeX.tex"
                ltx_path.write_text(latex_snap, encoding="utf-8")
                saved_files.append(ltx_path)

                # 6) ZIP Arşivi
                zip_path = out_folder / f"LogicLab_Tam_Paket_{len(rows)}_Durum.zip"
                with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for fp in saved_files:
                        zf.write(fp, fp.name)

                self.exportFinished.emit(True, str(out_folder), len(rows))
            except Exception as exc:
                self.exportFinished.emit(False, str(exc), 0)

        threading.Thread(target=worker, daemon=True).start()

    def _on_export_finished(self, ok: bool, info: str, count: int) -> None:
        self.btn_export_zip.setEnabled(True)
        self.btn_export_zip.setText("📸 Tüm Paketi Kaydet (SS + K-Map + Pre-Lab + ZIP)")
        if ok:
            self._set_status(f"✓ {count} durum + K-Map + 300-DPI PDF paketi hazır!")
            if os.name == "nt" and os.path.isdir(info):
                os.startfile(info)
        else:
            QMessageBox.critical(self, "Dışa Aktarma Hatası", info)

    def export_pdf_report(self) -> None:
        if self.circuit is None:
            return
        rows = self._sorted_target_rows()
        if not rows:
            return

        default_pdf = str(
            Path(self.cfg.get("last_export_dir", str(Path.home() / "Desktop")))
            / f"LogicLab_300DPI_Rapor_{len(rows)}_Durum.pdf"
        )
        out_pdf, _ = QFileDialog.getSaveFileName(
            self,
            "300-DPI Kayıpsız PDF Raporunu Kaydet (K-Map + Pre-Lab + Simülasyon)",
            default_pdf,
            "PDF Dosyası (*.pdf)",
        )
        if not out_pdf:
            return
        self.cfg["last_export_dir"] = str(Path(out_pdf).parent)
        self._save_config()

        self._set_status("⏳ 300-DPI Kayıpsız PDF üretiliyor...", "#f59e0b")
        QApplication.processEvents()

        opts = self._get_render_options()
        pages: List[Tuple[str, Image.Image]] = []

        # 1) Kombinasyonel modda tüm çıkışların 300-DPI K-Map sayfaları
        if not self.is_sequential_mode:
            for oname in self.output_names:
                hi_km = solve_and_render_kmap(
                    self.input_names, oname, self.table_outputs[oname], output_scale=HI_DPI_EXPORT_SCALE
                )
                pages.append((f"Karnaugh Map - {oname}", hi_km.image))

        # 2) Pre-Lab Çözüm & 1->2->3 Kurulum Sayfaları
        pages.extend(
            render_prelab_summary_pages(
                f"Girişler: {', '.join(self.input_names)}  |  Çıkışlar: {', '.join(self.output_names)}",
                self._raw_prelab_text,
                self._raw_guide_text,
            )
        )

        # 3) Seçili tüm simülasyon durumları / adımları (300-DPI)
        num_in = len(self.input_names)
        for r in rows:
            if self.is_sequential_mode and 0 <= r < len(self.seq_results):
                sr = self.seq_results[r]
                bits_str = "".join(str(sr.input_bits.get(v, 0)) for v in self.input_names)
                hi_img, _ = self._render_state_for_index(r, HI_DPI_EXPORT_SCALE)
                pages.append((f"Seq Step #{r:02d} ({bits_str}) - {sr.note}", hi_img))
            else:
                bits_str = format(r, f"0{num_in}b")
                hi_sch = render_circuit_state(self.circuit, r, opts, output_scale=HI_DPI_EXPORT_SCALE)
                pages.append((f"Simulation State #{r:02d} ({bits_str})", hi_sch.image))

        save_lossless_highres_pdf(out_pdf, pages)
        self._set_status(f"✓ {len(pages)} sayfalık 300-DPI Kayıpsız PDF kaydedildi!")
        if os.name == "nt" and os.path.exists(out_pdf):
            os.startfile(out_pdf)

    def export_sim1_file(self) -> None:
        if self.circuit is None:
            return
        default_sim = str(
            Path(self.cfg.get("last_export_dir", str(Path.home() / "Desktop"))) / "logic_lab_circuit.sim1"
        )
        out_sim, _ = QFileDialog.getSaveFileName(
            self,
            "SimulIDE (.sim1) Devre Dosyasını Kaydet",
            default_sim,
            "SimulIDE Devre Şeması (*.sim1)",
        )
        if not out_sim:
            return
        xml_txt = export_simulide_sim1(self.circuit, self._get_render_options())
        Path(out_sim).write_text(xml_txt, encoding="utf-8")
        self._set_status("✓ .sim1 şema dosyası kaydedildi!")

    def closeEvent(self, event) -> None:
        self._autoplay_timer.stop()
        self._cancel_all_push_timers()
        self._save_config()
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STUDIO_QSS)
    win = LogicLabStudioWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
