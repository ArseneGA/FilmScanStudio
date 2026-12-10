"""Recette de traitement (non destructive, sérialisable en JSON).

Les originaux ne sont jamais modifiés : tout le développement est décrit ici.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict, fields, is_dataclass
import copy
import json

FILM_TYPES = ("auto", "bw_neg", "color_neg", "slide", "positive")
METHODS = ("levels", "density", "ratio")


def _default_curve():
    return [[0.0, 0.0], [1.0, 1.0]]


@dataclass
class Geometry:
    rotate90: int = 0            # quarts de tour (sens horaire)
    angle: float = 0.0           # redressement fin en degrés
    flip_h: bool = False
    flip_v: bool = False
    crop: list | None = None     # [x0,y0,x1,y1] normalisés (dans l'image tournée) ; None = tout
    aspect: str = "free"         # free | 3:2 | 2:3 | 1:1 | 4:5 | custom
    frame_auto: bool = True      # le calcul ignore les bords détectés du film


@dataclass
class Convert:
    film_type: str = "auto"
    method: str = "density"
    base_color: list | None = None     # [r,g,b] 0..1 prélevé à la pipette (base du film)
    clip_lo: float = 0.2               # % écrêté, points noir/blanc automatiques
    clip_hi: float = 0.2
    black_point: float = 0.0           # décalage manuel (fraction de la plage)
    white_point: float = 0.0
    per_channel: bool = True           # analyse RGB indépendante (retrait du masque orange)
    wb_auto: bool = True               # correction automatique de la dominante
    neutralize_shadows: float = 0.0    # 0..1
    neutralize_highlights: float = 0.0
    contrast_k: float = 1.0            # exposant de contraste de la méthode densité
    bw_weights: list = field(default_factory=lambda: [0.30, 0.59, 0.11])
    low_contrast: bool = False         # image plate conservée pour retouche ultérieure
    locked: dict | None = None         # {"lo":[3],"hi":[3]} verrouillage pour une pellicule
    margin: float = 0.04               # marge ignorée dans les statistiques


@dataclass
class Develop:
    ev: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    whites: float = 0.0
    blacks: float = 0.0
    gamma: float = 1.0
    temperature: float = 0.0           # -100..100
    tint: float = 0.0
    saturation: float = 0.0
    vibrance: float = 0.0
    curve_l: list = field(default_factory=_default_curve)
    curve_r: list = field(default_factory=_default_curve)
    curve_g: list = field(default_factory=_default_curve)
    curve_b: list = field(default_factory=_default_curve)
    bw_mix: list | None = None         # [r,g,b] mélangeur N&B appliqué après conversion
    sharpen: float = 0.0               # 0..150 (désactivé par défaut)
    sharpen_radius: float = 1.0
    clarity: float = 0.0
    denoise: float = 0.0               # réduction du bruit (chrominance) facultative
    grain_reduction: float = 0.0       # désactivée par défaut


@dataclass
class Recipe:
    version: int = 1
    geometry: Geometry = field(default_factory=Geometry)
    convert: Convert = field(default_factory=Convert)
    develop: Develop = field(default_factory=Develop)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def copy(self) -> "Recipe":
        return copy.deepcopy(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> "Recipe":
        return _build(cls, d or {})

    @classmethod
    def from_json(cls, s: str) -> "Recipe":
        return cls.from_dict(json.loads(s))


_SUB = {"geometry": Geometry, "convert": Convert, "develop": Develop}


def _build(klass, data):
    """Reconstruit une dataclass en ignorant les clés inconnues (compatibilité)."""
    kw = {}
    for f in fields(klass):
        if f.name not in data:
            continue
        v = data[f.name]
        if klass is Recipe and f.name in _SUB:
            v = _build(_SUB[f.name], v or {})
        kw[f.name] = v
    return klass(**kw)


def is_neutral(r: "Recipe") -> bool:
    return r.develop == Develop() and r.geometry == Geometry()


def tone_keys():
    return [f.name for f in fields(Develop)]
