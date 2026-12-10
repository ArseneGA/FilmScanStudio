"""Images de démonstration SYNTHÉTIQUES (aucune photo réelle). Toujours signalées comme démo."""
from __future__ import annotations
import numpy as np


def scene(h: int, w: int, seed: int = 0, color: bool = True) -> np.ndarray:
    """Positif synthétique float32 (ciel, soleil, collines, bâtiments, disque) — HxWx3."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    yy, xx = y / h, x / w
    sky = np.stack([0.35 + 0.25 * yy, 0.5 + 0.2 * yy, 0.85 - 0.1 * yy], 2)
    img = sky.copy()
    sun_c = (0.25 + 0.5 * rng.random(), 0.2 + 0.1 * rng.random())
    d = np.hypot(xx - sun_c[0], (yy - sun_c[1]) * h / w)
    img += np.exp(-(d / 0.06) ** 2)[..., None] * np.array([0.7, 0.6, 0.3], np.float32)
    hill = 0.55 + 0.08 * np.sin(xx * 9 + seed) + 0.04 * np.sin(xx * 23 + seed * 2)
    m = (yy > hill)[..., None]
    img = np.where(m, np.array([0.12, 0.3, 0.12], np.float32) * (0.7 + 0.5 * (1 - yy))[..., None], img)
    for i in range(5):
        bx = 0.08 + 0.18 * i + 0.02 * rng.random(); bw = 0.1 + 0.04 * rng.random(); bh = 0.12 + 0.2 * rng.random()
        bm = (xx > bx) & (xx < bx + bw) & (yy > 0.7 - bh) & (yy < 0.78)
        shade = 0.25 + 0.4 * rng.random()
        img = np.where(bm[..., None], np.array([shade, shade * 0.9, shade * 0.8], np.float32), img)
        win = bm & (((xx * 80) % 2) < 1) & (((yy * 60) % 2) < 1)
        img = np.where(win[..., None], np.array([0.9, 0.85, 0.5], np.float32), img)
    face = np.hypot(xx - 0.5, (yy - 0.82) * h / w) < 0.07
    img = np.where(face[..., None], np.array([0.85, 0.62, 0.5], np.float32), img)
    img = np.clip(img, 0.02, 0.97)
    if not color:
        g = img @ np.array([0.3, 0.59, 0.11], np.float32)
        img = np.stack([g, g, g], 2)
    return img.astype(np.float32)


def to_negative(pos: np.ndarray, color: bool, seed: int = 0, bits: int = 16, border: float = 0.03) -> np.ndarray:
    """Simule un scan de négatif : densité, masque orange (couleur), grain, bords opaques du porte-film."""
    rng = np.random.default_rng(seed + 100)
    lin = np.power(pos, 2.2)
    dens = 0.15 + 1.4 * np.power(lin, 0.45)              # plus de lumière = plus de densité
    t = np.power(10, -dens * 0.5)                         # transmittance
    if color:
        mask = np.array([0.95, 0.62, 0.38], np.float32)
        t = t * mask
    t = np.clip(t / t.max() * 0.92, 0, 1)
    scan = np.power(t, 1 / 2.2)
    grain = rng.normal(0, 0.006, scan.shape[:2]).astype(np.float32)[..., None]
    scan = np.clip(scan + grain, 0, 1)
    h, w = scan.shape[:2]
    bx, by = int(w * border), int(h * border)
    scan[:by] = 0.0; scan[h - by:] = 0.0; scan[:, :bx] = 0.0; scan[:, w - bx:] = 0.0
    if bits == 16:
        return (scan * 65535 + .5).astype(np.uint16)
    return (scan * 255 + .5).astype(np.uint8)


def write_demo_set(folder, n_each: int = 3, long_side: int = 1800) -> list[str]:
    import tifffile
    from pathlib import Path
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    out = []
    w = long_side; h = int(w * 2 / 3)
    for i in range(n_each * 2):
        color = i % 2 == 0
        pos = scene(h, w, seed=i, color=color)
        neg = to_negative(pos, color, seed=i)
        name = f"DEMO_{'couleur' if color else 'nb'}_{i // 2 + 1}.tiff"
        tifffile.imwrite(folder / name, neg, photometric="rgb", compression="zlib")
        out.append(str(folder / name))
    return out
