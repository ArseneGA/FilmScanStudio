"""Analyses automatiques : cadre du film, type de film, histogramme, écrêtage."""
from __future__ import annotations
import numpy as np
import cv2
from .imageio import downscale

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


def luminance(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 1:
        return img[..., 0]
    return img @ LUMA


def _longest_run(mask: np.ndarray) -> tuple[int, int]:
    best = (0, len(mask)); bl = 0; start = None
    for i, v in enumerate(np.append(mask, False)):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start > bl:
                bl, best = i - start, (start, i)
            start = None
    return best


def detect_frame(neg: np.ndarray, inset: float = 0.01) -> list[float]:
    """Détecte la zone image d'un négatif (hors bords opaques du porte-film).

    Retourne [x0,y0,x1,y1] normalisés. Se replie sur toute l'image si rien de fiable.
    """
    small = downscale(neg.astype(np.float32), 500)
    lum = luminance(small)
    h, w = lum.shape
    out = [0.0, 0.0, 1.0, 1.0]
    for axis in (0, 1):
        prof = lum.mean(axis=axis)       # axis0 -> profil par colonne
        ref = np.percentile(prof, 75)
        if ref <= 1e-4:
            continue
        t = max(0.01, 0.25 * ref)
        a, b = _longest_run(prof > t)
        n = len(prof)
        if (b - a) < 0.3 * n:
            continue
        lo, hi = a / n, b / n
        if axis == 0:
            out[0], out[2] = lo, hi
        else:
            out[1], out[3] = lo, hi
    ix, iy = inset * (out[2] - out[0]), inset * (out[3] - out[1])
    return [out[0] + ix, out[1] + iy, out[2] - ix, out[3] - iy]


def detect_film_type(neg: np.ndarray, frame: list[float] | None = None) -> tuple[str, float]:
    """Retourne (type, confiance 0..1). Ne tranche avec confiance que sur des indices robustes."""
    img = crop_norm(neg, frame) if frame else neg
    img = downscale(img.astype(np.float32), 300)
    if img.ndim == 2 or img.shape[2] == 1:
        return "bw_neg", 0.5
    m = img.reshape(-1, 3).mean(axis=0)
    # saturation relative : on retire la dominante globale (le scanner teinte souvent les N&B)
    norm = img / np.maximum(m, 1e-4)
    mx, mn = norm.max(axis=2), norm.min(axis=2)
    sat = float((mx - mn).mean() / max(float(mx.mean()), 1e-4))
    if m[0] > 1.35 * m[2] and m[0] > m[1] > m[2]:
        return "color_neg", min(1.0, 0.7 + (m[0] / m[2] - 1.35))
    if sat < 0.20:
        return "bw_neg", 0.55   # N&B : négatif/positif non distinguable de façon fiable
    return "slide", 0.4


def crop_norm(img: np.ndarray, rect) -> np.ndarray:
    h, w = img.shape[:2]
    x0, y0, x1, y1 = rect
    xa, xb = int(round(x0 * w)), int(round(x1 * w))
    ya, yb = int(round(y0 * h)), int(round(y1 * h))
    return img[max(0, ya):max(ya + 1, yb), max(0, xa):max(xa + 1, xb)]


def histogram(img: np.ndarray, bins: int = 256) -> dict:
    """Histogrammes luminance + RGB (valeurs normalisées par le max, hors extrémités)."""
    x = np.clip(downscale(img, 800), 0, 1)
    out = {}
    lum = luminance(x)
    out["lum"] = np.histogram(lum, bins=bins, range=(0, 1))[0].astype(np.float32)
    if x.ndim == 3 and x.shape[2] == 3:
        for i, n in enumerate("rgb"):
            out[n] = np.histogram(x[..., i], bins=bins, range=(0, 1))[0].astype(np.float32)
    return out


def clipping_masks(img: np.ndarray, lo: float = 0.004, hi: float = 0.996):
    """Masques booléens (ombres écrêtées, hautes lumières écrêtées) sur n'importe quel canal."""
    x = img if img.ndim == 3 else img[..., None]
    return (x <= lo).any(axis=2), (x >= hi).any(axis=2)


def clip_percent(img: np.ndarray) -> tuple[float, float]:
    s, h = clipping_masks(img)
    return float(s.mean() * 100), float(h.mean() * 100)
