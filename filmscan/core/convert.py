"""Conversion négatif -> positif en float32 (aucune réduction à 8 bits).

Trois méthodes comparables :
  levels  : inversion + étirement indépendant par canal (retire le masque orange)
  density : modèle de densité (rapport base/valeur, exposant réglable)
  ratio   : rapport simple base/valeur, normalisé
"""
from __future__ import annotations
import numpy as np
from .recipe import Convert
from .analysis import crop_norm, detect_film_type, LUMA
from . import accel

EPS = 1e-4


def _interior(img: np.ndarray, margin: float, max_px: int = 600_000) -> np.ndarray:
    h, w = img.shape[:2]
    my, mx = int(h * margin), int(w * margin)
    r = img[my:h - my or None, mx:w - mx or None]
    step = max(1, int(np.sqrt(r.shape[0] * r.shape[1] / max_px)))
    return r[::step, ::step]


def _pct(x: np.ndarray, p_lo: float, p_hi: float):
    """Percentiles par canal sur (N,C). Retourne lo[C], hi[C]."""
    q = np.percentile(x.reshape(-1, x.shape[-1]), [p_lo, 100 - p_hi], axis=0)
    return q[0].astype(np.float32), q[1].astype(np.float32)


def resolve_type(c: Convert, neg: np.ndarray) -> tuple[str, float]:
    if c.film_type != "auto":
        return c.film_type, 1.0
    t, conf = detect_film_type(neg)
    if t == "slide" and conf < 0.7:
        # slide douteux : on suppose un négatif N&B/couleur selon la saturation
        return ("positive", conf)
    return t, conf


def auto_base(neg_interior: np.ndarray, pct: float = 99.5) -> np.ndarray:
    """Base du film estimée : valeur claire du négatif (plus faible densité) par canal."""
    return np.percentile(neg_interior.reshape(-1, neg_interior.shape[-1]), pct, axis=0).astype(np.float32)


def invert(neg: np.ndarray, c: Convert, film_type: str | None = None, region=None) -> tuple[np.ndarray, dict]:
    """neg: HxWxC float32. Retourne (positif HxWxC' float32 non écrêté à 8 bits, stats utilisées)."""
    ftype = film_type or resolve_type(c, neg)[0]
    x = neg.astype(np.float32, copy=False)
    stats: dict = {"film_type": ftype, "method": c.method}

    if ftype == "bw_neg":
        wts = np.array(c.bw_weights, np.float32)
        wts = wts / max(wts.sum(), 1e-6)
        x = (x @ wts)[..., None] if x.ndim == 3 and x.shape[2] == 3 else (x if x.ndim == 3 else x[..., None])
    elif x.ndim == 2:
        x = x[..., None]
    nc = x.shape[2]

    if ftype == "positive":
        out = x.copy()
        stats.update(lo=[0.0] * nc, hi=[1.0] * nc)
        return _finish(out, c, stats)

    inner = _interior(crop_norm(x, region) if region else x, c.margin)
    linked = (not c.per_channel) or ftype == "slide"

    use_lock = bool(c.locked) and len(c.locked.get("lo", [])) == nc and c.locked.get("method", c.method) == c.method
    if use_lock:
        lo = np.array(c.locked["lo"], np.float32); hi = np.array(c.locked["hi"], np.float32)
        base = np.array(c.locked.get("base", hi), np.float32)
    else:
        if ftype == "slide":
            lo, hi = _pct(inner, c.clip_lo, c.clip_hi)
            base = hi
        elif c.method == "levels":
            lo, hi = _pct(inner, c.clip_lo, c.clip_hi)
            base = hi
        else:
            base = (np.array(c.base_color, np.float32)[:nc] if c.base_color is not None and nc == 3
                    else (np.array([np.mean(c.base_color)], np.float32) if c.base_color is not None
                          else auto_base(inner)))
            lo = hi = None
        if linked and lo is not None and nc > 1:
            lo = np.full(nc, lo.min(), np.float32); hi = np.full(nc, hi.max(), np.float32); base = hi
        elif linked and nc > 1:
            base = np.full(nc, base.max(), np.float32)

    if ftype == "slide":
        out = (x - lo) / np.maximum(hi - lo, EPS)
    elif c.method == "levels":
        out = 1.0 - (x - lo) / np.maximum(hi - lo, EPS)
        stats.update(lo=lo.tolist(), hi=hi.tolist(), base=base.tolist())
    else:
        g = 2.2 * c.contrast_k
        gp = g if c.method == "density" else 1.0
        b = np.maximum(base, EPS)
        # si une base pipette est plus sombre que certains pixels, e < 1 : conservé (pas d'écrêtage)
        einner = np.power(b / np.maximum(inner, EPS), gp)
        if use_lock:
            elo, ehi = lo, hi
        else:
            elo, ehi = _pct(einner, c.clip_lo, c.clip_hi)
            if linked and nc > 1:
                elo = np.full(nc, elo.min(), np.float32); ehi = np.full(nc, ehi.max(), np.float32)
        den = np.maximum(ehi - elo, EPS)
        if accel.enabled():                       # même calcul en une passe (Rust)
            out = accel.rs.invert_power(np.ascontiguousarray(x, dtype=np.float32),
                                        [float(v) for v in np.asarray(b, np.float32)], float(gp),
                                        [float(v) for v in np.asarray(elo, np.float32)],
                                        [float(v) for v in np.asarray(den, np.float32)], EPS, c.method == "density")
        else:
            e = np.power(b / np.maximum(x, EPS), gp)
            out = (e - elo) / den
            if c.method == "density":
                out = np.power(np.maximum(out, 0), 1 / 2.2)
        stats.update(lo=elo.tolist(), hi=ehi.tolist(), base=b.tolist(), method=c.method)
    if ftype == "slide":
        stats.update(lo=lo.tolist(), hi=hi.tolist())
    return _finish(out, c, stats)


def _finish(out: np.ndarray, c: Convert, stats: dict):
    nc = out.shape[2]
    # points noir / blanc manuels (fraction de la plage)
    if c.black_point or c.white_point:
        b, w = c.black_point, 1.0 - c.white_point
        out = (out - b) / max(w - b, 1e-3)
    if nc == 3:
        out = _color_corrections(out, c, stats)
    if c.low_contrast:
        out = 0.08 + 0.84 * np.clip(out, 0, 1)
    return out.astype(np.float32, copy=False), stats


def _color_corrections(out: np.ndarray, c: Convert, stats: dict) -> np.ndarray:
    small = out[::max(1, out.shape[0] // 300), ::max(1, out.shape[1] // 300)]
    if c.wb_auto:
        m = np.clip(small, 0, 1).reshape(-1, 3).mean(axis=0)
        ref = float(m @ LUMA)
        gains = np.clip(ref / np.maximum(m, 1e-3), 0.6, 1.7)
        out = out * gains
        stats["wb_gains"] = gains.tolist()
    if c.neutralize_shadows > 0 or c.neutralize_highlights > 0:
        s = np.clip(out[::max(1, out.shape[0] // 300), ::max(1, out.shape[1] // 300)], 0, 1).reshape(-1, 3)
        if c.neutralize_shadows > 0:
            p = np.percentile(s, 1, axis=0)
            out = out - (p - p.mean()) * c.neutralize_shadows
        if c.neutralize_highlights > 0:
            p = np.percentile(s, 99, axis=0)
            g = 1 + (p.mean() / np.maximum(p, 1e-3) - 1) * c.neutralize_highlights
            out = out * g
    return out


def convert_all_methods(neg: np.ndarray, c: Convert) -> dict:
    """Résultats des trois méthodes pour comparaison."""
    from dataclasses import replace
    ft = resolve_type(c, neg)[0]
    return {m: invert(neg, replace(c, method=m, locked=None), ft)[0] for m in ("levels", "density", "ratio")}
