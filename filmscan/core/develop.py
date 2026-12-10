"""Moteur de développement photographique (float32, sans passage par 8 bits)."""
from __future__ import annotations
import numpy as np
import cv2
from .recipe import Develop
from .analysis import LUMA
from . import accel

GAMMA = 2.2


# ------------------------------------------------------------------ courbes
def curve_lut(points, n: int = 16384) -> np.ndarray:
    """Interpolation monotone (Fritsch-Carlson) -> table de n valeurs sur [0,1]."""
    pts = sorted((float(x), float(y)) for x, y in points)
    xs = np.array([p[0] for p in pts]); ys = np.array([p[1] for p in pts])
    if len(xs) < 2 or np.allclose(ys, xs):
        return np.linspace(0, 1, n, dtype=np.float32)
    dx = np.diff(xs); dx[dx == 0] = 1e-6
    d = np.diff(ys) / dx
    m = np.zeros_like(xs)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        m[i] = 0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2
    for i in range(len(d)):
        if d[i] == 0:
            m[i] = m[i + 1] = 0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            s = a * a + b * b
            if s > 9:
                t = 3 / np.sqrt(s); m[i] = t * a * d[i]; m[i + 1] = t * b * d[i]
    g = np.linspace(0, 1, n)
    idx = np.clip(np.searchsorted(xs, g, side="right") - 1, 0, len(xs) - 2)
    h = (xs[idx + 1] - xs[idx]); h[h == 0] = 1e-6
    t = (g - xs[idx]) / h
    h00 = 2 * t**3 - 3 * t**2 + 1; h10 = t**3 - 2 * t**2 + t
    h01 = -2 * t**3 + 3 * t**2; h11 = t**3 - t**2
    y = h00 * ys[idx] + h10 * h * m[idx] + h01 * ys[idx + 1] + h11 * h * m[idx + 1]
    y = np.where(g < xs[0], ys[0], np.where(g > xs[-1], ys[-1], y))
    return np.clip(y, 0, 1).astype(np.float32)


def apply_lut(x: np.ndarray, lut: np.ndarray) -> np.ndarray:
    if accel.enabled():
        return accel.rs.apply_lut(np.ascontiguousarray(x, dtype=np.float32), np.ascontiguousarray(lut, np.float32))
    return apply_lut_py(x, lut)


def apply_lut_py(x: np.ndarray, lut: np.ndarray) -> np.ndarray:
    n = len(lut) - 1
    return np.interp(np.clip(x, 0, 1) * n, np.arange(n + 1), lut).astype(np.float32)


def _identity(points) -> bool:
    return len(points) == 2 and points[0] == [0.0, 0.0] and points[1] == [1.0, 1.0] or \
        all(abs(p[0] - p[1]) < 1e-9 for p in points)


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------ pipeline
def develop(pos: np.ndarray, d: Develop, scale: float = 1.0) -> np.ndarray:
    """pos: HxWxC (C=1 ou 3) float32 encodé (0..1, peut déborder). Retourne float32 écrêté [0,1].

    `scale` = taille de l'image traitée / taille pleine résolution, pour que les rayons
    (netteté, clarté, ...) donnent le même rendu en aperçu qu'à l'export.
    Accéléré par Rust si disponible (mêmes étapes, même ordre) ; sinon NumPy.
    """
    if accel.enabled() and pos.ndim == 3 and pos.shape[2] in (1, 3):
        return _develop_rs(pos, d, scale)
    return _develop_py(pos, d, scale)


def _tone_params(d: Develop, nc: int):
    """Paramètres des étapes 1 à 4, calculés exactement comme dans _develop_py."""
    color = nc == 3
    gain = None
    if d.ev or d.temperature or d.tint:
        gain = np.ones(nc, np.float32) * (2.0 ** d.ev)
        if color and (d.temperature or d.tint):
            t, ti = d.temperature / 100.0, d.tint / 100.0
            wb = np.array([2 ** (0.5 * t), 2 ** (-0.3 * ti), 2 ** (-0.5 * t)], np.float32)
            wb /= float(wb @ LUMA)
            gain = gain * wb
        gain = [float(v) for v in gain.astype(np.float32)]
    bw = None
    if d.blacks or d.whites:
        b = -d.blacks / 100.0 * 0.12
        w = 1.0 - d.whites / 100.0 * 0.20
        bw = (b, max(w - b, 0.2))
    sh = (d.shadows / 100.0 * 0.35, d.highlights / 100.0 * 0.35) if (d.shadows or d.highlights) else None
    br = d.brightness / 100.0 * 0.25 if d.brightness else None
    k = (1 + d.contrast / 100.0 * (1.0 if d.contrast > 0 else 0.7)) if d.contrast else None
    gi = 1.0 / max(d.gamma, 0.05) if d.gamma != 1.0 else None
    return gain, bw, sh, br, k, gi


def _develop_rs(pos: np.ndarray, d: Develop, scale: float) -> np.ndarray:
    rs = accel.rs
    x = np.ascontiguousarray(pos, dtype=np.float32)
    nc = x.shape[2]
    color = nc == 3
    p = _tone_params(d, nc)
    if any(v is not None for v in p):
        x = rs.develop_tone(x, *p)
    x = _detail(x, d, scale)                           # flous OpenCV : inchangés
    x = np.ascontiguousarray(x, dtype=np.float32)
    lut_l = None if _identity(d.curve_l) else curve_lut(d.curve_l)
    luts = [None if (not color or _identity(cv)) else curve_lut(cv) for cv in (d.curve_r, d.curve_g, d.curve_b)]
    sv = ((1 + d.saturation / 100.0), d.vibrance / 100.0) if color and (d.saturation or d.vibrance) else None
    x = rs.develop_color(x, lut_l, *luts, sv)
    if color and d.bw_mix is not None:
        w = np.array(d.bw_mix, np.float32); w = w / max(float(w.sum()), 1e-6)
        x = np.clip((x @ w)[..., None], 0, 1)
    return np.clip(x, 0, 1).astype(np.float32, copy=False)


def _develop_py(pos: np.ndarray, d: Develop, scale: float = 1.0) -> np.ndarray:
    """Version NumPy de référence (et repli)."""
    x = pos.astype(np.float32, copy=True)
    nc = x.shape[2]
    color = nc == 3

    # 1. exposition + balance des blancs dans la lumière linéaire
    if d.ev or d.temperature or d.tint:
        lin = np.power(np.maximum(x, 0), GAMMA)
        gain = np.ones(nc, np.float32) * (2.0 ** d.ev)
        if color and (d.temperature or d.tint):
            t, ti = d.temperature / 100.0, d.tint / 100.0
            wb = np.array([2 ** (0.5 * t), 2 ** (-0.3 * ti), 2 ** (-0.5 * t)], np.float32)
            wb /= float(wb @ LUMA)
            gain = gain * wb
        lin *= gain
        x = np.power(np.maximum(lin, 0), 1 / GAMMA)

    # 2. noirs / blancs
    if d.blacks or d.whites:
        b = -d.blacks / 100.0 * 0.12
        w = 1.0 - d.whites / 100.0 * 0.20
        x = (x - b) / max(w - b, 0.2)

    # 3. ombres / hautes lumières (masques doux sur la luminance)
    if d.shadows or d.highlights:
        L = np.clip(x @ LUMA if color else x[..., 0], 0, 1)[..., None]
        x = x + d.shadows / 100.0 * 0.35 * (1 - _smooth(0.0, 0.6, L)) \
              + d.highlights / 100.0 * 0.35 * _smooth(0.4, 1.0, L)

    # 4. luminosité, contraste, gamma
    if d.brightness:
        x = x + d.brightness / 100.0 * 0.25
    if d.contrast:
        k = 1 + d.contrast / 100.0 * (1.0 if d.contrast > 0 else 0.7)
        x = 0.5 + (x - 0.5) * k
    if d.gamma != 1.0:
        x = np.power(np.maximum(x, 0), 1.0 / max(d.gamma, 0.05))

    # 5. clarté & netteté & bruit (avant les courbes, sur valeurs encore non écrêtées)
    x = _detail(x, d, scale)

    x = np.clip(x, 0, 1)

    # 6. courbes
    if not _identity(d.curve_l):
        x = apply_lut(x, curve_lut(d.curve_l))
    if color:
        for i, cv in enumerate((d.curve_r, d.curve_g, d.curve_b)):
            if not _identity(cv):
                x[..., i] = apply_lut(x[..., i], curve_lut(cv))

    # 7. saturation / vibrance
    if color and (d.saturation or d.vibrance):
        Y = (x @ LUMA)[..., None]
        ch = x - Y
        mag = np.clip(np.abs(ch).max(axis=2, keepdims=True) * 2.0, 0, 1)
        f = (1 + d.saturation / 100.0) * (1 + d.vibrance / 100.0 * (1 - mag))
        x = np.clip(Y + ch * np.maximum(f, 0), 0, 1)

    # 8. mélangeur noir et blanc
    if color and d.bw_mix is not None:
        w = np.array(d.bw_mix, np.float32); w = w / max(float(w.sum()), 1e-6)
        x = np.clip((x @ w)[..., None], 0, 1)

    return np.clip(x, 0, 1).astype(np.float32, copy=False)


def _blur(x, sigma):
    sigma = max(sigma, 0.3)
    return cv2.GaussianBlur(x, (0, 0), sigma)


def _detail(x: np.ndarray, d: Develop, scale: float) -> np.ndarray:
    if not (d.clarity or d.sharpen or d.denoise or d.grain_reduction):
        return x
    color = x.shape[2] == 3
    h, w = x.shape[:2]
    if d.denoise > 0 and color:       # chrominance seulement : le grain de luminance est conservé
        Y = x @ LUMA
        cr, cb = x[..., 0] - Y, x[..., 2] - Y
        s = 1.0 + 6.0 * d.denoise / 100.0
        cr = _blur(cr, s * max(scale, 0.25) * 2); cb = _blur(cb, s * max(scale, 0.25) * 2)
        cg = (Y - 0.2126 * (cr + Y) - 0.0722 * (cb + Y)) / 0.7152 - Y
        x = np.stack([Y + cr, Y + cg, Y + cb], axis=2)
    if d.grain_reduction > 0:
        a = d.grain_reduction / 100.0
        sm = x.copy() if x.ndim == 3 else x
        for i in range(x.shape[2]):
            sm[..., i] = cv2.bilateralFilter(np.ascontiguousarray(x[..., i]), 0, 0.08, max(0.8, 1.6 * scale * 2))
        x = x * (1 - a) + sm * a
    if d.clarity:
        sig = max(0.012 * max(h, w), 2.0)
        L = x if not color else (x @ LUMA)[..., None]
        base = _blur(L[..., 0], sig)[..., None]
        mid = 1 - np.abs(2 * np.clip(L, 0, 1) - 1) ** 2
        x = x + (L - base) * mid * (d.clarity / 100.0) * 1.5
    if d.sharpen > 0:
        sig = max(d.sharpen_radius * scale, 0.35)
        bl = _blur(x if x.ndim == 3 else x[..., None], sig)
        bl = bl.reshape(x.shape)
        x = x + (x - bl) * (d.sharpen / 100.0) * 1.5
    return x
