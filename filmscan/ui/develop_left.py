"""Panneau de gauche du module Développement : préréglages, copier/coller, synchronisation."""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QInputDialog, QMessageBox, QMenu)
from . import theme
from .i18n import tr
from ..library import presets as P


class DevelopLeft(QWidget):
    def __init__(self, session, get_selection, get_roll_id):
        super().__init__(); self.setObjectName("panel"); self.s, self.get_sel, self.get_roll = session, get_selection, get_roll_id
        v = QVBoxLayout(self); v.setContentsMargins(10, 8, 10, 8)
        h = QLabel(tr("Préréglages").upper()); h.setObjectName("h"); v.addWidget(h)
        self.list = QListWidget(); v.addWidget(self.list, 1)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu); self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemDoubleClicked.connect(lambda _: self.apply(False))
        note = QLabel(P.NOTE); note.setWordWrap(True); note.setStyleSheet(f"color:{theme.MUTED};font-size:11px"); v.addWidget(note)
        r = QHBoxLayout()
        a = QPushButton("Appliquer"); a.clicked.connect(lambda: self.apply(False))
        a2 = QPushButton("À la sélection"); a2.clicked.connect(lambda: self.apply(True))
        r.addWidget(a); r.addWidget(a2); v.addLayout(r)
        r = QHBoxLayout(); sv = QPushButton("Enregistrer…"); sv.clicked.connect(self.save)
        dl = QPushButton(tr("Supprimer")); dl.clicked.connect(self.delete); r.addWidget(sv); r.addWidget(dl); v.addLayout(r)
        h = QLabel("RÉGLAGES"); h.setObjectName("h"); h.setContentsMargins(0, 10, 0, 0); v.addWidget(h)
        for t, fn in (("Copier les réglages", self.s.copy_settings),
                      ("Coller sur la sélection", self.paste),
                      ("Synchroniser la pellicule", self.sync),
                      ("Réinitialiser", self.s.reset)):
            b = QPushButton(tr(t)); b.clicked.connect(fn); v.addWidget(b)
        self.reload()

    def reload(self):
        self.list.clear()
        for p in self.s.lib.presets():
            it = QListWidgetItem(p["name"] + ("" if p["builtin"] else "  ★")); it.setData(Qt.UserRole, p); self.list.addItem(it)

    def _sel_preset(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def apply(self, to_selection):
        p = self._sel_preset()
        if not p: return
        ids = self.get_sel() if to_selection else [self.s.photo_id]
        ids = [i for i in ids if i is not None]
        if ids: self.s.apply_preset_to(ids, p["data"])

    def paste(self):
        ids = self.get_sel() or ([self.s.photo_id] if self.s.photo_id else [])
        self.s.paste_settings(ids)

    def sync(self):
        rid = self.get_roll()
        if not self.s.clipboard: self.s.copy_settings()
        ids = [p["id"] for p in self.s.lib.photos(rid)]
        if QMessageBox.question(self, "Synchroniser", f"Appliquer les réglages de la photo courante aux {len(ids)} photos "
                                "de la pellicule ? (les réglages individuels seront remplacés)") == QMessageBox.Yes:
            self.s.paste_settings(ids)

    def save(self):
        n, ok = QInputDialog.getText(self, "Préréglage", "Nom du préréglage :")
        if ok and n.strip():
            try:
                self.s.lib.save_preset(n.strip(), P.partial_from_recipe(self.s.recipe)); self.reload()
            except ValueError as e:
                QMessageBox.warning(self, "Préréglage", str(e))

    def delete(self):
        p = self._sel_preset()
        if not p: return
        if p["builtin"]:
            QMessageBox.information(self, "Préréglage", "Les préréglages fournis ne peuvent pas être supprimés."); return
        if QMessageBox.question(self, tr("Supprimer"), f"Supprimer « {p['name']} » ?") == QMessageBox.Yes:
            self.s.lib.delete_preset(p["name"]); self.reload()

    def _menu(self, pos):
        m = QMenu(self); m.addAction("Appliquer", lambda: self.apply(False)); m.addAction("Appliquer à la sélection", lambda: self.apply(True))
        m.exec(self.list.mapToGlobal(pos))
