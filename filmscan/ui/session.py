"""État applicatif : image courante, réglages, historique, rendu asynchrone, vignettes, récupération."""
from __future__ import annotations
import hashlib, json, os, time, traceback
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Qt
from PySide6.QtGui import QImage, QPixmap
from .. import paths
from ..core.recipe import Recipe, Develop
from ..core.pipeline import Source, render
from ..core.geometry import apply_geometry
from ..core import analysis, imageio
from ..library import presets as P


PIPELINE_VERSION = "2"   # à incrémenter quand le rendu change : invalide les vignettes en cache


def to_qimage(arr: np.ndarray) -> QImage:
    """float32 [0,1] HxWxC -> QImage 8 bits d'AFFICHAGE uniquement (les données restent float)."""
    u8 = np.ascontiguousarray((np.clip(arr, 0, 1) * 255 + .5).astype(np.uint8))
    h, w = u8.shape[:2]
    if u8.ndim == 2 or u8.shape[2] == 1:
        u8 = np.ascontiguousarray(u8.reshape(h, w))
        return QImage(u8.data, w, h, w, QImage.Format_Grayscale8).copy()
    return QImage(u8.data, w, h, 3 * w, QImage.Format_RGB888).copy()


@dataclass
class RenderJob:
    kind: str                  # fast | preview | full
    gen: int
    recipe: Recipe
    photo_id: int
    crop_mode: bool
    want_before: bool
    show_clip: bool


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn, sig):
        super().__init__(); self.fn, self.sig = fn, sig

    def run(self):
        try:
            self.sig.done.emit(self.fn())
        except Exception:
            self.sig.failed.emit(traceback.format_exc())


class Session(QObject):
    photoOpened = Signal(int)
    recipeChanged = Signal()
    rendered = Signal(object)        # dict : image, before, neg, hist, clip, stats, kind
    busy = Signal(str)
    error = Signal(str)
    historyChanged = Signal()
    libraryChanged = Signal()

    def __init__(self, library):
        super().__init__()
        self.lib = library
        self.pool = QThreadPool(); self.pool.setMaxThreadCount(2)
        self.source: Source | None = None
        self.photo_id: int | None = None
        self.recipe = Recipe()
        self.undo: list[Recipe] = []; self.redo: list[Recipe] = []
        self.gen = 0
        self.clipboard: Recipe | None = None
        self.crop_mode = False; self.compare = "positive"; self.show_clip = False
        self._timers()
        self._sources: dict[int, Source] = {}
        self.last_stats: dict = {}

    def _timers(self):
        self.t_save = QTimer(self); self.t_save.setSingleShot(True); self.t_save.setInterval(500)
        self.t_save.timeout.connect(self._save)
        self.t_refine = QTimer(self); self.t_refine.setSingleShot(True); self.t_refine.setInterval(220)
        self.t_refine.timeout.connect(lambda: self.request("preview"))
        self.t_full = QTimer(self); self.t_full.setSingleShot(True); self.t_full.setInterval(700)
        self.t_full.timeout.connect(lambda: self.request("full"))
        self.want_full = False

    # ---------------- ouverture
    def open_photo(self, pid: int):
        row = self.lib.get_photo(pid)
        if not row:
            return
        self._save()
        self.photo_id = pid
        self.recipe = self.lib.get_recipe(pid)
        self.undo.clear(); self.redo.clear(); self.historyChanged.emit()
        self.busy.emit("Chargement…")
        sig = _Signals()
        sig.done.connect(lambda s, pid=pid, sig=sig: self._loaded(pid, s, sig))
        sig.failed.connect(lambda m: self.error.emit("Lecture impossible : " + m.splitlines()[-1]))
        def load():
            return self._sources.get(pid) or Source(row["raw_path"])
        self.pool.start(_Task(load, sig)); self._keep = getattr(self, "_keep", []) + [sig]

    def _loaded(self, pid, src, sig):
        if pid != self.photo_id:
            return
        self._sources[pid] = src; self.source = src
        if len(self._sources) > 4:             # mémoire raisonnable
            for k in list(self._sources)[:-4]:
                if k != pid: self._sources.pop(k).release_full()
        self.photoOpened.emit(pid)
        self.request("preview")

    # ---------------- réglages
    def set_recipe(self, r: Recipe, commit=True, fast=True):
        if commit:
            if not self.undo or self.undo[-1] != self.recipe:
                self.undo.append(self.recipe.copy())
                self.undo = self.undo[-100:]
            self.redo.clear(); self.historyChanged.emit()
        self.recipe = r
        self.recipeChanged.emit()
        self.t_save.start()
        if fast and not commit:
            self.request("fast"); self.t_refine.start()
        else:
            self.request("preview")
        if self.want_full:
            self.t_full.start()

    def mutate(self, fn, commit=True):
        r = self.recipe.copy(); fn(r); self.set_recipe(r, commit)

    def do_undo(self):
        if self.undo:
            self.redo.append(self.recipe.copy()); self.recipe = self.undo.pop()
            self._after_history()

    def do_redo(self):
        if self.redo:
            self.undo.append(self.recipe.copy()); self.recipe = self.redo.pop()
            self._after_history()

    def _after_history(self):
        self.historyChanged.emit(); self.recipeChanged.emit(); self.t_save.start(); self.request("preview")

    def reset(self):
        keep = self.recipe.convert.film_type
        r = Recipe(); r.convert.film_type = keep
        self.set_recipe(r)

    def _save(self):
        if self.photo_id is not None:
            self.lib.set_recipe(self.photo_id, self.recipe)

    def flush(self):
        self.t_save.stop(); self._save()

    # ---------------- copier / coller / préréglages / synchronisation
    def copy_settings(self):
        self.clipboard = self.recipe.copy()

    def paste_settings(self, ids: list[int], sections=("convert", "develop")):
        if not self.clipboard:
            return
        for pid in ids:
            r = self.current_or_stored(pid)
            for s in sections:
                setattr(r, s, getattr(self.clipboard, s).__class__(**vars(getattr(self.clipboard, s))))
            self._store(pid, r)

    def apply_preset_to(self, ids: list[int], partial: dict):
        for pid in ids:
            self._store(pid, P.apply_partial(self.current_or_stored(pid), partial))

    def current_or_stored(self, pid) -> Recipe:
        return self.recipe.copy() if pid == self.photo_id else self.lib.get_recipe(pid)

    def _store(self, pid, r: Recipe):
        if pid == self.photo_id:
            self.set_recipe(r)
        else:
            self.lib.set_recipe(pid, r)
        self.libraryChanged.emit()

    # ---------------- rendu
    def request(self, kind: str):
        if self.source is None:
            return
        self.gen += 1
        job = RenderJob(kind, self.gen, self.recipe.copy(), self.photo_id, self.crop_mode,
                        self.compare in ("split", "side"), self.show_clip)
        src = self.source
        sig = _Signals(); sig.done.connect(self._on_render); sig.failed.connect(lambda m: self.error.emit(m))
        self._keep = (getattr(self, "_keep", []) + [sig])[-20:]
        self.pool.start(_Task(lambda: self._do_render(src, job), sig))
        if kind == "full":
            self.busy.emit("Rendu pleine résolution…")

    def _do_render(self, src: Source, job: RenderJob):
        crop = not job.crop_mode
        t0 = time.time()
        if job.kind == "fast":
            res = src.render_preview(job.recipe, 700, apply_crop=crop)
        elif job.kind == "preview":
            res = src.render_preview(job.recipe, apply_crop=crop)
        else:
            res = src.render_full(job.recipe, apply_crop=crop)
        out = {"kind": job.kind, "gen": job.gen, "pid": job.photo_id, "image": res.image, "neg": res.neg_geo,
               "stats": res.stats, "film_type": res.film_type, "crop_mode": job.crop_mode, "ms": (time.time() - t0) * 1000}
        out["hist"] = analysis.histogram(res.image)
        out["clip"] = analysis.clip_percent(res.image)
        if job.want_before:
            b = job.recipe.copy(); b.develop = Develop()
            sz = res.image.shape[1]
            out["before"] = (src.render_preview(b, 700 if job.kind == "fast" else None, apply_crop=crop).image
                             if job.kind != "full" else render(src.full(), b, src.long_side, crop).image)
        if job.kind == "full":
            src.release_full()
        return out

    def _on_render(self, out):
        if out["pid"] != self.photo_id:
            return
        if out["kind"] != "full" and out["gen"] < self.gen - 3 and False:
            return
        if out["gen"] < self.gen and out["kind"] != "full":
            # un rendu plus récent est en cours ; on affiche quand même les 'preview' pour limiter le clignotement
            if out["kind"] == "fast":
                return
        self.last_stats = out["stats"]
        self.busy.emit("")
        self.rendered.emit(out)

    # ---------------- aides
    def sample_negative(self, nx: float, ny: float, radius: int = 3):
        """Couleur du négatif (après géométrie) au point normalisé : pipette base du film."""
        if self.source is None:
            return None
        g = apply_geometry(self.source.preview(), self.recipe.geometry)
        h, w = g.shape[:2]
        x, y = int(nx * (w - 1)), int(ny * (h - 1))
        patch = g[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1]
        return patch.reshape(-1, patch.shape[-1]).mean(0).tolist()

    def lock_for_roll(self, roll_id: int):
        """Verrouille les points noir/blanc calculés pour toute la pellicule."""
        st = self.last_stats
        if not st.get("lo"):
            return 0
        locked = {"lo": st["lo"], "hi": st["hi"], "base": st.get("base", st["hi"]), "method": st["method"]}
        n = 0
        for ph in self.lib.photos(roll_id):
            r = self.current_or_stored(ph["id"]); r.convert.locked = locked
            r.convert.film_type = self.recipe.convert.film_type if r.convert.film_type == "auto" else r.convert.film_type
            r.convert.method = st["method"]
            self._store(ph["id"], r); n += 1
        return n

    def unlock_roll(self, roll_id: int):
        for ph in self.lib.photos(roll_id):
            r = self.current_or_stored(ph["id"]); r.convert.locked = None; self._store(ph["id"], r)


# ---------------------------------------------------------------- vignettes
class ThumbCache(QObject):
    ready = Signal(int)

    def __init__(self, lib, pool: QThreadPool):
        super().__init__(); self.lib, self.pool = lib, pool
        self.mem: dict[tuple, QPixmap] = {}; self.pending: set = set()

    def key(self, row, recipe: Recipe, negative: bool):
        h = hashlib.sha1((PIPELINE_VERSION + recipe.to_json() + str(negative)).encode()).hexdigest()[:10]
        return (row["id"], h)

    def get(self, row, negative=False) -> QPixmap | None:
        r = self.lib.get_recipe(row["id"]); k = self.key(row, r, negative)
        if k in self.mem:
            return self.mem[k]
        f = paths.CACHE_DIR / "thumbs" / f"{k[0]}_{k[1]}.png"
        if f.exists():
            pm = QPixmap(str(f)); self.mem[k] = pm; return pm
        if k not in self.pending:
            self.pending.add(k); self._gen(row, r, k, f, negative)
        return None

    def _gen(self, row, recipe, k, f, negative):
        sig = _Signals()
        def work():
            s = Source(row["raw_path"], preview_side=320)
            if negative:
                arr = s.preview()
            else:
                arr = render(s.preview(), recipe, s.long_side).image
            u8 = imageio.thumbnail_u8(arr, 256)
            img = to_qimage(u8.astype(np.float32) / 255.0)
            f.parent.mkdir(parents=True, exist_ok=True); img.save(str(f), "PNG")
            return k
        sig.done.connect(lambda k, sig=sig: self._finish(k, f)); sig.failed.connect(lambda m, k=k: self.pending.discard(k))
        self._keep = (getattr(self, "_keep", []) + [sig])[-200:]
        self.pool.start(_Task(work, sig))

    def _finish(self, k, f):
        self.pending.discard(k)
        if f.exists():
            self.mem[k] = QPixmap(str(f)); self.ready.emit(k[0])
