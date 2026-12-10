"""Accélérations Rust (module filmscan_rs) validées contre la version Python de référence.

Tolérance documentée (docs/RUST.md) : |Rust − Python| ≤ 5e-6 en float32 sur [0, 1] et au plus
1 niveau d'écart après quantification 16 bits. Sans module compilé, ces tests sont ignorés et
le moteur utilise NumPy (test_fallback_without_module).
"""
import importlib, os
import numpy as np, pytest
from filmscan.core import accel, develop as dv, convert as cv
from filmscan.core.recipe import Develop, Convert, Recipe
from filmscan.core.pipeline import render

TOL_ABS = 5e-6
TOL_Q16 = 1
needs_rust = pytest.mark.skipif(accel.rs is None, reason="module Rust filmscan_rs non compilé")


def both(monkeypatch, fn):
    monkeypatch.setenv("FSS_NO_RUST", "1"); a = fn()
    monkeypatch.setenv("FSS_NO_RUST", "0"); b = fn()
    return (a[0] if isinstance(a, tuple) else a), (b[0] if isinstance(b, tuple) else b)


def assert_close(a, b):
    assert a.shape == b.shape and a.dtype == b.dtype == np.float32
    assert np.isfinite(b).all() == np.isfinite(a).all()
    d = np.abs(a.astype(np.float64) - b.astype(np.float64))
    assert d.max() <= TOL_ABS, d.max()
    qa = np.round(np.clip(a, 0, 1) * 65535).astype(np.int64)
    qb = np.round(np.clip(b, 0, 1) * 65535).astype(np.int64)
    assert np.abs(qa - qb).max() <= TOL_Q16


@pytest.fixture
def imgs():
    rng = np.random.default_rng(7)
    return ((rng.random((160, 120, 3)) * 1.3 - 0.15).astype(np.float32),
            (rng.random((160, 120, 1)) * 1.3 - 0.15).astype(np.float32),
            (rng.random((160, 120, 3)) * 0.9 + 0.02).astype(np.float32))


@needs_rust
def test_apply_lut_identical(monkeypatch, imgs):
    lut = dv.curve_lut([[0, 0], [0.3, 0.2], [0.7, 0.85], [1, 1]])
    a, b = both(monkeypatch, lambda: dv.apply_lut(imgs[0], lut))
    assert np.array_equal(a, b)                       # même calcul f64 que np.interp


PARAMS = dict(ev=[0, 0.7, -1.2], temperature=[0, 35], tint=[0, -20], blacks=[0, 30], whites=[0, -25],
              shadows=[0, 40], highlights=[0, -50], brightness=[0, 20], contrast=[0, 30, -40], gamma=[1.0, 1.4, 0.7],
              saturation=[0, 25, -100], vibrance=[0, 30], curve_l=[[[0, 0], [1, 1]], [[0, 0], [0.5, 0.6], [1, 1]]],
              curve_b=[[[0, 0], [1, 1]], [[0, 0.05], [1, 0.95]]], clarity=[0, 30], sharpen=[0, 50],
              bw_mix=[None, [0.5, 0.3, 0.2]])


@needs_rust
@pytest.mark.parametrize("seed", range(6))
def test_develop_matches_python(monkeypatch, imgs, seed):
    rng = np.random.default_rng(seed)
    for _ in range(25):
        d = Develop(**{k: v[rng.integers(len(v))] for k, v in PARAMS.items()})
        assert_close(*both(monkeypatch, lambda: dv.develop(imgs[0], d, 0.5)))
        d.bw_mix = None; d.curve_b = [[0, 0], [1, 1]]; d.saturation = d.vibrance = 0
        assert_close(*both(monkeypatch, lambda: dv.develop(imgs[1], d, 0.5)))


@needs_rust
@pytest.mark.parametrize("method", ["density", "ratio", "levels"])
def test_invert_matches_python(monkeypatch, imgs, method):
    neg = imgs[2]
    for ft in ("color_neg", "bw_neg"):
        for c in (Convert(method=method), Convert(method=method, contrast_k=1.3),
                  Convert(method=method, base_color=[0.9, 0.6, 0.4]), Convert(method=method, per_channel=False)):
            assert_close(*both(monkeypatch, lambda: cv.invert(neg, c, ft)))
    # verrouillage pour la pellicule
    st = cv.invert(neg, Convert(method=method), "color_neg")[1]
    lk = Convert(method=method, locked={"lo": st["lo"], "hi": st["hi"], "base": st.get("base", st["hi"]), "method": method})
    assert_close(*both(monkeypatch, lambda: cv.invert(neg, lk, "color_neg")))


@needs_rust
def test_non_contiguous_input(monkeypatch, imgs):
    view = imgs[2][10:150:2, 5:100]                   # vue non contiguë (recadrage)
    assert_close(*both(monkeypatch, lambda: cv.invert(view, Convert(), "color_neg")))
    assert_close(*both(monkeypatch, lambda: dv.develop(imgs[0][::2, ::3], Develop(ev=0.5, contrast=10))))


@needs_rust
def test_full_render_matches(monkeypatch, imgs):
    r = Recipe(); r.convert.film_type = "color_neg"; r.develop = Develop(ev=0.3, contrast=15, saturation=10,
                                                                           curve_l=[[0, 0], [0.5, 0.55], [1, 1]])
    assert_close(*both(monkeypatch, lambda: render(imgs[2], r, 400).image))


def test_fallback_without_module(monkeypatch, imgs):
    """Sans le module Rust (ou FSS_NO_RUST=1), le moteur NumPy est utilisé et fonctionne."""
    monkeypatch.setattr(accel, "rs", None)
    assert not accel.enabled() and "absent" in accel.status()
    out = dv.develop(imgs[0], Develop(ev=0.5, curve_l=[[0, 0], [0.5, 0.6], [1, 1]]))
    assert out.dtype == np.float32 and 0 <= out.min() and out.max() <= 1
    pos, st = cv.invert(imgs[2], Convert(method="density"), "color_neg")
    assert np.isfinite(pos).all()
