"""Panneau de droite : histogramme et tous les réglages photographiques."""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QComboBox, QPushButton, QCheckBox,
                               QLabel, QToolButton, QButtonGroup)
from . import theme
from .i18n import tr
from .widgets import LabeledSlider, Section, HistogramWidget, CurveEditor

FILM_TYPES = [("auto", "Automatique"), ("bw_neg", "Négatif noir et blanc"), ("color_neg", "Négatif couleur"),
              ("slide", "Diapositive"), ("positive", "Image positive")]
METHODS = [("density", "Densité"), ("levels", "Niveaux par canal"), ("ratio", "Rapport simple")]


class DevelopPanel(QWidget):
    compareMethods = Signal()
    pipette = Signal(bool)
    cropToggled = Signal(bool)
    detectFrame = Signal()
    lockRoll = Signal()
    aspectChanged = Signal(str)

    def __init__(self, session):
        super().__init__(); self.setObjectName("panel"); self.s = session
        self.binds = []          # (widget, section, field, scale)
        self._loading = False
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        self.hist = HistogramWidget(); hb = QWidget(); hl = QVBoxLayout(hb); hl.setContentsMargins(8, 8, 8, 4)
        hl.addWidget(self.hist)
        row = QHBoxLayout()
        self.clipinfo = QLabel(""); self.clipinfo.setStyleSheet(f"color:{theme.MUTED};font-size:11px")
        row.addWidget(self.clipinfo); row.addStretch()
        for k, col in (("lum", "#cfcfcf"), ("r", "#e6645a"), ("g", "#64c878"), ("b", "#6496eb")):
            b = QToolButton(); b.setText(k.upper() if k != "lum" else "L"); b.setCheckable(True); b.setChecked(True)
            b.setObjectName("flat"); b.setStyleSheet(f"color:{col};font-size:10px;padding:2px 5px")
            b.toggled.connect(lambda on, kk=k: (self.hist.show.__setitem__(kk, on), self.hist.update()))
            row.addWidget(b)
        hl.addLayout(row); lay.addWidget(hb)
        self.hist.drag.connect(self._hist_drag); self.hist.dragEnd.connect(lambda: self.s.set_recipe(self.s.recipe, True, fast=False))
        scroll = QScrollArea(); scroll.setWidgetResizable(True); lay.addWidget(scroll, 1)
        body = QWidget(); self.body = QVBoxLayout(body); self.body.setContentsMargins(6, 0, 6, 12); self.body.setSpacing(0)
        scroll.setWidget(body)
        self._build_convert(); self._build_tone(); self._build_color(); self._build_curves()
        self._build_bw(); self._build_detail(); self._build_geometry()
        self.body.addStretch()
        session.recipeChanged.connect(self.load)
        self.load()

    # ---------- liaison générique
    def slider(self, sec: Section, label, section, field, lo, hi, default=0, step=1, dec=0, scale=1.0):
        s = LabeledSlider(label, lo, hi, default, step, dec)
        s.changed.connect(lambda v: self._set(section, field, v / scale, False))
        s.committed.connect(lambda v: self._set(section, field, v / scale, True))
        sec.add(s); self.binds.append((s, section, field, scale)); return s

    def check(self, sec, label, section, field):
        c = QCheckBox(tr(label)); c.toggled.connect(lambda v: self._set(section, field, v, True))
        sec.add(c); self.binds.append((c, section, field, 1)); return c

    def combo(self, sec, label, section, field, items):
        sec.add(QLabel(tr(label)))
        c = QComboBox()
        for k, t in items:
            c.addItem(tr(t), k)
        c.currentIndexChanged.connect(lambda _i, c=c: self._set(section, field, c.currentData(), True))
        sec.add(c); self.binds.append((c, section, field, 1)); return c

    def _set(self, section, field, value, commit):
        if self._loading:
            return
        def fn(r):
            setattr(getattr(r, section), field, value)
        self.s.mutate(fn, commit)

    def load(self):
        self._loading = True
        r = self.s.recipe
        for w, sec, f, sc in self.binds:
            v = getattr(getattr(r, sec), f)
            if isinstance(w, LabeledSlider): w.set_value(v * sc)
            elif isinstance(w, QCheckBox): w.setChecked(bool(v))
            elif isinstance(w, QComboBox):
                i = w.findData(v); w.setCurrentIndex(max(i, 0))
        w = r.convert.bw_weights
        for s, v in zip(self.bw_w, w): s.set_value(v * 100)
        mix = r.develop.bw_mix
        self.mix_on.setChecked(mix is not None)
        for s, v in zip(self.mix_s, [m * 100 for m in mix] if mix is not None else [30, 59, 11]): s.set_value(v)
        self._curve_load()
        self.lock_btn.setText(tr("Verrouiller pour la pellicule") if not r.convert.locked else "🔒 " + tr("Verrouillé"))
        self._loading = False

    # ---------- sections
    def _build_convert(self):
        s = Section("Conversion"); self.body.addWidget(s)
        self.combo(s, "Type de film", "convert", "film_type", FILM_TYPES)
        self.combo(s, "Méthode", "convert", "method", METHODS)
        row = QHBoxLayout(); w = QWidget(); w.setLayout(row); row.setContentsMargins(0, 4, 0, 4)
        self.pip = QPushButton(theme.icon("pipette"), " " + tr("Pipette base du film")); self.pip.setCheckable(True)
        self.pip.toggled.connect(self.pipette.emit)
        row.addWidget(self.pip); s.add(w)
        b = QPushButton(tr("Comparer les méthodes")); b.clicked.connect(self.compareMethods.emit); s.add(b)
        self.lock_btn = QPushButton(tr("Verrouiller pour la pellicule")); self.lock_btn.clicked.connect(self.lockRoll.emit)
        s.add(self.lock_btn)
        self.slider(s, "Écrêtage noirs (%)", "convert", "clip_lo", 0, 5, 0.2, 0.1, 1)
        self.slider(s, "Écrêtage blancs (%)", "convert", "clip_hi", 0, 5, 0.2, 0.1, 1)
        self.slider(s, "Point noir", "convert", "black_point", -20, 40, 0, 1, 0, scale=100)
        self.slider(s, "Point blanc", "convert", "white_point", -20, 40, 0, 1, 0, scale=100)
        self.slider(s, "Contraste densité", "convert", "contrast_k", 0.4, 2.0, 1.0, 0.01, 2)
        self.slider(s, "Marge ignorée (bords)", "convert", "margin", 0, 20, 4, 1, 0, scale=100)
        self.check(s, "Analyse RGB indépendante", "convert", "per_channel")
        self.check(s, "Correction auto de la dominante", "convert", "wb_auto")
        self.slider(s, "Neutraliser les ombres", "convert", "neutralize_shadows", 0, 100, 0, 1, 0, scale=100)
        self.slider(s, "Neutraliser les hautes lumières", "convert", "neutralize_highlights", 0, 100, 0, 1, 0, scale=100)
        self.check(s, "Image peu contrastée (pour retouche)", "convert", "low_contrast")
        s.add(QLabel(tr("Canaux N&B (négatif)"))).setStyleSheet(f"color:{theme.MUTED}")
        self.bw_w = []
        for i, n in enumerate("RVB"):
            sl = LabeledSlider(n, 0, 100, (30, 59, 11)[i], 1, 0)
            sl.changed.connect(lambda v, i=i: self._bw_w(i, v, False)); sl.committed.connect(lambda v, i=i: self._bw_w(i, v, True))
            s.add(sl); self.bw_w.append(sl)

    def _bw_w(self, i, v, commit):
        if self._loading: return
        def fn(r):
            w = list(r.convert.bw_weights); w[i] = v / 100.0; r.convert.bw_weights = w
        self.s.mutate(fn, commit)

    def _build_tone(self):
        s = Section("Tonalité"); self.body.addWidget(s)
        self.slider(s, "Exposition", "develop", "ev", -5, 5, 0, 0.05, 2)
        self.slider(s, "Luminosité", "develop", "brightness", -100, 100)
        self.slider(s, "Contraste", "develop", "contrast", -100, 100)
        self.slider(s, "Hautes lumières", "develop", "highlights", -100, 100)
        self.slider(s, "Ombres", "develop", "shadows", -100, 100)
        self.slider(s, "Blancs", "develop", "whites", -100, 100)
        self.slider(s, "Noirs", "develop", "blacks", -100, 100)
        self.slider(s, "Gamma", "develop", "gamma", 0.4, 2.5, 1.0, 0.01, 2)

    def _build_color(self):
        s = Section("Couleur"); self.body.addWidget(s)
        self.slider(s, "Température", "develop", "temperature", -100, 100)
        self.slider(s, "Teinte", "develop", "tint", -100, 100)
        self.slider(s, "Saturation", "develop", "saturation", -100, 100)
        self.slider(s, "Vibrance", "develop", "vibrance", -100, 100)

    def _build_curves(self):
        s = Section("Courbes", expanded=False); self.body.addWidget(s)
        row = QHBoxLayout(); w = QWidget(); w.setLayout(row); row.setContentsMargins(0, 0, 0, 4)
        self.cgroup = QButtonGroup(self); self.cch = "L"
        for k in "LRGB":
            b = QToolButton(); b.setText(k); b.setCheckable(True); b.setChecked(k == "L"); b.setObjectName("flat")
            self.cgroup.addButton(b); b.clicked.connect(lambda _c, k=k: self._curve_ch(k)); row.addWidget(b)
        rb = QPushButton(tr("Réinitialiser")); rb.clicked.connect(self._curve_reset); row.addStretch(); row.addWidget(rb)
        s.add(w); self.curve = CurveEditor(); s.add(self.curve)
        self.curve.changed.connect(lambda p: self._curve_set(p, False)); self.curve.committed.connect(lambda p: self._curve_set(p, True))

    def _cfield(self): return {"L": "curve_l", "R": "curve_r", "G": "curve_g", "B": "curve_b"}[self.cch]

    def _curve_ch(self, k):
        self.cch = k; self._curve_load()

    def _curve_load(self):
        self.curve.set_curve(getattr(self.s.recipe.develop, self._cfield()), self.cch)

    def _curve_set(self, pts, commit):
        if self._loading: return
        f = self._cfield(); self.s.mutate(lambda r: setattr(r.develop, f, pts), commit)

    def _curve_reset(self):
        f = self._cfield(); self.s.mutate(lambda r: setattr(r.develop, f, [[0.0, 0.0], [1.0, 1.0]]))

    def _build_bw(self):
        s = Section("Mélangeur N&B (après conversion)", expanded=False); self.body.addWidget(s)
        self.mix_on = QCheckBox(tr("Activer")); s.add(self.mix_on); self.mix_s = []
        for i, n in enumerate(("Rouge", "Vert", "Bleu")):
            sl = LabeledSlider(n, 0, 200, (30, 59, 11)[i], 1, 0)
            sl.changed.connect(lambda v, i=i: self._mix(i, v, False)); sl.committed.connect(lambda v, i=i: self._mix(i, v, True))
            s.add(sl); self.mix_s.append(sl)
        self.mix_on.toggled.connect(lambda on: self._mix(None, on, True))

    def _mix(self, i, v, commit):
        if self._loading: return
        def fn(r):
            if i is None:
                r.develop.bw_mix = [s.value() / 100 for s in self.mix_s] if v else None
            elif r.develop.bw_mix is not None:
                m = list(r.develop.bw_mix); m[i] = v / 100.0; r.develop.bw_mix = m
        self.s.mutate(fn, commit)

    def _build_detail(self):
        s = Section("Détail", expanded=False); self.body.addWidget(s)
        n = QLabel(tr("Le grain est conservé : tout est désactivé par défaut.")); n.setWordWrap(True)
        n.setStyleSheet(f"color:{theme.MUTED};font-size:11px"); s.add(n)
        self.slider(s, "Netteté", "develop", "sharpen", 0, 150)
        self.slider(s, "Rayon de netteté", "develop", "sharpen_radius", 0.5, 3.0, 1.0, 0.1, 1)
        self.slider(s, "Clarté", "develop", "clarity", -100, 100)
        self.slider(s, "Réduction du bruit (chroma)", "develop", "denoise", 0, 100)
        self.slider(s, "Réduction du grain", "develop", "grain_reduction", 0, 100)

    def _build_geometry(self):
        s = Section("Géométrie", expanded=False); self.body.addWidget(s)
        row = QHBoxLayout(); w = QWidget(); w.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
        for ic, tip, fn in (("rot_l", "Rotation −90°", lambda r: setattr(r.geometry, "rotate90", (r.geometry.rotate90 - 1) % 4)),
                            ("rot_r", "Rotation +90°", lambda r: setattr(r.geometry, "rotate90", (r.geometry.rotate90 + 1) % 4)),
                            ("flip_h", "Miroir horizontal", lambda r: setattr(r.geometry, "flip_h", not r.geometry.flip_h)),
                            ("flip_v", "Miroir vertical", lambda r: setattr(r.geometry, "flip_v", not r.geometry.flip_v))):
            b = QToolButton(); b.setIcon(theme.icon(ic)); b.setToolTip(tip)
            b.clicked.connect(lambda _c, fn=fn: self.s.mutate(lambda r: (fn(r), setattr(r.geometry, "crop", None))))
            row.addWidget(b)
        row.addStretch(); s.add(w)
        self.check(s, "Détection automatique du cadre du film", "geometry", "frame_auto")
        self.slider(s, "Redressement (°)", "geometry", "angle", -15, 15, 0, 0.05, 2)
        self.aspect = QComboBox()
        for k, t in (("free", "Libre"), ("original", "Original"), ("3:2", "3:2"), ("2:3", "2:3"), ("1:1", "1:1"),
                     ("4:5", "4:5"), ("custom", "Personnalisé…")):
            self.aspect.addItem(t, k)
        self.aspect.currentIndexChanged.connect(lambda _i: self.aspectChanged.emit(self.aspect.currentData()))
        s.add(QLabel(tr("Recadrage"))); s.add(self.aspect)
        self.crop_btn = QPushButton(theme.icon("crop"), " " + tr("Recadrage")); self.crop_btn.setCheckable(True)
        self.crop_btn.toggled.connect(self.cropToggled.emit); s.add(self.crop_btn)
        d = QPushButton(tr("Détecter le cadre")); d.clicked.connect(self.detectFrame.emit); s.add(d)
        rc = QPushButton(tr("Effacer le recadrage")); rc.clicked.connect(lambda: self.s.mutate(lambda r: setattr(r.geometry, "crop", None))); s.add(rc)

    # ---------- histogramme
    def set_hist(self, h, clip):
        self.hist.set_data(h, clip)
        self.clipinfo.setText(f"▲ {clip[1]:.2f} %   ▼ {clip[0]:.2f} %")

    def _hist_drag(self, zone, dx):
        f = {"blacks": ("blacks", 120), "whites": ("whites", -120), "ev": ("ev", 4)}[zone]
        def fn(r):
            v = getattr(r.develop, f[0]) + dx * f[1]
            lim = 5 if f[0] == "ev" else 100
            setattr(r.develop, f[0], max(-lim, min(lim, v)))
        self.s.mutate(fn, commit=False)
