import os, sys, tempfile
from pathlib import Path
import numpy as np, pytest, tifffile
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def make_scene(h=240, w=360, seed=1):
    """Scène synthétique positive float [0.03..0.95] avec dégradé, formes et grain."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = 0.05 + 0.85 * (x / w)
    base[h // 4: h // 2, w // 4: w // 2] = 0.8
    base[h // 2: 3 * h // 4, w // 2: 3 * w // 4] = 0.15
    return np.clip(base, 0, 1)


@pytest.fixture
def gray_neg16(tmp_path):
    """Négatif N&B 16 bits réel (valeurs réparties sur >8 bits) : pos -> négatif simulé."""
    pos = make_scene()
    rng = np.random.default_rng(3)
    neg = 0.85 - 0.7 * pos ** 0.8 + rng.normal(0, 0.002, pos.shape)
    neg = np.clip(neg, 0, 1)
    rgb = np.stack([neg] * 3, axis=2)
    # bords de film noirs
    rgb = np.pad(rgb, ((10, 10), (14, 14), (0, 0)))
    u16 = (rgb * 65535).astype(np.uint16)
    p = tmp_path / "neg16.tiff"
    tifffile.imwrite(p, u16, photometric="rgb")
    return p, pos


@pytest.fixture
def color_neg8(tmp_path):
    pos = make_scene()
    rgb_pos = np.stack([pos, pos ** 1.1, pos ** 0.9], axis=2)
    mask = np.array([0.95, 0.6, 0.35], np.float32)       # masque orange
    neg = np.clip(mask * (1 - 0.8 * rgb_pos), 0, 1)
    u8 = (neg * 255 + .5).astype(np.uint8)
    p = tmp_path / "cneg8.tiff"
    tifffile.imwrite(p, u8, photometric="rgb")
    return p, rgb_pos
