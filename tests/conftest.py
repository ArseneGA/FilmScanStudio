import os
os.environ.setdefault("FSS_WARMUP_S", "0")      # pas d'attente de mise en route pendant les tests
os.environ.setdefault("FSS_FRAME_PAUSE", "0")   # pas de pause entre cadres pendant les tests
import os, shutil, sys, tempfile
from pathlib import Path
import numpy as np, pytest, tifffile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# QSettings et caches des tests : jamais dans le vrai dossier personnel
_SANDBOX = Path(tempfile.mkdtemp(prefix="fss-tests-"))
os.environ["XDG_CONFIG_HOME"] = str(_SANDBOX / "config")
os.environ["XDG_CACHE_HOME"] = str(_SANDBOX / "cache")

HERE = Path(__file__).resolve().parent


def pytest_configure(config):
    config.addinivalue_line("markers", "allow_bad_tiff: le test produit volontairement des TIFF invalides")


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


def install_fake_prefix(pre: Path) -> Path:
    """Préfixe SANE factice : faux scanimage (interpréteur courant) + fichiers attendus du pilote."""
    (pre / "bin").mkdir(parents=True, exist_ok=True)
    body = (HERE / "fake_scanimage.py").read_text().split("\n", 1)[1]
    exe = pre / "bin" / "scanimage"
    exe.write_text(f"#!{sys.executable}\n" + body); exe.chmod(0o755)
    shutil.copytree(HERE / "data", pre / "bin" / "data", dirs_exist_ok=True)
    (pre / "lib" / "sane").mkdir(parents=True, exist_ok=True)
    (pre / "lib" / "sane" / "libsane-avision.so.1").write_bytes(b"factice")
    conf = pre / "etc" / "sane.d"; conf.mkdir(parents=True, exist_ok=True)
    (conf / "dll.conf").write_text("avision\n")
    (conf / "avision.conf").write_text("usb 0x0638 0x026a\n")
    return pre


@pytest.fixture
def fake_prefix(tmp_path, monkeypatch):
    from filmscan import paths
    pre = install_fake_prefix(tmp_path / "prefix")
    monkeypatch.setattr(paths, "SANE_PREFIX", pre)
    monkeypatch.setenv("FSS_PREFIX", str(pre))   # hérité par le processus worker (spawn)
    monkeypatch.setenv("FSS_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path / "data")
    monkeypatch.setenv("FAKE_STATE", str(tmp_path / "fake_state"))
    return pre


def assert_tiff_ok(path, width=None, height=None, channels=None, bits=None, min_effective_bits=None):
    """Vérification réelle d'un TIFF : lecture complète, segments dans le fichier, géométrie, profondeur."""
    from filmscan.diag import tiffcheck
    r = tiffcheck.analyze(path)
    assert r.readable and r.segments_in_file, (path, r.error)
    assert r.width > 0 and r.height > 0 and r.dtype in ("uint8", "uint16"), r
    if width is not None:
        assert r.width == width, (r.width, width)
    if height is not None:
        assert r.height == height, (r.height, height)
    if channels is not None:
        assert r.channels == channels, (r.channels, channels)
    if bits is not None:
        assert r.container_bits == bits, (r.container_bits, bits)
    if min_effective_bits is not None:
        assert r.effective_bits >= min_effective_bits, (r.effective_bits, min_effective_bits)
    return r


@pytest.fixture(autouse=True)
def _every_tiff_is_verified(request, tmp_path):
    """Après CHAQUE test : tous les TIFF écrits dans son dossier temporaire sont relus et vérifiés."""
    yield
    if request.node.get_closest_marker("allow_bad_tiff"):
        return
    bad = []
    for f in list(tmp_path.rglob("*.tif")) + list(tmp_path.rglob("*.tiff")):
        if f.is_symlink() or "/prefix/" in str(f):
            continue
        try:
            assert_tiff_ok(f)
        except AssertionError as e:
            bad.append(f"{f.name}: {e}")
    assert not bad, "TIFF invalides produits par le test : " + "; ".join(bad)
    assert not list(tmp_path.rglob("*.part")) and not list(tmp_path.rglob(".*.part.*")), "fichiers temporaires restants"
