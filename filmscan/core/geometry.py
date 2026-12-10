from __future__ import annotations
import math
import numpy as np
import cv2
from .recipe import Geometry
from .analysis import crop_norm

ASPECTS = {"3:2": 3 / 2, "2:3": 2 / 3, "1:1": 1.0, "4:5": 4 / 5}


def largest_inner_rect(w: float, h: float, angle_deg: float) -> tuple[float, float]:
    """Plus grand rectangle de même ratio inscrit dans l'image (w,h) tournée."""
    a = abs(math.radians(angle_deg)) % math.pi
    if a == 0:
        return w, h
    s, c = abs(math.sin(a)), abs(math.cos(a))
    wide = w >= h
    long_, short = (w, h) if wide else (h, w)
    if short <= 2 * s * c * long_ or abs(s - c) < 1e-9:
        x = 0.5 * short
        wr, hr = (x / s, x / c) if wide else (x / c, x / s)
    else:
        cos2 = c * c - s * s
        wr, hr = (w * c - h * s) / cos2, (h * c - w * s) / cos2
    return wr, hr


def rotate_flip(img: np.ndarray, g: Geometry) -> np.ndarray:
    out = np.rot90(img, k=-(g.rotate90 % 4)) if g.rotate90 % 4 else img
    if g.flip_h:
        out = out[:, ::-1]
    if g.flip_v:
        out = out[::-1]
    if abs(g.angle) > 1e-3:
        h, w = out.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), -g.angle, 1.0)
        out = cv2.warpAffine(np.ascontiguousarray(out), M, (w, h), flags=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REFLECT)
        if out.ndim == 2 or (out.ndim == 3 and out.shape[2] == 1):
            out = out.reshape(h, w, -1)
    return np.ascontiguousarray(out)


def effective_crop(g: Geometry, w: int, h: int) -> list[float] | None:
    """Crop normalisé final : celui de l'utilisateur, sinon l'auto-crop après redressement."""
    if g.crop:
        return list(g.crop)
    if abs(g.angle) > 1e-3:
        wr, hr = largest_inner_rect(w, h, g.angle)
        mx, my = (1 - min(1, wr / w)) / 2, (1 - min(1, hr / h)) / 2
        return [mx, my, 1 - mx, 1 - my]
    return None


def apply_geometry(img: np.ndarray, g: Geometry) -> np.ndarray:
    out = rotate_flip(img, g)
    rect = effective_crop(g, out.shape[1], out.shape[0])
    return crop_norm(out, rect) if rect else out


def fit_aspect(rect, ratio: float, img_w: int, img_h: int):
    """Ajuste un rectangle normalisé au ratio (largeur/hauteur) en gardant son centre."""
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = (x1 - x0) * img_w, (y1 - y0) * img_h
    if w / h > ratio:
        w = h * ratio
    else:
        h = w / ratio
    w, h = min(w, img_w), min(h, img_h)
    nw, nh = w / img_w, h / img_h
    nx0 = min(max(cx - nw / 2, 0), 1 - nw); ny0 = min(max(cy - nh / 2, 0), 1 - nh)
    return [nx0, ny0, nx0 + nw, ny0 + nh]
