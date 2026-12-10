"""Chaîne complète : original -> géométrie -> conversion -> développement."""
from __future__ import annotations
from dataclasses import dataclass, field
import json
import numpy as np
from .recipe import Recipe
from .imageio import load_raw, to_float, downscale, ImageInfo
from .analysis import detect_frame
from .geometry import apply_geometry, rotate_flip
from .convert import invert, resolve_type
from .develop import develop


@dataclass
class Result:
    image: np.ndarray            # HxWxC float32 [0,1] (C=1 monochrome, C=3 couleur)
    stats: dict
    film_type: str
    scale: float                 # taille traitée / taille pleine résolution
    neg_geo: np.ndarray | None = None   # négatif après géométrie (pipette, comparaison)


def _intersect(a, b):
    return [max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])]


def render(neg: np.ndarray, recipe: Recipe, full_long_side: int | None = None, apply_crop: bool = True) -> Result:
    """neg : float32 HxW(xC) à la résolution voulue (pleine ou aperçu)."""
    if neg.ndim == 2:
        neg = neg[..., None]
    g = recipe.geometry
    rotated = rotate_flip(neg, g)
    from .geometry import effective_crop
    from .analysis import crop_norm
    # cadre détecté automatiquement (bords opaques du porte-film) tant que l'utilisateur n'a rien fixé
    auto_frame = detect_frame(rotated) if (g.frame_auto and not g.crop) else None
    crop = effective_crop(g, rotated.shape[1], rotated.shape[0])
    if not g.crop and auto_frame is not None:
        crop = _intersect(crop, auto_frame) if crop else auto_frame
    if not apply_crop:
        crop = None
    base = crop_norm(rotated, crop) if crop else rotated
    region = None
    ftype, conf = resolve_type(recipe.convert, base)
    pos, stats = invert(base, recipe.convert, ftype, region=region)
    stats["type_confidence"] = conf
    stats["frame_region"] = region
    stats["auto_frame"] = auto_frame
    scale = max(base.shape[:2]) / full_long_side if full_long_side else 1.0
    out = develop(pos, recipe.develop, scale=min(scale, 1.0) if full_long_side else 1.0)
    return Result(out, stats, ftype, scale, neg_geo=base)


class Source:
    """Image originale : brute (jamais modifiée), float32 pleine résolution et aperçu."""

    def __init__(self, path: str, preview_side: int = 1600):
        self.path = path
        self.raw, self.info = load_raw(path)
        self.preview_side = preview_side
        self._full = None
        self._preview = None

    @property
    def long_side(self) -> int:
        return max(self.info.width, self.info.height)

    def full(self) -> np.ndarray:
        if self._full is None:
            self._full = to_float(self.raw)
        return self._full

    def release_full(self):
        self._full = None

    def preview_at(self, side: int) -> np.ndarray:
        if side >= self.preview_side:
            return self.preview()
        return downscale(self.preview(), side)

    def preview(self) -> np.ndarray:
        if self._preview is None:
            self._preview = downscale(to_float(self.raw), self.preview_side)
        return self._preview

    def render_preview(self, recipe: Recipe, side: int | None = None, apply_crop: bool = True) -> Result:
        return render(self.preview_at(side) if side else self.preview(), recipe, self.long_side, apply_crop)

    def render_full(self, recipe: Recipe, apply_crop: bool = True) -> Result:
        return render(self.full(), recipe, self.long_side, apply_crop)
