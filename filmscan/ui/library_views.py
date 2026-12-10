"""Modèle de photos, délégué de miniatures (grille / bande), panneau Bibliothèque."""
from __future__ import annotations
import time
from PySide6.QtCore import (Qt, QAbstractListModel, QModelIndex, QSize, Signal, QRect, QPoint, QMimeData, QUrl)
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QFont
from PySide6.QtWidgets import (QListView, QStyledItemDelegate, QAbstractItemView, QWidget, QVBoxLayout, QHBoxLayout,
                               QTreeWidget, QTreeWidgetItem, QPushButton, QLabel, QLineEdit, QFormLayout, QPlainTextEdit,
                               QSpinBox, QMessageBox, QInputDialog, QComboBox, QDateEdit, QScrollArea, QToolButton,
                               QFileDialog, QStyle)
from . import theme
from .i18n import tr

IdRole = Qt.UserRole + 1


class PhotoModel(QAbstractListModel):
    def __init__(self, lib, thumbs):
        super().__init__(); self.lib, self.thumbs = lib, thumbs; self.rows: list[dict] = []
        self.roll_id = None; self.search = ""; self.sort = "frame"; self.favs = False; self.negative = False
        thumbs.ready.connect(self._thumb_ready)

    def reload(self):
        self.beginResetModel()
        self.rows = self.lib.photos(self.roll_id, self.search, self.sort, self.favs)
        self.endResetModel()

    def refresh_row(self, pid):
        for i, r in enumerate(self.rows):
            if r["id"] == pid:
                self.rows[i] = self.lib.get_photo(pid); ix = self.index(i); self.dataChanged.emit(ix, ix)

    def _thumb_ready(self, pid):
        for i, r in enumerate(self.rows):
            if r["id"] == pid:
                ix = self.index(i); self.dataChanged.emit(ix, ix)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, ix, role=Qt.DisplayRole):
        if not ix.isValid(): return None
        r = self.rows[ix.row()]
        if role == Qt.DisplayRole: return r["name"]
        if role == IdRole: return r["id"]
        if role == Qt.DecorationRole: return self.thumbs.get(r, self.negative)
        if role == Qt.UserRole: return r
        return None

    def flags(self, ix):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, size=180, show_info=True):
        super().__init__(); self.size = size; self.show_info = show_info

    def sizeHint(self, opt, ix):
        return QSize(self.size, self.size + (40 if self.show_info else 6))

    def paint(self, p: QPainter, opt, ix):
        r = ix.data(Qt.UserRole); pm: QPixmap = ix.data(Qt.DecorationRole)
        rect = opt.rect.adjusted(4, 4, -4, -4)
        sel = bool(opt.state & QStyle.State_Selected)
        p.save(); p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(rect, QColor("#34404b") if sel else QColor("#202125"))
        box = QRect(rect.left() + 4, rect.top() + 4, rect.width() - 8, self.size - 12)
        if pm and not pm.isNull():
            s = pm.scaled(box.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap(box.left() + (box.width() - s.width()) // 2, box.top() + (box.height() - s.height()) // 2, s)
        else:
            p.setPen(QColor(theme.MUTED)); p.drawText(box, Qt.AlignCenter, "…")
        if self.show_info:
            f = QFont(p.font()); f.setPointSize(9); p.setFont(f)
            p.setPen(QColor(theme.TEXT)); fm = p.fontMetrics()
            p.drawText(rect.left() + 6, rect.bottom() - 22, fm.elidedText(r["name"], Qt.ElideMiddle, rect.width() - 12))
            p.setPen(QColor(theme.ACCENT)); p.drawText(rect.left() + 6, rect.bottom() - 6, "★" * r["rating"] + "☆" * (5 - r["rating"]))
        if r["favorite"]:
            p.setPen(QColor(theme.WARN)); p.drawText(rect.right() - 16, rect.top() + 16, "⚑")
        if r.get("demo"):
            p.fillRect(QRect(rect.left(), rect.top(), 34, 14), QColor(theme.WARN)); p.setPen(QColor("#111"))
            p.drawText(QRect(rect.left(), rect.top(), 34, 14), Qt.AlignCenter, "DÉMO")
        p.restore()


def make_view(model, size=180, strip=False) -> QListView:
    v = QListView(); v.setModel(model)
    v.setItemDelegate(ThumbDelegate(size, show_info=not strip))
    v.setSelectionMode(QAbstractItemView.ExtendedSelection)
    v.setUniformItemSizes(True); v.setDragEnabled(False)
    if strip:
        v.setFlow(QListView.LeftToRight); v.setWrapping(False); v.setFixedHeight(size + 22)
        v.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded); v.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    else:
        v.setViewMode(QListView.IconMode); v.setResizeMode(QListView.Adjust); v.setMovement(QListView.Static)
        v.setSpacing(2)
    v.setAcceptDrops(True)
    return v


class LibraryPanel(QWidget):
    """Gauche (module Bibliothèque) : projets, pellicules, métadonnées, import."""
    rollSelected = Signal(int)
    rollsChanged = Signal()
    importRequested = Signal()
    demoRequested = Signal()

    FIELDS = (("name", "Nom"), ("date", "Date"), ("camera", "Appareil photo"), ("lens", "Objectif"), ("film", "Type de film"),
              ("iso", "Sensibilité ISO"), ("developer", "Révélateur"), ("dilution", "Dilution"), ("dev_time", "Temps de développement"))

    def __init__(self, lib):
        super().__init__(); self.setObjectName("panel"); self.lib = lib; self.rid = None; self._load = False
        v = QVBoxLayout(self); v.setContentsMargins(10, 8, 10, 8)
        h = QLabel(tr("Pellicules").upper()); h.setObjectName("h"); v.addWidget(h)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True); v.addWidget(self.tree, 1)
        row = QHBoxLayout()
        for ic, tip, fn in (("plus", "Nouveau projet", self._new_project), ("library", "Nouvelle pellicule", self._new_roll),
                            ("trash", "Supprimer la pellicule", self._del_roll)):
            b = QToolButton(); b.setIcon(theme.icon(ic)); b.setToolTip(tr(tip)); b.clicked.connect(fn); row.addWidget(b)
        row.addStretch(); v.addLayout(row)
        imp = QPushButton(theme.icon("folder"), " " + tr("Importer…")); imp.clicked.connect(self.importRequested.emit); v.addWidget(imp)
        demo = QPushButton("Charger les images de démonstration"); demo.clicked.connect(self.demoRequested.emit); v.addWidget(demo)
        h2 = QLabel("MÉTADONNÉES DE LA PELLICULE"); h2.setObjectName("h"); h2.setContentsMargins(0, 8, 0, 0); v.addWidget(h2)
        form = QWidget(); fl = QFormLayout(form); fl.setContentsMargins(0, 0, 0, 0); self.edits = {}
        for k, lab in self.FIELDS:
            e = QSpinBox() if k == "iso" else QLineEdit()
            if k == "iso": e.setRange(0, 25600); e.setSingleStep(50)
            self.edits[k] = e; fl.addRow(tr(lab), e)
            (e.editingFinished if k != "iso" else e.valueChanged).connect(self._save_meta)
        self.notes = QPlainTextEdit(); self.notes.setFixedHeight(70); fl.addRow("Notes", self.notes)
        self.notes.textChanged.connect(self._save_meta)
        v.addWidget(form)
        self.tree.currentItemChanged.connect(self._on_item)
        self.reload()

    def reload(self, select=None):
        self.tree.blockSignals(True); self.tree.clear()
        first = None
        for p in self.lib.projects():
            it = QTreeWidgetItem([p["name"]]); it.setData(0, IdRole, ("p", p["id"])); self.tree.addTopLevelItem(it)
            for r in self.lib.rolls(p["id"]):
                c = QTreeWidgetItem([r["name"]]); c.setData(0, IdRole, ("r", r["id"])); it.addChild(c)
                first = first or c
                if select == r["id"] or (select is None and self.rid == r["id"]): first = c
            it.setExpanded(True)
        self.tree.blockSignals(False)
        if first:
            self.tree.setCurrentItem(first)

    def _on_item(self, cur, _prev):
        if not cur: return
        kind, i = cur.data(0, IdRole)
        if kind != "r":
            return
        self.rid = i; self._load = True
        roll = self.lib.get_roll(i)
        for k, e in self.edits.items():
            v = roll.get(k)
            e.setValue(int(v or 0)) if k == "iso" else e.setText(str(v or ""))
        self.notes.setPlainText(roll.get("notes") or ""); self._load = False
        self.rollSelected.emit(i)

    def _save_meta(self):
        if self._load or self.rid is None: return
        meta = {k: (e.value() if k == "iso" else e.text()) for k, e in self.edits.items()}
        meta["notes"] = self.notes.toPlainText()
        self.lib.update_roll(self.rid, **meta)

    def _new_project(self):
        n, ok = QInputDialog.getText(self, tr("Projet"), "Nom du projet :")
        if ok and n.strip():
            self.lib.add_project(n.strip()); self.reload(); self.rollsChanged.emit()

    def current_project(self):
        it = self.tree.currentItem()
        if it is None: return self.lib.projects()[0]["id"]
        k, i = it.data(0, IdRole)
        return i if k == "p" else self.lib.get_roll(i)["project_id"]

    def _new_roll(self):
        n, ok = QInputDialog.getText(self, tr("Nouvelle pellicule"), "Nom (laisser vide : Pellicule_00N) :")
        if not ok: return
        rid = self.lib.add_roll(self.current_project(), n.strip() or None)
        self.reload(rid); self.rollsChanged.emit()

    def _del_roll(self):
        if self.rid is None: return
        roll = self.lib.get_roll(self.rid)
        m = QMessageBox(self); m.setWindowTitle(tr("Supprimer")); m.setIcon(QMessageBox.Warning)
        m.setText(f"Retirer la pellicule « {roll['name']} » de la bibliothèque ?")
        m.setInformativeText("Les fichiers du dossier restent sur le disque, sauf si vous choisissez de les supprimer.")
        b1 = m.addButton("Retirer de la bibliothèque", QMessageBox.AcceptRole)
        b2 = m.addButton("Retirer ET supprimer les fichiers", QMessageBox.DestructiveRole)
        m.addButton(tr("Annuler"), QMessageBox.RejectRole); m.exec()
        c = m.clickedButton()
        if c in (b1, b2):
            if c is b2:
                ok = QMessageBox.question(self, "Confirmation", f"Supprimer définitivement le dossier\n{roll['folder']} ?\n"
                                          "Cela inclut les numérisations RAW.") == QMessageBox.Yes
                if not ok: return
            self.lib.delete_roll(self.rid, delete_files=(c is b2)); self.rid = None
            self.reload(); self.rollsChanged.emit()
