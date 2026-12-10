"""Comparaison des trois méthodes de conversion."""
from __future__ import annotations
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget
from PySide6.QtGui import QPixmap
from ..core.convert import convert_all_methods, resolve_type
from ..core.develop import develop
from ..core.geometry import apply_geometry
from .session import to_qimage

NAMES = {"density": "Densité", "levels": "Niveaux par canal", "ratio": "Rapport simple"}


class CompareDialog(QDialog):
    def __init__(self, parent, session):
        super().__init__(parent); self.setWindowTitle("Comparer les méthodes de conversion"); self.s = session
        l = QVBoxLayout(self); row = QHBoxLayout(); l.addLayout(row)
        r = session.recipe
        neg = apply_geometry(session.source.preview_at(700), r.geometry)
        outs = convert_all_methods(neg, r.convert)
        for m, img in outs.items():
            col = QVBoxLayout(); w = QWidget(); w.setLayout(col)
            im = develop(img, r.develop, 0.4)
            lab = QLabel(); lab.setPixmap(QPixmap.fromImage(to_qimage(im)).scaled(420, 420, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            col.addWidget(lab); col.addWidget(QLabel(NAMES[m]))
            b = QPushButton("Utiliser cette méthode"); b.clicked.connect(lambda _c, m=m: self.use(m)); col.addWidget(b); row.addWidget(w)

    def use(self, m):
        self.s.mutate(lambda r: setattr(r.convert, "method", m)); self.accept()
