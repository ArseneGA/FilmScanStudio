"""Module Numérisation : état du scanner, cadres, résolution, file d'attente, journal."""
from __future__ import annotations
import time
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QSpinBox, QCheckBox,
                               QProgressBar, QListWidget, QPlainTextEdit, QDialog, QToolButton, QGridLayout, QScrollArea)
from .. import paths
from ..driver import sane
from ..driver.worker import ScannerClient
from ..core.imageio import load_raw
from . import theme
from .i18n import tr
from .widgets import Section

PRESET_DPI = [300, 600, 1200, 2400, 2820]
NO_HOLDER_MSG = ("Aucun porte-film détecté par le scanner. Insérez le porte-film jusqu'en butée, refermez le volet, "
                 "attendez la fin du chargement (environ une minute), puis cliquez Détecter.")


class ScanController(QObject):
    """Pilote le worker, la file d'attente et l'import des numérisations dans la bibliothèque."""
    stateChanged = Signal()
    scanDone = Signal(int, str)          # photo_id, chemin
    previewDone = Signal(str)
    progress = Signal(float, str)
    message = Signal(str, str)           # niveau, texte
    log = Signal(str)

    def __init__(self, lib, demo=False):
        super().__init__()
        self.lib, self.demo = lib, demo
        paths.ensure_dirs()
        self.log_path = str(paths.LOG_DIR / ("scanner_demo.log" if demo else "scanner.log"))
        self.client = ScannerClient(self.log_path, demo=demo)
        self.devices: list = []; self.info: dict | None = None
        self.state = "deconnecte"      # deconnecte | detection | pret | occupe | erreur
        self.busy_op = None
        self.queue: list[dict] = []; self.cur_job = None; self.job_n = 0
        self.last_error = ""
        self.needs_power_cycle = False
        self.timer = QTimer(self); self.timer.setInterval(100); self.timer.timeout.connect(self._poll); self.timer.start()
        self.auto = QTimer(self); self.auto.setInterval(10000); self.auto.timeout.connect(self._auto_reconnect); self.auto.start()
        self.log_lines: list[str] = []
        self.validated = sane.load_validated()

    # ---------------- commandes
    def detect(self, manual: bool = True):
        if self.busy_op:
            return
        if manual:
            self.needs_power_cycle = False
        self.busy_op = "detect"; self.state = "detection"; self.stateChanged.emit(); self.client.send("detect")

    def _auto_reconnect(self):
        # après une erreur d'E/S, on n'insiste pas (cela bloque le scanner) : reprise manuelle seulement
        if self.needs_power_cycle:
            return
        if self.state in ("deconnecte", "erreur") and not self.busy_op and not self.queue and self.client.alive():
            self.detect(manual=False)

    def refresh_info(self):
        if self.devices and not self.busy_op:
            self.busy_op = "query"; self.client.send("query", self.devices[0][0])

    def start_scan(self, reqs: list[dict]):
        """reqs : [{frame, dpi, mode, out_path, roll_id, kind('scan'|'preview'), ...}]"""
        self.queue += reqs
        self._next()

    def _next(self):
        if self.busy_op or not self.queue or not self.devices:
            if not self.devices and self.queue:
                self.message.emit("err", "Aucun scanner connecté."); self.queue.clear()
            return
        if self.info and self.info.get("holder_absent"):
            self.queue.clear(); self.last_error = NO_HOLDER_MSG
            self.message.emit("err", NO_HOLDER_MSG); self.stateChanged.emit()
            return
        job = self.queue.pop(0); self.job_n += 1; job["id"] = self.job_n
        self.cur_job = job; self.busy_op = "scan"; self.state = "occupe"
        req = sane.ScanRequest(self.devices[0][0], frame=job["frame"], dpi=job["dpi"], mode=job["mode"],
                               out_path=job["out_path"], exposure=job.get("exposure"),
                               multi_sample=job.get("multi_sample", False), quality_cal=job.get("quality_cal"))
        self.client.send("scan", job["id"], req); self.stateChanged.emit()
        self.progress.emit(0.0, f"Cadre {job['frame']} · {job['dpi']} dpi")

    def cancel(self):
        self.queue.clear(); self.client.cancel()

    def _poll(self):
        for ev in self.client.poll():
            k = ev[0]
            if k == "log":
                self.log_lines.append(ev[1]); self.log_lines = self.log_lines[-2000:]; self.log.emit(ev[1])
            elif k == "devices":
                self.busy_op = None; self.devices = ev[1]
                if self.devices:
                    self.state = "pret"; self.busy_op = "query"; self.client.send("query", self.devices[0][0])
                else:
                    self.state = "deconnecte"; self.info = None
                self.stateChanged.emit()
            elif k == "info":
                self.busy_op = None; self.info = ev[1]; self.state = "pret"; self.last_error = ""
                self.stateChanged.emit(); self._next()
            elif k == "progress":
                j = self.cur_job
                self.progress.emit(ev[2], f"Cadre {j['frame']} · {j['dpi']} dpi" if j else "")
            elif k == "done":
                self.busy_op = None; self.state = "pret"; self._finish(ev[2]); self.stateChanged.emit(); self._next()
            elif k == "error":
                code, msg, detail = ev[2], ev[3], ev[4]
                was = self.busy_op; self.busy_op = None; self.last_error = msg
                if code == "CANCELLED":
                    self.state = "pret"; self.message.emit("info", msg)
                else:
                    self.state = "erreur" if code in ("NEEDS_REPLUG", "IO_ERROR", "NO_BACKEND", "TIMEOUT") else "pret"
                    if code in ("NEEDS_REPLUG", "IO_ERROR"):
                        self.devices = []; self.info = None; self.needs_power_cycle = True
                    # détection / interrogation automatiques : message d'état, pas de fenêtre modale
                    self.message.emit("err" if was == "scan" else "warn", msg)
                self.queue.clear() if code != "CANCELLED" else None
                self.cur_job = None; self.progress.emit(-1, ""); self.stateChanged.emit()

    def _finish(self, meta):
        j = self.cur_job; self.cur_job = None
        self.progress.emit(-1, "")
        path = meta["path"]
        if j.get("kind") == "preview":
            self.previewDone.emit(path); return
        try:
            _, info = load_raw(path)
        except Exception as e:
            self.message.emit("err", f"Fichier produit illisible : {e}"); return
        import os, stat
        os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        scan_info = {"dpi": j["dpi"], "mode": j["mode"], "frame": j["frame"], "seconds": round(meta["seconds"], 1),
                     "device": self.info and self.info.get("model"), "firmware": self.info and self.info.get("firmware"),
                     "demo": self.demo, "exposure": j.get("exposure"), "multi_sample": j.get("multi_sample", False)}
        pid = self.lib.add_photo(j["roll_id"], path, info, name=Path(path).stem, origin="scan", frame=j["frame"],
                                 scan_info=scan_info, demo=self.demo)
        self.lib.write_sidecar(pid)
        self.message.emit("ok", f"Cadre {j['frame']} numérisé : {info.width}×{info.height}, conteneur {info.container_bits} bits, "
                                f"profondeur utile estimée {info.effective_bits} bits")
        self.scanDone.emit(pid, path)

    def close(self):
        self.client.close()


class LogDialog(QDialog):
    def __init__(self, ctl: ScanController, parent=None):
        super().__init__(parent); self.setWindowTitle(tr("Journal de diagnostic")); self.resize(760, 460)
        l = QVBoxLayout(self); self.t = QPlainTextEdit(); self.t.setReadOnly(True); l.addWidget(self.t)
        self.t.setPlainText("\n".join(ctl.log_lines)); ctl.log.connect(self.t.appendPlainText)
        l.addWidget(QLabel(f"Fichier : {ctl.log_path}"))


class ScanPanel(QWidget):
    def __init__(self, ctl: ScanController, lib, get_roll):
        super().__init__(); self.setObjectName("panel"); self.ctl, self.lib, self.get_roll = ctl, lib, get_roll
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea(); sc.setWidgetResizable(True); lay.addWidget(sc)
        body = QWidget(); v = QVBoxLayout(body); v.setContentsMargins(10, 8, 10, 12); sc.setWidget(body)
        if ctl.demo:
            b = QLabel("MODE DÉMO — scanner SIMULÉ"); b.setObjectName("banner"); v.addWidget(b)
        # ----- scanner
        v.addWidget(self._h("Scanner"))
        self.status = QLabel(); self.status.setWordWrap(True); v.addWidget(self.status)
        self.detail = QLabel(); self.detail.setWordWrap(True); self.detail.setStyleSheet(f"color:{theme.MUTED}"); v.addWidget(self.detail)
        self.hint = QLabel(); self.hint.setWordWrap(True); v.addWidget(self.hint)
        row = QHBoxLayout()
        self.b_detect = QPushButton(theme.icon("refresh"), " " + tr("Détecter")); self.b_detect.clicked.connect(lambda _c=False: ctl.detect(manual=True))
        self.b_log = QPushButton(tr("Journal de diagnostic")); self.b_log.clicked.connect(lambda: LogDialog(ctl, self).exec())
        row.addWidget(self.b_detect); row.addWidget(self.b_log); v.addLayout(row)
        # ----- cadres
        v.addWidget(self._h("Cadres"))
        g = QGridLayout(); self.frame_btns = []
        for i in range(6):
            b = QPushButton(str(i + 1)); b.setCheckable(True); b.setFixedHeight(32); g.addWidget(b, 0, i); self.frame_btns.append(b)
        v.addLayout(g)
        r2 = QHBoxLayout(); sa = QPushButton(tr("Tout sélectionner")); sa.clicked.connect(lambda: [b.setChecked(b.isEnabled()) for b in self.frame_btns])
        r2.addWidget(sa); v.addLayout(r2)
        # ----- paramètres
        v.addWidget(self._h("Résolution"))
        self.dpi = QComboBox(); self.dpi.setEditable(True); v.addWidget(self.dpi)
        self.dpi_badge = QLabel(); v.addWidget(self.dpi_badge)
        v.addWidget(self._h("Mode"))
        self.mode = QComboBox(); v.addWidget(self.mode)
        self.mode_badge = QLabel(); self.mode_badge.setWordWrap(True); v.addWidget(self.mode_badge)
        v.addWidget(self._h("Exposition matérielle"))
        self.expo = QSpinBox(); self.expo.setRange(0, 1000); self.expo.setValue(100); self.expo.setSuffix(" %"); v.addWidget(self.expo)
        n = QLabel(tr("Non validé")); n.setStyleSheet(f"color:{theme.WARN};font-size:11px"); v.addWidget(n)
        self.multi = QCheckBox("Multi-échantillonnage (non validé)"); v.addWidget(self.multi)
        self.qcal = QCheckBox("Calibration qualité du blanc"); self.qcal.setChecked(True); v.addWidget(self.qcal)
        # ----- destination
        v.addWidget(self._h("Pellicule"))
        self.roll = QComboBox(); v.addWidget(self.roll)
        # ----- actions
        row = QHBoxLayout()
        self.b_prev = QPushButton(tr("Aperçu")); self.b_prev.clicked.connect(self._preview)
        self.b_scan = QPushButton(tr("Numériser")); self.b_scan.setObjectName("primary"); self.b_scan.clicked.connect(self._scan)
        row.addWidget(self.b_prev); row.addWidget(self.b_scan); v.addLayout(row)
        self.b_cancel = QPushButton(tr("Annuler")); self.b_cancel.clicked.connect(ctl.cancel); v.addWidget(self.b_cancel)
        self.prog = QProgressBar(); self.prog.setRange(0, 1000); self.prog.setTextVisible(False); v.addWidget(self.prog)
        self.plabel = QLabel(""); self.plabel.setStyleSheet(f"color:{theme.MUTED}"); v.addWidget(self.plabel)
        self.eject = QPushButton(theme.icon("eject"), " Éjecter le porte-film"); self.eject.setEnabled(False)
        self.eject.setToolTip("Aucune commande d'éjection documentée : fonction non implémentée (aucune commande USB non documentée n'est envoyée)")
        v.addWidget(self.eject)
        v.addStretch()
        ctl.stateChanged.connect(self.refresh); ctl.progress.connect(self._progress)
        self.dpi.currentTextChanged.connect(self._badges); self.mode.currentTextChanged.connect(self._badges)
        self.refresh()

    def _h(self, t):
        l = QLabel(tr(t).upper()); l.setObjectName("h"); l.setContentsMargins(0, 10, 0, 2); return l

    def refresh_rolls(self, select=None):
        cur = select or self.roll.currentData()
        self.roll.clear()
        for r in self.lib.rolls():
            self.roll.addItem(r["name"], r["id"])
        i = self.roll.findData(cur); self.roll.setCurrentIndex(max(i, 0))

    def refresh(self):
        c = self.ctl; st = c.state; info = c.info
        txt = {"deconnecte": ("● Non connecté", theme.MUTED), "detection": ("● Détection…", theme.WARN),
               "pret": ("● Prêt", theme.OK), "occupe": ("● Numérisation en cours", theme.WARN),
               "erreur": ("● Erreur", theme.ERR)}[st]
        self.status.setText(f'<span style="color:{txt[1]};font-size:14px">{txt[0]}</span>')
        if info:
            caps = info["caps"]
            holder = (info.get("holder") if info.get("holder_present") else
                      "aucun porte-film" if info.get("holder_absent") else "porte-film : état inconnu")
            self.detail.setText(f"{info.get('model') or ''}\nFirmware {info.get('firmware') or '?'} · {holder}"
                                f"\nCadres détectés : {info.get('frame_amount') or '?'} · {caps['dpi_min']}–{caps['dpi_max']} dpi")
            self._fill_caps(caps, info)
        else:
            self.detail.setText(c.last_error or "")
        self.hint.setText(self._hint())
        can = st == "pret" and info is not None and not info.get("holder_absent")
        for w in (self.b_prev, self.b_scan):
            w.setEnabled(can)
        self.b_cancel.setEnabled(st == "occupe")
        self.b_detect.setEnabled(st not in ("occupe", "detection"))

    def _hint(self):
        c = self.ctl; i = c.info
        if c.state == "deconnecte":
            return "Allumez le scanner, branchez l'USB, puis cliquez Détecter. La reconnexion est automatique."
        if c.state == "erreur":
            return c.last_error + " Puis cliquez Détecter."
        if i and i.get("holder_absent"):
            return NO_HOLDER_MSG
        if i and not i.get("holder_present"):
            return "État du porte-film inconnu : vérifiez qu'il est inséré jusqu'en butée et que le volet est fermé."
        return "" if c.state != "pret" else "Porte-film détecté. Choisissez les cadres puis numérisez."

    def _fill_caps(self, caps, info):
        n = info.get("frame_amount") or caps["frames"]
        for i, b in enumerate(self.frame_btns):
            b.setEnabled(i < n)
            if i >= n: b.setChecked(False)
        cur = self.dpi.currentText()
        if not self.dpi.count():
            for d in PRESET_DPI:
                if caps["dpi_min"] <= d <= caps["dpi_max"]:
                    self.dpi.addItem(str(d))
            self.dpi.setCurrentText("600")
        if not self.mode.count():
            for m in caps["modes"]:
                self.mode.addItem(m)
        self._badges()

    def _badges(self, *_):
        v = self.ctl.validated
        try:
            d = int(self.dpi.currentText())
        except ValueError:
            return
        sim = "Simulation · " if self.ctl.demo else ""
        ok_d = d in v.get("scan_color_8bit", {}).get("dpi", [])
        failed = v.get("scan_2820dpi", {}).get("status") == "failed" and d == 2820
        self.dpi_badge.setText(sim + ("✔ Validé sur le matériel" if ok_d else
                                ("✖ Échec constaté à cette résolution" if failed else "⚠ Non validé à cette résolution")))
        self.dpi_badge.setStyleSheet(f"color:{theme.OK if ok_d else (theme.ERR if failed else theme.WARN)};font-size:11px")
        m = self.mode.currentText()
        if m and m != "Color":
            self.mode_badge.setText("⚠ Mode haute profondeur non validé : la profondeur réelle sera mesurée après numérisation.")
            self.mode_badge.setStyleSheet(f"color:{theme.WARN};font-size:11px")
        else:
            self.mode_badge.setText(sim + "✔ Couleur 8 bits validé" if m else "")
            self.mode_badge.setStyleSheet(f"color:{theme.OK};font-size:11px")

    def _progress(self, f, label):
        if f < 0:
            self.prog.setValue(0); self.plabel.setText(""); return
        self.prog.setValue(int(f * 1000)); self.plabel.setText(f"{label} — {f * 100:.0f} %")

    def selected_frames(self):
        return [i + 1 for i, b in enumerate(self.frame_btns) if b.isChecked() and b.isEnabled()]

    def _req(self, frame, dpi, kind):
        rid = self.roll.currentData(); roll = self.lib.get_roll(rid)
        if kind == "preview":
            out = str(paths.CACHE_DIR / f"preview_f{frame}.tiff")
        else:
            base = Path(roll["folder"]) / "RAW" / f"{roll['name']}_f{frame}_{dpi}dpi_{time.strftime('%H%M%S')}.tiff"
            out = str(base)
        e = self.expo.value()
        return {"frame": frame, "dpi": dpi, "mode": self.mode.currentText() or "Color", "out_path": out, "roll_id": rid,
                "kind": kind, "exposure": e if e != 100 else None, "multi_sample": self.multi.isChecked(),
                "quality_cal": self.qcal.isChecked()}

    def _dpi(self):
        try:
            return int(self.dpi.currentText())
        except ValueError:
            return 600

    def _scan(self):
        fr = self.selected_frames() or [1]
        if self.roll.currentData() is None:
            return
        self.ctl.start_scan([self._req(f, self._dpi(), "scan") for f in fr])

    def _preview(self):
        fr = self.selected_frames() or [1]
        self.ctl.start_scan([self._req(f, 300, "preview") for f in fr])
