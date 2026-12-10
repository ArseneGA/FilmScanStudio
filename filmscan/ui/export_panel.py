"""Module Export : options, lot, pellicule entière, planche-contact."""
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QObject
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QSpinBox, QLineEdit,
                               QRadioButton, QCheckBox, QProgressBar, QFileDialog, QButtonGroup, QScrollArea, QMessageBox)
from ..core.export import ExportOptions, export_photo, contact_sheet
from ..core.pipeline import Source, render
from . import theme
from .tasks import TaskRunner
from .i18n import tr


class _Job(QObject):
    """Progression d'un export : émise depuis le fil de travail, reçue dans le fil Qt."""
    progress = Signal(int, int, str)


class ExportCancelled(Exception):
    pass


class ExportPanel(QWidget):
    def __init__(self, lib, get_ids, get_roll_id):
        super().__init__(); self.setObjectName("panel"); self.lib, self.get_ids, self.get_roll_id = lib, get_ids, get_roll_id
        sc = QScrollArea(); sc.setWidgetResizable(True); outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(sc)
        body = QWidget(); v = QVBoxLayout(body); v.setContentsMargins(10, 8, 10, 12); sc.setWidget(body)
        def h(t):
            l = QLabel(tr(t).upper()); l.setObjectName("h"); l.setContentsMargins(0, 10, 0, 2); v.addWidget(l)
        h("Export")
        self.kind = QButtonGroup(self)
        for i, (k, t) in enumerate((("positive", "Positif"), ("negative", "Négatif brut"), ("both", "Les deux"))):
            r = QRadioButton(tr(t)); r.setProperty("k", k); self.kind.addButton(r, i); v.addWidget(r)
            if i == 0: r.setChecked(True)
        h("Format")
        self.fmt = QComboBox()
        for k, t in (("tiff16", "TIFF 16 bits par canal (sans perte)"), ("tiff8", "TIFF 8 bits"), ("png16", "PNG 16 bits"),
                     ("png8", "PNG 8 bits"), ("jpeg", "JPEG")):
            self.fmt.addItem(t, k)
        v.addWidget(self.fmt)
        self.q = QSpinBox(); self.q.setRange(10, 100); self.q.setValue(95); self.q.setPrefix(tr("Qualité JPEG") + " : "); v.addWidget(self.q)
        self.comp = QCheckBox("Compression sans perte (TIFF)"); self.comp.setChecked(True); v.addWidget(self.comp)
        h("Côté long (px)")
        self.size = QSpinBox(); self.size.setRange(0, 20000); self.size.setSpecialValueText(tr("Natif")); v.addWidget(self.size)
        self.icc = QCheckBox("Intégrer le profil colorimétrique (sRGB)"); self.icc.setChecked(True); v.addWidget(self.icc)
        self.meta = QCheckBox("Métadonnées + fichier .json des réglages"); self.meta.setChecked(True); v.addWidget(self.meta)
        h("Nommage")
        self.name = QLineEdit("{roll}_{n:03d}_{name}"); v.addWidget(self.name)
        t = QLabel("Variables : {roll} {n} {name} {frame} {date}"); t.setStyleSheet(f"color:{theme.MUTED};font-size:11px"); v.addWidget(t)
        self.start = QSpinBox(); self.start.setRange(0, 99999); self.start.setValue(1); self.start.setPrefix("Début : "); v.addWidget(self.start)
        h("Dossier")
        self.dest = QLineEdit(); self.dest.setPlaceholderText("Par défaut : <pellicule>/EXPORTS"); v.addWidget(self.dest)
        b = QPushButton(tr("Dossier") + "…"); b.clicked.connect(self._choose); v.addWidget(b)
        h("Portée")
        self.scope = QComboBox()
        for k, t in (("sel", "Photos sélectionnées"), ("roll", "Pellicule entière")):
            self.scope.addItem(t, k)
        v.addWidget(self.scope)
        self.go = QPushButton(tr("Exporter")); self.go.setObjectName("primary"); self.go.clicked.connect(self.run_export); v.addWidget(self.go)
        self.stop = QPushButton(tr("Annuler l'export")); self.stop.setEnabled(False); self.stop.clicked.connect(self.cancel_export)
        v.addWidget(self.stop)
        self.cs = QPushButton(tr("Planche-contact")); self.cs.clicked.connect(self.run_contact); v.addWidget(self.cs)
        self.prog = QProgressBar(); self.prog.setTextVisible(False); v.addWidget(self.prog)
        self.msg = QLabel(""); self.msg.setWordWrap(True); self.msg.setStyleSheet(f"color:{theme.MUTED}"); v.addWidget(self.msg)
        self.honest = QLabel("Un export 16 bits n'ajoute pas d'information : la profondeur réelle d'acquisition est inscrite "
                             "dans les métadonnées et le fichier .json."); self.honest.setWordWrap(True)
        self.honest.setStyleSheet(f"color:{theme.MUTED};font-size:11px"); v.addWidget(self.honest)
        v.addStretch(); self.tasks = TaskRunner(1); self._token = None; self._job = None
        self.last_result: dict | None = None     # {"files": [...], "cancelled": bool, "error": str}

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, tr("Dossier"))
        if d: self.dest.setText(d)

    def options(self) -> ExportOptions:
        return ExportOptions(fmt=self.fmt.currentData(), kind=self.kind.checkedButton().property("k"),
                             resize_long=self.size.value() or None, jpeg_quality=self.q.value(), embed_icc=self.icc.isChecked(),
                             compression="zlib" if self.comp.isChecked() else "none", metadata=self.meta.isChecked(),
                             naming=self.name.text() or "{roll}_{n:03d}_{name}", start_number=self.start.value(),
                             dest=self.dest.text())

    def _ids(self):
        if self.scope.currentData() == "roll":
            return [p["id"] for p in self.lib.photos(self.get_roll_id())]
        return self.get_ids()

    def busy(self) -> bool:
        return self._token is not None

    def cancel_export(self):
        """Annulation : la photo en cours se termine (fichier complet), les suivantes ne sont pas exportées."""
        if self._token is not None:
            self._token.cancel(); self.msg.setText("Annulation… (la photo en cours se termine)")

    def run_export(self):
        if self.busy():
            return
        ids = self._ids()
        if not ids:
            self.msg.setText("Aucune photo à exporter."); return
        try:
            self.name.text().format(roll="r", n=1, name="n", frame=1, date="d")
        except Exception:
            QMessageBox.warning(self, "Nommage", "Modèle de nommage invalide."); return
        opt = self.options(); job = _Job(); self._job = job
        job.progress.connect(lambda i, n, s: (self.prog.setMaximum(n), self.prog.setValue(i), self.msg.setText(s)))
        # lectures SQLite dans le fil principal (la connexion n'est pas partageable entre fils)
        items = []
        for pid in ids:
            row = self.lib.get_photo(pid)
            items.append((row, self.lib.get_roll(row["roll_id"]), self.lib.get_recipe(pid)))

        def work(token):
            outs, dest = [], None
            for k, (row, roll, recipe) in enumerate(items):
                if token.cancelled:
                    return {"files": outs, "cancelled": True, "dest": str(dest or ""), "n": len(ids), "done": k}
                dest = Path(opt.dest) if opt.dest else Path(roll["folder"]) / "EXPORTS"
                job.progress.emit(k, len(ids), f"{row['name']}…")
                outs += [str(o) for o in export_photo(row, recipe, roll, opt, opt.start_number + k, dest)]
            job.progress.emit(len(ids), len(ids), "")
            return {"files": outs, "cancelled": False, "dest": str(dest), "n": len(ids), "done": len(ids)}

        self.go.setEnabled(False); self.stop.setEnabled(True); self.last_result = None
        self._token = self.tasks.submit(work, self._export_done, self._export_failed, pass_token=True)

    def _export_done(self, r):
        self._token = None; self.go.setEnabled(True); self.stop.setEnabled(False); self.last_result = r
        if r["cancelled"]:
            self.msg.setText(f"Export annulé : {r['done']}/{r['n']} photo(s) exportée(s), {len(r['files'])} fichier(s) complet(s).")
        else:
            self.msg.setText(f"{len(r['files'])} fichier(s) écrit(s) dans {r['dest']}")

    def _export_failed(self, tb):
        self._token = None; self.go.setEnabled(True); self.stop.setEnabled(False)
        self.last_result = {"files": [], "cancelled": False, "error": tb}
        self.msg.setText("Erreur : " + tb.strip().splitlines()[-1])

    def shutdown(self, timeout_ms: int = 60000) -> bool:
        """Fermeture : l'export en cours s'arrête après la photo courante (jamais de fichier tronqué)."""
        return self.tasks.shutdown(timeout_ms)

    def run_contact(self):
        ids = self._ids()
        if not ids: return
        dest_txt = self.dest.text()
        rows = [(self.lib.get_photo(pid), self.lib.get_recipe(pid)) for pid in ids]
        roll = self.lib.get_roll(rows[0][0]["roll_id"])

        def work():
            items = []
            for row, recipe in rows:
                s = Source(row["raw_path"], 400)
                items.append((row["name"], render(s.preview(), recipe, s.long_side).image))
            dest = Path(dest_txt) if dest_txt else Path(roll["folder"]) / "EXPORTS"
            dest.mkdir(parents=True, exist_ok=True)
            return contact_sheet(items, dest / f"{roll['name']}_planche", title=f"{roll['name']}  {roll.get('date') or ''}", jpeg=False)
        self.tasks.submit(work, lambda p: self.msg.setText(f"Planche-contact : {p}"),
                          lambda tb: self.msg.setText("Erreur : " + tb.strip().splitlines()[-1]))
