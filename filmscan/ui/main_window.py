"""Fenêtre principale FilmScan Studio."""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt, QTimer, QSettings, QSize, QUrl
from PySide6.QtGui import QAction, QKeySequence, QShortcut, QImage, QPixmap, QIcon
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QStackedWidget, QToolButton,
                               QLabel, QStatusBar, QProgressBar, QPushButton, QButtonGroup, QComboBox, QFileDialog,
                               QMessageBox, QLineEdit, QInputDialog, QDialog, QApplication, QFrame)
from .. import paths, demo as demo_mod
from ..core.recipe import Recipe
from ..core.geometry import fit_aspect, rotate_flip
from ..core.analysis import detect_frame
from ..core.convert import convert_all_methods
from ..library.db import Library
from . import theme, i18n
from .i18n import tr
from .session import Session, ThumbCache, to_qimage
from .viewer import Viewer, ASPECTS
from .develop_panel import DevelopPanel
from .develop_left import DevelopLeft
from .scan_panel import ScanPanel, ScanController
from .export_panel import ExportPanel
from .library_views import PhotoModel, make_view, LibraryPanel

MODES = ["scan", "develop", "library", "export"]


class MainWindow(QMainWindow):
    def __init__(self, lib: Library, demo_mode=False, recovered=False):
        super().__init__()
        self.lib, self.demo_mode = lib, demo_mode
        self.recovered = recovered          # fermeture inattendue détectée au lancement (app.py)
        self._closed = False
        self.setWindowTitle("FilmScan Studio" + ("  —  MODE DÉMO" if demo_mode else ""))
        self.resize(1500, 900); self.setMinimumSize(1000, 640); self.setAcceptDrops(True)
        self.s = Session(lib); self.thumbs = ThumbCache(lib, self.s.tasks)
        self.ctl = ScanController(lib, demo=demo_mode)
        self.model = PhotoModel(lib, self.thumbs)
        self.roll_id = None
        self._build()
        for w in self.findChildren(QWidget):
            if w.objectName() == "panel": w.setAttribute(Qt.WA_StyledBackground, True)
        self._shortcuts()
        self._wire()
        self.set_module("develop")
        self.lib_panel.reload()
        self._restore_state()
        QTimer.singleShot(300, self.ctl.detect)
        if demo_mode and not self.lib.photos():
            QTimer.singleShot(100, self.load_demo)

    # ------------------------------------------------------------ construction
    def _build(self):
        central = QWidget(); self.setCentralWidget(central)
        root = QVBoxLayout(central); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        # barre supérieure
        top = QWidget(); top.setObjectName("panel"); top.setFixedHeight(44)
        tl = QHBoxLayout(top); tl.setContentsMargins(14, 0, 10, 0)
        logo = QLabel("FILMSCAN STUDIO"); logo.setStyleSheet(f"letter-spacing:3px;font-weight:600;color:{theme.MUTED}"); tl.addWidget(logo)
        tl.addSpacing(30)
        self.mode_btns = {}; grp = QButtonGroup(self)
        for k, t, ic in (("scan", "Numérisation", "scan"), ("develop", "Développement", "develop"),
                         ("library", "Bibliothèque", "library"), ("export", "Export", "export")):
            b = QToolButton(); b.setObjectName("mode"); b.setText(tr(t)); b.setCheckable(True); b.setIcon(theme.icon(ic, theme.MUTED, 16))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon); grp.addButton(b); tl.addWidget(b)
            b.clicked.connect(lambda _c, k=k: self.set_module(k)); self.mode_btns[k] = b
        tl.addStretch()
        if self.demo_mode:
            bn = QLabel("MODE DÉMO"); bn.setObjectName("banner"); tl.addWidget(bn); tl.addSpacing(10)
        self.b_undo = self._tb("undo", "Annuler (Ctrl+Z)", self.s.do_undo); self.b_redo = self._tb("redo", "Rétablir (Ctrl+Y)", self.s.do_redo)
        tl.addWidget(self.b_undo); tl.addWidget(self.b_redo)
        self.lang = QComboBox(); self.lang.addItem("Français", "fr"); self.lang.addItem("English", "en")
        self.lang.setCurrentIndex(0 if i18n.lang() == "fr" else 1); self.lang.setToolTip(tr("Langue"))
        self.lang.activated.connect(self._lang_changed); tl.addWidget(self.lang)
        tl.addWidget(self._tb("full", "Plein écran (F11)", self.toggle_full))
        root.addWidget(top)
        # zone principale
        self.hsplit = QSplitter(Qt.Horizontal); root.addWidget(self.hsplit, 1)
        self.left = QStackedWidget(); self.left.setObjectName("panel")
        self.scan_panel = ScanPanel(self.ctl, self.lib, lambda: self.roll_id)
        self.dev_left = DevelopLeft(self.s, self.selected_ids, lambda: self.roll_id)
        self.lib_panel = LibraryPanel(self.lib)
        self.exp_panel = ExportPanel(self.lib, self.selected_ids, lambda: self.roll_id)
        for w in (self.scan_panel, self.dev_left, self.lib_panel, self.exp_panel):
            self.left.addWidget(w)
        self.left.setMinimumWidth(240); self.left.setMaximumWidth(420)
        self.hsplit.addWidget(self.left)
        # centre
        mid = QWidget(); ml = QVBoxLayout(mid); ml.setContentsMargins(0, 0, 0, 0); ml.setSpacing(0)
        self.vsplit = QSplitter(Qt.Vertical); ml.addWidget(self.vsplit)
        self.center = QStackedWidget(); self.vsplit.addWidget(self.center)
        self.center.addWidget(self._viewer_page()); self.center.addWidget(self._grid_page())
        self.strip_box = QWidget(); sl = QVBoxLayout(self.strip_box); sl.setContentsMargins(0, 0, 0, 0); sl.setSpacing(0)
        sbar = QWidget(); sbar.setObjectName("panel"); sb = QHBoxLayout(sbar); sb.setContentsMargins(10, 2, 10, 2)
        self.strip_neg = QToolButton(); self.strip_neg.setCheckable(True); self.strip_neg.setIcon(theme.icon("neg"))
        self.strip_neg.setObjectName("flat"); self.strip_neg.setToolTip(tr("Négatif / positif")); self.strip_neg.toggled.connect(self._strip_neg)
        self.strip_info = QLabel(""); self.strip_info.setStyleSheet(f"color:{theme.MUTED}")
        sb.addWidget(self.strip_info); sb.addStretch(); sb.addWidget(self.strip_neg); sl.addWidget(sbar)
        self.strip = make_view(self.model, 120, strip=True); sl.addWidget(self.strip)
        self.vsplit.addWidget(self.strip_box); self.vsplit.setStretchFactor(0, 1); self.vsplit.setSizes([700, 160])
        self.vsplit.setCollapsible(0, False)
        self.hsplit.addWidget(mid)
        self.dev_panel = DevelopPanel(self.s); self.dev_panel.setMinimumWidth(270); self.dev_panel.setMaximumWidth(460)
        self.hsplit.addWidget(self.dev_panel)
        self.hsplit.setStretchFactor(1, 1); self.hsplit.setSizes([290, 900, 320]); self.hsplit.setCollapsible(1, False)
        # barre de statut
        sb = QStatusBar(); self.setStatusBar(sb); sb.setSizeGripEnabled(False)
        self.st_img = QLabel(tr("Aucune image")); self.st_depth = QLabel(""); self.st_msg = QLabel(tr("Prêt")); self.st_scan = QLabel("")
        self.st_prog = QProgressBar(); self.st_prog.setFixedWidth(160); self.st_prog.setRange(0, 1000); self.st_prog.setVisible(False)
        sb.addWidget(self.st_img); sb.addWidget(self.st_depth); sb.addWidget(self.st_msg, 1)
        sb.addPermanentWidget(self.st_prog); sb.addPermanentWidget(self.st_scan)

    def _tb(self, ic, tip, fn, checkable=False):
        b = QToolButton(); b.setObjectName("flat"); b.setIcon(theme.icon(ic)); b.setToolTip(tip); b.setCheckable(checkable)
        b.clicked.connect(lambda _c=False: fn()) if not checkable else b.toggled.connect(lambda on: fn(on)); return b

    def _viewer_page(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(0)
        bar = QWidget(); bar.setObjectName("panel"); bar.setFixedHeight(34); bl = QHBoxLayout(bar); bl.setContentsMargins(8, 0, 8, 0)
        self.viewer = Viewer()
        bl.addWidget(self._tb("fit", "Ajuster (F)", self.viewer.fit))
        bl.addWidget(self._tb("one", "100 % (Z)", self.toggle_100))
        self.zoom_lbl = QLabel("—"); self.zoom_lbl.setFixedWidth(52); self.zoom_lbl.setStyleSheet(f"color:{theme.MUTED}"); bl.addWidget(self.zoom_lbl)
        bl.addSpacing(14)
        self.cmp_btns = {}; g = QButtonGroup(self); g.setExclusive(True)
        for k, ic, tip in (("positive", "develop", "Positif"), ("negative", "neg", "Négatif (\\)"),
                           ("split", "split", "Avant / après (Y)"), ("side", "side", "Côte à côte"),
                           ("negpos", "flip_h", "Négatif / positif côte à côte")):
            b = QToolButton(); b.setObjectName("flat"); b.setIcon(theme.icon(ic)); b.setToolTip(tr(tip)); b.setCheckable(True)
            g.addButton(b); b.clicked.connect(lambda _c, k=k: self.set_compare(k)); bl.addWidget(b); self.cmp_btns[k] = b
        self.cmp_btns["positive"].setChecked(True)
        bl.addSpacing(14)
        self.clip_btn = self._tb("clip", tr("Zones écrêtées") + " (J)", self.set_clip, checkable=True); bl.addWidget(self.clip_btn)
        bl.addStretch()
        self.scan_note = QLabel(""); self.scan_note.setStyleSheet(f"color:{theme.WARN}"); bl.addWidget(self.scan_note)
        l.addWidget(bar); l.addWidget(self.viewer, 1); return w

    def _grid_page(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(0)
        bar = QWidget(); bar.setObjectName("panel"); bl = QHBoxLayout(bar); bl.setContentsMargins(10, 6, 10, 6)
        self.search = QLineEdit(); self.search.setPlaceholderText(tr("Rechercher")); self.search.setMaximumWidth(260)
        self.search.textChanged.connect(self._refilter); bl.addWidget(self.search)
        self.sort = QComboBox()
        for k, t in (("frame", "Cadre"), ("name", "Nom"), ("rating", "Note"), ("date", "Date")): self.sort.addItem(t, k)
        self.sort.currentIndexChanged.connect(self._refilter); bl.addWidget(self.sort)
        self.fav_btn = QToolButton(); self.fav_btn.setCheckable(True); self.fav_btn.setIcon(theme.icon("flag")); self.fav_btn.setToolTip(tr("Favoris"))
        self.fav_btn.toggled.connect(lambda _: self._refilter()); bl.addWidget(self.fav_btn)
        self.grid_neg = QToolButton(); self.grid_neg.setCheckable(True); self.grid_neg.setIcon(theme.icon("neg")); self.grid_neg.setToolTip(tr("Négatif / positif"))
        self.grid_neg.toggled.connect(self._strip_neg); bl.addWidget(self.grid_neg)
        self.view_toggle = QComboBox(); self.view_toggle.addItem("Grille", 0); self.view_toggle.addItem("Bande de négatifs", 1)
        self.view_toggle.currentIndexChanged.connect(self._grid_view); bl.addWidget(self.view_toggle)
        bl.addStretch()
        self.grid_info = QLabel(""); self.grid_info.setStyleSheet(f"color:{theme.MUTED}"); bl.addWidget(self.grid_info)
        l.addWidget(bar)
        self.grid = make_view(self.model, 190); self.grid_strip = make_view(self.model, 220, strip=True)
        self.grid_strip.setFixedHeight(260); self.grid_stack = QStackedWidget()
        holder = QWidget(); hl = QVBoxLayout(holder); hl.setContentsMargins(0, 0, 0, 0); hl.addWidget(self.grid_strip); hl.addStretch()
        self.grid_stack.addWidget(self.grid); self.grid_stack.addWidget(holder); l.addWidget(self.grid_stack, 1)
        for v in (self.grid, self.grid_strip):
            v.doubleClicked.connect(lambda ix: self.open_photo(ix.data(Qt.UserRole)["id"], go=True))
        return w

    # ------------------------------------------------------------ câblage
    def _wire(self):
        s, d, v = self.s, self.dev_panel, self.viewer
        s.rendered.connect(self.on_render); s.busy.connect(lambda m: self.st_msg.setText(m or tr("Prêt")))
        s.error.connect(lambda m: self._err(m)); s.photoOpened.connect(self.on_opened)
        s.historyChanged.connect(self._hist_state); s.libraryChanged.connect(self.model.reload)
        v.zoomChanged.connect(lambda z: self.zoom_lbl.setText(f"{z * 100:.0f} %"))
        v.needFull.connect(self._need_full)
        v.cropChanging.connect(lambda r: None); v.cropCommitted.connect(self._crop_committed)
        v.picked.connect(self._picked)
        d.pipette.connect(v.set_pick_mode); d.cropToggled.connect(self._crop_toggled); d.detectFrame.connect(self._detect_frame)
        d.compareMethods.connect(self._compare_methods); d.aspectChanged.connect(self._aspect)
        d.lockRoll.connect(self._lock_roll)
        self.lib_panel.rollSelected.connect(self._roll_selected); self.lib_panel.importRequested.connect(self.import_dialog)
        self.lib_panel.demoRequested.connect(self.load_demo); self.lib_panel.rollsChanged.connect(self.scan_panel.refresh_rolls)
        for view in (self.strip,):
            view.clicked.connect(lambda ix: self.open_photo(ix.data(Qt.UserRole)["id"]))
        self.strip.selectionModel().selectionChanged.connect(lambda *_: self._sel_changed())
        self.grid.selectionModel().selectionChanged.connect(lambda *_: self._sel_changed())
        self.ctl.message.connect(self._scan_msg); self.ctl.progress.connect(self._scan_progress)
        self.ctl.stateChanged.connect(self._scan_state); self.ctl.scanDone.connect(self._scan_done)
        self.ctl.previewDone.connect(self._preview_done)
        self.model.modelReset.connect(self._count_info)
        self._hist_state()

    def _shortcuts(self):
        def sc(key, fn): QShortcut(QKeySequence(key), self, activated=fn)
        for i, k in enumerate(MODES): sc(f"Ctrl+{i + 1}", lambda k=k: self.set_module(k))
        sc("Ctrl+Z", self.s.do_undo); sc("Ctrl+Y", self.s.do_redo); sc("Ctrl+Shift+Z", self.s.do_redo)
        sc("Ctrl+Shift+C", self.s.copy_settings); sc("Ctrl+Shift+V", lambda: self.dev_left.paste())
        sc("F11", self.toggle_full); sc("Escape", lambda: self.isFullScreen() and self.toggle_full())
        sc("F", self.viewer.fit); sc("Z", self.toggle_100); sc("Y", lambda: self._cycle_compare("split"))
        sc("\\", lambda: self._cycle_compare("negative")); sc("J", lambda: self.clip_btn.toggle())
        sc("C", lambda: self.dev_panel.crop_btn.toggle()); sc("Tab", self.toggle_panels)
        sc("Right", lambda: self._step(1)); sc("Left", lambda: self._step(-1))
        for n in range(6): sc(str(n), lambda n=n: self._rate(n))
        sc("P", self._flag); sc("Ctrl+O", self.import_dialog); sc("Ctrl+E", lambda: self.set_module("export"))

    # ------------------------------------------------------------ modules
    def set_module(self, k):
        self.module = k
        self.mode_btns[k].setChecked(True)
        for kk, b in self.mode_btns.items():
            b.setIcon(theme.icon({"scan": "scan", "develop": "develop", "library": "library", "export": "export"}[kk],
                                 theme.TEXT if kk == k else theme.MUTED, 16))
        idx = MODES.index(k)
        self.left.setCurrentIndex({"scan": 0, "develop": 1, "library": 2, "export": 3}[k])
        self.center.setCurrentIndex(1 if k == "library" else 0)
        self.dev_panel.setVisible(k == "develop")
        self.strip_box.setVisible(k != "library")
        if k == "scan": self.scan_panel.refresh_rolls(self.roll_id)

    def toggle_panels(self):
        vis = not self.left.isVisible()
        self.left.setVisible(vis); self.dev_panel.setVisible(vis and self.module == "develop")

    def toggle_full(self, *_):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ------------------------------------------------------------ photos
    def _roll_selected(self, rid):
        self.roll_id = rid; self.model.roll_id = rid; self.model.reload(); self.scan_panel.refresh_rolls(rid)
        self._count_info()
        if self.model.rows and (self.s.photo_id not in [r["id"] for r in self.model.rows]):
            self.open_photo(self.model.rows[0]["id"])

    def _count_info(self):
        n = len(self.model.rows); self.strip_info.setText(f"{n} photo(s)"); self.grid_info.setText(f"{n} photo(s)")

    def _refilter(self, *_):
        self.model.search = self.search.text(); self.model.sort = self.sort.currentData(); self.model.favs = self.fav_btn.isChecked()
        self.model.reload()

    def _strip_neg(self, on):
        self.model.negative = on; self.strip_neg.blockSignals(True); self.grid_neg.blockSignals(True)
        self.strip_neg.setChecked(on); self.grid_neg.setChecked(on); self.strip_neg.blockSignals(False); self.grid_neg.blockSignals(False)
        self.model.layoutChanged.emit(); self.model.reload()

    def _grid_view(self, i):
        self.grid_stack.setCurrentIndex(i)

    def open_photo(self, pid, go=False):
        self.s.open_photo(pid)
        if go: self.set_module("develop")

    def selected_ids(self):
        v = self.grid if self.module == "library" else self.strip
        ids = [ix.data(Qt.UserRole)["id"] for ix in v.selectionModel().selectedIndexes()]
        return ids or ([self.s.photo_id] if self.s.photo_id else [])

    def _sel_changed(self):
        n = len(self.selected_ids())
        if n > 1: self.st_msg.setText(f"{n} photos sélectionnées")

    def _step(self, d):
        if self.module == "library" or not self.model.rows or QApplication.focusWidget() and isinstance(QApplication.focusWidget(), (QLineEdit,)):
            return
        ids = [r["id"] for r in self.model.rows]
        if self.s.photo_id in ids:
            i = min(max(ids.index(self.s.photo_id) + d, 0), len(ids) - 1); self.open_photo(ids[i])

    def _rate(self, n):
        for pid in self.selected_ids():
            self.lib.update_photo(pid, rating=n); self.model.refresh_row(pid)
        self.st_msg.setText(f"Note : {n} ★")

    def _flag(self):
        for pid in self.selected_ids():
            r = self.lib.get_photo(pid); self.lib.update_photo(pid, favorite=0 if r["favorite"] else 1); self.model.refresh_row(pid)

    def on_opened(self, pid):
        row = self.lib.get_photo(pid); src = self.s.source
        i = src.info
        self.st_img.setText(f"{row['name']} · {i.width}×{i.height} px")
        self.st_depth.setText(f"Conteneur {i.container_bits} bits · profondeur utile estimée {i.effective_bits} bits · traitement float32")
        self.scan_note.setText("DÉMO — image synthétique" if row.get("demo") else "")
        self.viewer.set_images(None); self.viewer.message = ""
        if row["roll_id"] != self.roll_id:
            pass
        ids = [r["id"] for r in self.model.rows]
        if pid in ids:
            ix = self.model.index(ids.index(pid)); self.strip.setCurrentIndex(ix); self.strip.scrollTo(ix)
        self._save_state()

    # ------------------------------------------------------------ rendu
    def on_render(self, out):
        img = out["image"]; scale = img.shape[1] / max(1, self.s.source.info.width if out["kind"] == "full" or True else 1)
        # largeur « pleine résolution » de l'image affichée (en pixels de l'original après géométrie)
        full_w = self._full_width(out)
        qi = to_qimage(self._with_clip(img)) if self.s.show_clip else to_qimage(img)
        before = to_qimage(out["before"]) if out.get("before") is not None else None
        neg = to_qimage(out["neg"]) if self.s.compare in ("negative", "negpos") and out.get("neg") is not None else None
        if self.s.compare == "negative" and neg is None and out.get("neg") is not None:
            neg = to_qimage(out["neg"])
        if self.s.compare in ("negative", "negpos") and neg is None and out.get("neg") is not None:
            neg = to_qimage(out["neg"])
        self.viewer.set_images(qi, before, neg, full_w)
        self.dev_panel.set_hist(out["hist"], out["clip"])
        st = out["stats"]
        t = {"bw_neg": "négatif N&B", "color_neg": "négatif couleur", "slide": "diapositive", "positive": "image positive"}.get(out["film_type"], "")
        conf = st.get("type_confidence", 1)
        auto = " (détection auto)" if self.s.recipe.convert.film_type == "auto" else ""
        self.strip_info.setText(f"{len(self.model.rows)} photo(s)  ·  {t}{auto}  ·  rendu {out['ms']:.0f} ms ({out['kind']})")
        if out["kind"] == "full": self.st_msg.setText(tr("Prêt"))

    def _full_width(self, out):
        info = self.s.source.info
        g = self.s.recipe.geometry
        # largeur de l'image affichée à pleine résolution = largeur affichée / échelle de traitement
        long_full = max(info.width, info.height); long_img = max(out["image"].shape[:2])
        sc = max(out["neg"].shape[:2]) / long_full if out.get("neg") is not None else 1.0
        return out["image"].shape[1] / max(sc, 1e-6)

    def _with_clip(self, img):
        x = np.clip(img, 0, 1)
        rgb = np.repeat(x, 3, 2) if x.shape[2] == 1 else x.copy()
        sh = (x <= 0.004).any(axis=2); hi = (x >= 0.996).any(axis=2)
        rgb[sh] = (0.2, 0.45, 1.0); rgb[hi] = (1.0, 0.2, 0.15)
        return rgb

    def set_compare(self, k):
        self.s.compare = k; self.cmp_btns[k].setChecked(True); self.viewer.set_mode(k)
        if self.s.source: self.s.request("preview")

    def _cycle_compare(self, k):
        self.set_compare("positive" if self.s.compare == k else k)

    def set_clip(self, on):
        self.s.show_clip = on
        if self.s.source: self.s.request("preview")

    def toggle_100(self):
        if abs(self.viewer.zoom() - 1.0) < 0.02: self.viewer.fit()
        else: self.viewer.set_zoom(1.0)

    def _need_full(self, on):
        self.s.want_full = on
        if on and self.s.source is not None: self.s.t_full.start()

    # ------------------------------------------------------------ outils d'image
    def _crop_toggled(self, on):
        self.s.crop_mode = on
        g = self.s.recipe.geometry
        if on:
            self.s.request("preview")
            self._crop_pending = True; self.viewer.set_crop_mode(True, g.crop or self.s.last_stats.get('auto_frame') or [0, 0, 1, 1]); self.viewer.fit()
        else:
            self.viewer.set_crop_mode(False)
            self.s.request("preview")

    def _crop_committed(self, rect):
        full = all(abs(a - b) < 1e-3 for a, b in zip(rect, [0, 0, 1, 1]))
        self.s.mutate(lambda r: setattr(r.geometry, "crop", None if full else [round(x, 5) for x in rect]))
        self.s.crop_mode = True

    def _aspect(self, k):
        if k == "free": self.viewer.aspect = None; return
        info = self.s.source.info if self.s.source else None
        if k == "original" and info: ratio = info.width / info.height
        elif k == "custom":
            t, ok = QInputDialog.getText(self, "Ratio personnalisé", "Largeur:Hauteur (ex. 16:9) :")
            try: a, b = t.split(":"); ratio = float(a) / float(b)
            except Exception: return
        else: ratio = ASPECTS.get(k)
        if not ratio: return
        self.viewer.aspect = ratio
        if self.viewer.crop_mode and self.s.source:
            w, h = self.viewer.item.boundingRect().width(), self.viewer.item.boundingRect().height()
            self.viewer.crop = fit_aspect(self.viewer.crop, ratio, w, h); self.viewer.viewport().update()
            self._crop_committed(self.viewer.crop)

    def _detect_frame(self):
        if not self.s.source: return
        neg = rotate_flip(self.s.source.preview(), self.s.recipe.geometry.__class__(**{**vars(self.s.recipe.geometry), "crop": None, "angle": 0.0}))
        rect = detect_frame(neg)
        self.s.mutate(lambda r: setattr(r.geometry, "crop", [round(x, 5) for x in rect]))
        if self.s.crop_mode: self.viewer.set_crop_mode(True, rect)
        self.st_msg.setText("Cadre détecté — ajustez-le manuellement si nécessaire (touche C).")

    def _picked(self, nx, ny):
        c = self.s.sample_negative(nx, ny)
        if c is None: return
        def fn(r):
            r.convert.base_color = c
            if r.convert.method == "levels": r.convert.method = "density"
        self.s.mutate(fn); self.dev_panel.pip.setChecked(False)
        self.st_msg.setText("Base du film prélevée : " + ", ".join(f"{x:.3f}" for x in c))

    def _lock_roll(self):
        if self.roll_id is None: return
        if self.s.recipe.convert.locked:
            self.s.unlock_roll(self.roll_id); self.st_msg.setText("Verrouillage retiré."); return
        n = self.s.lock_for_roll(self.roll_id)
        self.st_msg.setText(f"Correction verrouillée pour {n} photo(s) de la pellicule.")

    def _compare_methods(self):
        if not self.s.source: return
        from .compare_dialog import CompareDialog
        dlg = CompareDialog(self, self.s); dlg.exec()

    # ------------------------------------------------------------ numérisation
    def _scan_state(self):
        c = self.ctl
        self.st_scan.setText({"deconnecte": "Scanner : non connecté", "detection": "Scanner : détection…",
                              "pret": "Scanner : prêt", "occupe": "Scanner : occupé", "erreur": "Scanner : erreur"}[c.state])

    def _scan_progress(self, f, label):
        self.st_prog.setVisible(f >= 0)
        if f >= 0: self.st_prog.setValue(int(f * 1000)); self.st_msg.setText(f"{label} — {f * 100:.0f} %")

    def _scan_msg(self, lvl, text):
        self.st_msg.setText(text)
        if lvl == "err":
            QMessageBox.warning(self, "Scanner", text)

    def _scan_done(self, pid, path):
        self.model.roll_id = self.model.roll_id or self.roll_id; self.model.reload(); self.open_photo(pid)

    def _preview_done(self, path):
        from ..core.pipeline import Source, render
        s = Source(path, 1200); r = Recipe(); res = render(s.preview(), r, s.long_side)
        self.viewer.set_images(to_qimage(res.image), None, None, s.info.width)
        self.scan_note.setText("APERÇU de numérisation (non enregistré)")

    # ------------------------------------------------------------ import
    def import_dialog(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Importer", str(Path.home()), "Images (*.tif *.tiff *.png *.jpg *.jpeg)")
        self.import_files(fs)

    def import_files(self, files, demo=False):
        files = [f for f in files if f.lower().endswith((".tif", ".tiff", ".png", ".jpg", ".jpeg"))]
        if not files: return
        if self.roll_id is None:
            self.roll_id = self.lib.add_roll(self.lib.projects()[0]["id"]); self.lib_panel.reload(self.roll_id)
        last = None
        for f in files:
            try: last = self.lib.import_file(self.roll_id, f, demo=demo)
            except Exception as e: QMessageBox.warning(self, "Import", f"{Path(f).name} : {e}")
        self.model.roll_id = self.roll_id; self.model.reload()
        if last: self.open_photo(last)
        self.st_msg.setText(f"{len(files)} fichier(s) importé(s) (copiés dans RAW/, originaux intacts).")

    def load_demo(self):
        pid = [p for p in self.lib.projects() if p["name"] == "DÉMO"]
        proj = pid[0]["id"] if pid else self.lib.add_project("DÉMO")
        rid = self.lib.add_roll(proj, "DEMO_images_synthetiques", notes="Images SYNTHÉTIQUES de démonstration — pas de vraies photographies.")
        tmp = paths.CACHE_DIR / "demo_src"
        files = demo_mod.write_demo_set(tmp, 3, 1800)
        self.roll_id = rid
        for f in files: self.lib.import_file(rid, f, demo=True)
        self.lib_panel.reload(rid); self.scan_panel.refresh_rolls(rid)
        self.model.roll_id = rid; self.model.reload()
        if self.model.rows: self.open_photo(self.model.rows[0]["id"])

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()

    def dropEvent(self, e):
        self.import_files([u.toLocalFile() for u in e.mimeData().urls()])

    # ------------------------------------------------------------ divers
    def _hist_state(self):
        self.b_undo.setEnabled(bool(self.s.undo)); self.b_redo.setEnabled(bool(self.s.redo))

    def _err(self, m):
        paths.ensure_dirs()
        with open(paths.LOG_DIR / "errors.log", "a") as f: f.write(time.strftime("%F %T ") + m + "\n")
        self.st_msg.setText("Erreur : " + m.strip().splitlines()[-1])

    def _lang_changed(self, i):
        QSettings("FilmScanStudio", "app").setValue("lang", self.lang.currentData())
        QMessageBox.information(self, tr("Langue"), "Redémarrage de l'application pour appliquer la langue.")
        self.s.flush(); self.close_clean(); os.execv(sys.executable, [sys.executable] + sys.argv)

    def _save_state(self):
        st = QSettings("FilmScanStudio", "app")
        st.setValue("last_photo", self.s.photo_id or 0); st.setValue("last_roll", self.roll_id or 0)

    def _restore_state(self):
        st = QSettings("FilmScanStudio", "app")
        g = st.value("geometry")
        if g: self.restoreGeometry(g)
        rid = int(st.value("last_roll", 0) or 0)
        if rid and self.lib.get_roll(rid): self.lib_panel.reload(rid)
        pid = int(st.value("last_photo", 0) or 0)
        if pid and self.lib.get_photo(pid): QTimer.singleShot(200, lambda: self.open_photo(pid))
        if self.recovered:
            self.st_msg.setText("Fermeture inattendue détectée : dernière sauvegarde automatique des réglages restaurée.")

    def close_clean(self):
        """Fermeture propre (idempotente) : réglages sauvegardés, tâches de fond terminées, worker arrêté."""
        if self._closed:
            return
        self._closed = True
        self.s.flush(); self._save_state()
        QSettings("FilmScanStudio", "app").setValue("geometry", self.saveGeometry())
        self.exp_panel.shutdown()        # l'export en cours finit sa photo, rien n'est tronqué
        self.s.shutdown()                # rendus et vignettes : plus aucune émission après la fermeture
        self.ctl.close()

    def closeEvent(self, e):
        self.close_clean(); super().closeEvent(e)
