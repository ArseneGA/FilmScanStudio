"""Widgets réutilisables : curseur étiqueté, section repliable, étoiles, histogramme, éditeur de courbes."""
from __future__ import annotations
import numpy as np
from PySide6.QtCore import Qt, Signal, QPointF, QRectF, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QPainterPath
from PySide6.QtWidgets import (QWidget, QSlider, QLabel, QHBoxLayout, QVBoxLayout, QToolButton, QFrame,
                               QSizePolicy, QDoubleSpinBox)
from . import theme
from .i18n import tr


class LabeledSlider(QWidget):
    """Curseur avec valeur éditable ; double-clic = remise à zéro ; `committed` à la fin du geste."""
    changed = Signal(float)      # pendant le déplacement (aperçu rapide)
    committed = Signal(float)    # relâché (historique d'annulation, aperçu complet)

    def __init__(self, label: str, lo: float, hi: float, default: float = 0.0, step: float = 1.0, decimals: int = 0):
        super().__init__()
        self.lo, self.hi, self.default, self.step, self.dec = lo, hi, default, step, decimals
        self._block = False
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 2, 0, 2); lay.setSpacing(1)
        top = QHBoxLayout(); top.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel(tr(label)); self.lbl.setStyleSheet(f"color:{theme.MUTED}")
        self.val = QDoubleSpinBox(); self.val.setRange(lo, hi); self.val.setDecimals(decimals); self.val.setSingleStep(step)
        self.val.setButtonSymbols(QDoubleSpinBox.NoButtons); self.val.setFixedWidth(58); self.val.setAlignment(Qt.AlignRight)
        self.val.setStyleSheet("border:none;background:transparent;padding:0")
        top.addWidget(self.lbl); top.addStretch(); top.addWidget(self.val)
        self.sl = QSlider(Qt.Horizontal); self.sl.setRange(0, int(round((hi - lo) / step)))
        lay.addLayout(top); lay.addWidget(self.sl)
        self.sl.valueChanged.connect(self._on_slider)
        self.sl.sliderReleased.connect(lambda: self.committed.emit(self.value()))
        self.val.editingFinished.connect(self._on_spin)
        self.sl.mouseDoubleClickEvent = lambda e: self.reset()
        self.set_value(default)

    def value(self) -> float:
        return self.lo + self.sl.value() * self.step

    def set_value(self, v: float):
        self._block = True
        self.sl.setValue(int(round((min(max(v, self.lo), self.hi) - self.lo) / self.step)))
        self.val.setValue(v); self._block = False

    def reset(self):
        self.set_value(self.default); self.changed.emit(self.default); self.committed.emit(self.default)

    def _on_slider(self, _):
        v = self.value(); self.val.setValue(v)
        if self._block:
            return
        self.changed.emit(v)
        if not self.sl.isSliderDown():       # clavier / molette : commit immédiat
            self.committed.emit(v)

    def _on_spin(self):
        v = self.val.value(); self.set_value(v); self.changed.emit(v); self.committed.emit(v)


class Section(QWidget):
    """Section repliable (animation discrète)."""
    def __init__(self, title: str, expanded=True):
        super().__init__()
        self.setObjectName("section")
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        self.head = QToolButton(); self.head.setObjectName("flat"); self.head.setCheckable(True)
        self.head.setText(tr(title).upper()); self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setStyleSheet(f"QToolButton{{text-align:left;color:{theme.MUTED};font-size:11px;letter-spacing:1px;"
                                f"padding:8px 4px;border:none;border-top:1px solid {theme.BORDER}}}")
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.head.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow); self.head.setChecked(expanded)
        self.body = QWidget(); self.body_l = QVBoxLayout(self.body); self.body_l.setContentsMargins(4, 0, 4, 8)
        self.body_l.setSpacing(2)
        outer.addWidget(self.head); outer.addWidget(self.body)
        self.body.setVisible(expanded)
        self.head.toggled.connect(self._toggle)

    def _toggle(self, on):
        self.head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def add(self, w):
        self.body_l.addWidget(w); return w


class Stars(QWidget):
    changed = Signal(int)

    def __init__(self, value=0):
        super().__init__(); self.v = value; self.setFixedSize(90, 18); self.setCursor(Qt.PointingHandCursor)

    def set(self, v):
        self.v = v; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        for i in range(5):
            r = QRectF(i * 18 + 2, 2, 14, 14)
            c = QPointF(r.center()); path = QPainterPath()
            import math
            for k in range(10):
                rad = 7 if k % 2 == 0 else 3
                a = -math.pi / 2 + k * math.pi / 5
                pt = QPointF(c.x() + rad * math.cos(a), c.y() + rad * math.sin(a))
                path.moveTo(pt) if k == 0 else path.lineTo(pt)
            path.closeSubpath()
            p.setPen(QPen(QColor(theme.MUTED), 1)); p.setBrush(QColor(theme.ACCENT) if i < self.v else Qt.NoBrush)
            p.drawPath(path)

    def mousePressEvent(self, e):
        n = int(e.position().x() // 18) + 1
        self.v = 0 if n == self.v else min(5, n); self.update(); self.changed.emit(self.v)


class HistogramWidget(QWidget):
    """Histogramme luminance + RGB ; glisser à gauche = Noirs, au centre = Exposition, à droite = Blancs."""
    drag = Signal(str, float)          # ("blacks"|"ev"|"whites", delta normalisé)
    dragEnd = Signal()

    def __init__(self):
        super().__init__(); self.setFixedHeight(120); self.h = None; self.clip = (0.0, 0.0)
        self.show = {"lum": True, "r": True, "g": True, "b": True}; self.setMouseTracking(True)
        self._hover = None; self._last = None; self._zone = None

    def set_data(self, h, clip=(0, 0)):
        self.h = h; self.clip = clip; self.update()

    def paintEvent(self, _):
        p = QPainter(self); r = self.rect()
        p.fillRect(r, QColor(theme.BG))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        for i in range(1, 4):
            p.drawLine(r.width() * i // 4, 0, r.width() * i // 4, r.height())
        if self.h:
            mx = max(float(np.percentile(v[1:-1], 99.5)) if len(v) > 3 else 1 for v in self.h.values()) or 1
            cols = {"lum": QColor(200, 200, 200, 110), "r": QColor(220, 90, 80, 130),
                    "g": QColor(90, 200, 110, 130), "b": QColor(90, 140, 230, 130)}
            for k in ("lum", "r", "g", "b"):
                if k not in self.h or not self.show.get(k):
                    continue
                v = np.minimum(self.h[k] / mx, 1.0); n = len(v)
                poly = QPolygonF([QPointF(0, r.height())])
                for i, a in enumerate(v):
                    poly.append(QPointF(i * r.width() / (n - 1), r.height() - a * (r.height() - 4)))
                poly.append(QPointF(r.width(), r.height()))
                p.setPen(Qt.NoPen); p.setBrush(cols[k]); p.drawPolygon(poly)
        # indicateurs d'écrêtage
        p.setPen(Qt.NoPen)
        if self.clip[0] > 0.05:
            p.setBrush(QColor(80, 140, 255)); p.drawPolygon(QPolygonF([QPointF(2, 2), QPointF(14, 2), QPointF(2, 14)]))
        if self.clip[1] > 0.05:
            p.setBrush(QColor(255, 90, 80)); w = r.width()
            p.drawPolygon(QPolygonF([QPointF(w - 2, 2), QPointF(w - 14, 2), QPointF(w - 2, 14)]))
        if self._hover is not None:
            p.setPen(QPen(QColor(theme.TEXT), 1)); x = int(self._hover * r.width()); p.drawLine(x, 0, x, r.height())
            p.drawText(6, r.height() - 6, f"{int(self._hover * 255)}  ({self._hover * 100:.0f} %)")
        p.setPen(QPen(QColor(theme.BORDER), 1)); p.setBrush(Qt.NoBrush); p.drawRect(r.adjusted(0, 0, -1, -1))

    def mouseMoveEvent(self, e):
        self._hover = min(max(e.position().x() / self.width(), 0), 1)
        if self._last is not None and self._zone:
            dx = (e.position().x() - self._last) / self.width(); self._last = e.position().x()
            self.drag.emit(self._zone, dx)
        self.update()

    def leaveEvent(self, _):
        self._hover = None; self.update()

    def mousePressEvent(self, e):
        x = e.position().x() / self.width()
        self._zone = "blacks" if x < 0.33 else ("whites" if x > 0.66 else "ev"); self._last = e.position().x()

    def mouseReleaseEvent(self, _):
        if self._zone:
            self.dragEnd.emit()
        self._zone = None; self._last = None


class CurveEditor(QWidget):
    """Courbe monotone éditable : clic = point, glisser = déplacer, double-clic sur un point = supprimer."""
    changed = Signal(list)
    committed = Signal(list)

    CH = {"L": QColor(220, 220, 220), "R": QColor(230, 100, 90), "G": QColor(100, 200, 120), "B": QColor(100, 150, 235)}

    def __init__(self):
        super().__init__(); self.setFixedHeight(190); self.setMinimumWidth(190)
        self.pts = [[0.0, 0.0], [1.0, 1.0]]; self.ch = "L"; self.sel = None

    def set_curve(self, pts, ch):
        self.pts = [list(p) for p in pts]; self.ch = ch; self.update()

    def _map(self, p):
        r = self.rect().adjusted(6, 6, -6, -6)
        return QPointF(r.left() + p[0] * r.width(), r.bottom() - p[1] * r.height())

    def _unmap(self, pos):
        r = self.rect().adjusted(6, 6, -6, -6)
        return [min(max((pos.x() - r.left()) / r.width(), 0), 1), min(max((r.bottom() - pos.y()) / r.height(), 0), 1)]

    def paintEvent(self, _):
        from ..core.develop import curve_lut
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.BG))
        r = self.rect().adjusted(6, 6, -6, -6)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        for i in range(5):
            x = r.left() + i * r.width() / 4; y = r.top() + i * r.height() / 4
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom())); p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.drawLine(self._map([0, 0]), self._map([1, 1]))
        lut = curve_lut(self.pts, 256)
        path = QPainterPath(self._map([0, lut[0]]))
        for i in range(1, 256):
            path.lineTo(self._map([i / 255, lut[i]]))
        p.setPen(QPen(self.CH[self.ch], 1.6)); p.drawPath(path)
        p.setBrush(self.CH[self.ch])
        for q in self.pts:
            p.drawEllipse(self._map(q), 3.5, 3.5)

    def _hit(self, pos):
        for i, q in enumerate(self.pts):
            c = self._map(q)
            if (c - pos).manhattanLength() < 10:
                return i
        return None

    def mousePressEvent(self, e):
        i = self._hit(e.position())
        if i is None:
            q = self._unmap(e.position()); self.pts.append(q); self.pts.sort(); i = self.pts.index(q)
        self.sel = i; self.update()

    def mouseMoveEvent(self, e):
        if self.sel is None:
            return
        q = self._unmap(e.position()); i = self.sel
        lo = self.pts[i - 1][0] + 0.01 if i > 0 else 0.0
        hi = self.pts[i + 1][0] - 0.01 if i < len(self.pts) - 1 else 1.0
        if i == 0: hi = min(hi, 0.0 + 0.0001) if False else hi
        self.pts[i] = [min(max(q[0], lo), hi) if 0 < i < len(self.pts) - 1 else self.pts[i][0], q[1]]
        self.update(); self.changed.emit([list(x) for x in self.pts])

    def mouseReleaseEvent(self, _):
        if self.sel is not None:
            self.sel = None; self.committed.emit([list(x) for x in self.pts])

    def mouseDoubleClickEvent(self, e):
        i = self._hit(e.position())
        if i is not None and 0 < i < len(self.pts) - 1:
            del self.pts[i]; self.update(); self.committed.emit([list(x) for x in self.pts])
