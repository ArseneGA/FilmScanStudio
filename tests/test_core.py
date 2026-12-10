import json
import numpy as np, tifffile, cv2
from PIL import Image
from filmscan.core import imageio, develop as dv, geometry as geo, analysis, export
from filmscan.core.recipe import Recipe, Develop
from filmscan.core.pipeline import Source, render
from filmscan.core.convert import convert_all_methods


def test_recipe_roundtrip():
    r = Recipe(); r.develop.ev = .7; r.geometry.crop = [.1, .1, .9, .9]; r.convert.base_color = [.9, .5, .3]
    assert Recipe.from_json(r.to_json()) == r
    assert Recipe.from_dict({"develop": {"ev": 1, "inconnu": 3}}).develop.ev == 1   # clés inconnues ignorées


def test_load_16bit_keeps_depth(gray_neg16):
    p, _ = gray_neg16
    raw, info = imageio.load_raw(p)
    assert raw.dtype == np.uint16 and info.container_bits == 16
    assert info.effective_bits == 16                      # vrais 16 bits (bruit fin)
    assert imageio.to_float(raw).dtype == np.float32


def test_effective_bits_detects_fake_16(tmp_path):
    a8 = (np.random.default_rng(0).random((64, 64, 3)) * 255).astype(np.uint8)
    fake = a8.astype(np.uint16) * 257                     # 8 bits dilatés dans 16
    assert imageio.estimate_effective_bits(fake) == 8
    twelve = (np.random.default_rng(0).integers(0, 4096, (64, 64, 3)) * 16).astype(np.uint16)
    assert imageio.estimate_effective_bits(twelve) == 12


def test_bw_conversion_recovers_scene(gray_neg16):
    p, pos = gray_neg16
    s = Source(str(p))
    r = Recipe(); r.convert.film_type = "bw_neg"; r.convert.method = "levels"; r.geometry.frame_auto = True
    r.geometry.crop = [14 / 388, 10 / 260, 1 - 14 / 388, 1 - 10 / 260]
    res = s.render_full(r)
    out = res.image[..., 0]
    assert out.shape == pos.shape and res.image.dtype == np.float32
    # le positif doit être fortement corrélé (monotone) à la scène d'origine
    assert np.corrcoef(out.ravel(), pos.ravel())[0, 1] > 0.97


def test_color_mask_removed(color_neg8):
    p, pos = color_neg8
    s = Source(str(p))
    r = Recipe(); r.geometry.crop = None; r.convert.film_type = "color_neg"; r.convert.method = "levels"
    r.convert.wb_auto = False
    res = s.render_full(r)
    m = res.image.reshape(-1, 3).mean(0)
    assert res.image.shape[2] == 3
    assert m.max() - m.min() < 0.12, m                    # plus de dominante orange


def test_all_methods_differ_and_finite(color_neg8):
    s = Source(str(color_neg8[0]))
    outs = convert_all_methods(s.preview(), Recipe().convert)
    assert set(outs) == {"levels", "density", "ratio"}
    for o in outs.values():
        assert np.isfinite(o).all()


def test_locked_values_reused(gray_neg16):
    s = Source(str(gray_neg16[0])); r = Recipe(); r.convert.film_type = "bw_neg"; r.convert.method = "levels"
    st = s.render_preview(r).stats
    r2 = r.copy(); r2.convert.locked = {"lo": st["lo"], "hi": st["hi"], "method": "levels"}
    a = s.render_preview(r).image; b = s.render_preview(r2).image
    assert np.allclose(a, b, atol=1e-5)


def test_develop_neutral_is_identity():
    x = np.random.default_rng(0).random((32, 32, 3)).astype(np.float32)
    assert np.allclose(dv.develop(x, Develop()), x, atol=1e-6)


def test_develop_ev_and_clipping_no_8bit():
    x = np.full((8, 8, 3), 0.18, np.float32)
    up = dv.develop(x, Develop(ev=1.0)); dn = dv.develop(x, Develop(ev=-1.0))
    assert up.mean() > x.mean() > dn.mean()
    # linéaire : +1 EV double la lumière linéaire
    assert abs((up[0, 0, 0] ** 2.2) / (0.18 ** 2.2) - 2) < 0.01
    out = dv.develop(np.linspace(0, 1, 100000, dtype=np.float32).reshape(-1, 1, 1), Develop(contrast=10))
    assert len(np.unique(out)) > 60000                    # précision float conservée (pas 256 niveaux)


def test_curves_and_mixer():
    x = np.tile(np.linspace(0, 1, 256, dtype=np.float32), (4, 1))[..., None].repeat(3, 2)
    d = Develop(curve_l=[[0, 0], [.5, .7], [1, 1]])
    y = dv.develop(x, d)
    assert y[0, 128, 0] > x[0, 128, 0] + .1 and (np.diff(y[0, :, 0]) >= -1e-6).all()   # monotone
    m = dv.develop(x * np.array([1, 0, 0], np.float32), Develop(bw_mix=[1, 0, 0]))
    assert m.shape[2] == 1


def test_detail_off_by_default_and_options_work():
    x = np.random.default_rng(1).random((64, 64, 3)).astype(np.float32)
    assert np.allclose(dv.develop(x, Develop()), x, atol=1e-6)        # grain intact
    assert not np.allclose(dv.develop(x, Develop(sharpen=80)), x)
    assert dv.develop(x, Develop(denoise=50)).std() <= x.std()
    assert dv.develop(x, Develop(grain_reduction=60)).std() < x.std()


def test_geometry():
    img = np.zeros((100, 200, 3), np.float32)
    from filmscan.core.recipe import Geometry
    assert geo.apply_geometry(img, Geometry(rotate90=1)).shape[:2] == (200, 100)
    assert geo.apply_geometry(img, Geometry(crop=[0, 0, .5, .5])).shape[:2] == (50, 100)
    a = geo.apply_geometry(img, Geometry(angle=3.0)).shape
    assert a[0] < 100 and a[1] < 200                                    # auto-crop après redressement
    r = geo.fit_aspect([0, 0, 1, 1], 1.0, 200, 100)
    assert abs((r[2] - r[0]) * 200 - (r[3] - r[1]) * 100) < 1e-6


def test_detect_frame_ignores_black_border(gray_neg16):
    raw, _ = imageio.load_raw(gray_neg16[0])
    x0, y0, x1, y1 = analysis.detect_frame(imageio.to_float(raw))
    assert 0.02 < x0 < 0.08 and 0.92 < x1 < 0.99 and y0 > 0.02


def test_film_type_detection(color_neg8, gray_neg16):
    s = Source(str(color_neg8[0])); assert analysis.detect_film_type(s.preview())[0] == "color_neg"
    s = Source(str(gray_neg16[0])); assert analysis.detect_film_type(s.preview())[0] == "bw_neg"


def test_histogram_and_clipping():
    x = np.zeros((10, 10, 3), np.float32); x[:5] = 1
    h = analysis.histogram(x)
    assert set(h) == {"lum", "r", "g", "b"} and h["lum"].sum() == 100
    lo, hi = analysis.clip_percent(x); assert lo == 50 and hi == 50


def test_export_formats_real_files(gray_neg16, tmp_path):
    from filmscan.core.export import export_photo, ExportOptions
    p, _ = gray_neg16
    src = Source(str(p)); r = Recipe(); r.convert.film_type = "bw_neg"; r.geometry.frame_auto = False
    photo = {"raw_path": str(p), "name": "t", "frame": 1}; roll = {"name": "R", "date": "2026-01-01"}
    # TIFF 16 bits monochrome (sortie N&B)
    out = export_photo(photo, r, roll, ExportOptions(fmt="tiff16"), 1, tmp_path / "o", src)
    tif = [o for o in out][0]
    with tifffile.TiffFile(tif) as tf:
        pg = tf.pages[0]; a = pg.asarray()
        assert a.dtype == np.uint16 and a.ndim == 2 and a.shape == (src.info.height, src.info.width)
        assert pg.compression.name in ("ADOBE_DEFLATE", "DEFLATE")
    assert len(np.unique(a)) > 1000                        # vraies 16 bits, pas 256 niveaux
    from conftest import assert_tiff_ok
    assert_tiff_ok(tif, width=src.info.width, height=src.info.height, channels=1, bits=16, min_effective_bits=12)
    # PNG 16 bits
    p16 = export_photo(photo, r, roll, ExportOptions(fmt="png16"), 2, tmp_path / "o", src)[0]
    b = cv2.imread(str(p16), cv2.IMREAD_UNCHANGED); assert b.dtype == np.uint16
    # PNG 8, JPEG
    assert cv2.imread(str(export_photo(photo, r, roll, ExportOptions(fmt="png8"), 3, tmp_path / "o", src)[0]),
                      cv2.IMREAD_UNCHANGED).dtype == np.uint8
    j = export_photo(photo, r, roll, ExportOptions(fmt="jpeg", jpeg_quality=80, resize_long=200), 4, tmp_path / "o", src)[0]
    im = Image.open(j); assert max(im.size) == 200
    # jamais d'écrasement
    again = export_photo(photo, r, roll, ExportOptions(fmt="tiff16"), 1, tmp_path / "o", src)[0]
    assert again != tif and tif.exists()
    # original intact
    assert tifffile.imread(p).dtype == np.uint16


def test_export_color_tiff_icc_and_both(color_neg8, tmp_path):
    from filmscan.core.export import export_photo, ExportOptions
    p, _ = color_neg8
    r = Recipe(); r.convert.film_type = "color_neg"
    outs = export_photo({"raw_path": str(p), "name": "c", "frame": 2}, r, {"name": "R", "date": ""},
                        ExportOptions(fmt="tiff16", kind="both"), 5, tmp_path / "o")
    assert len(outs) == 2
    pos = [o for o in outs if o.stem.endswith("_POS")][0]; neg = [o for o in outs if o.stem.endswith("_NEG")][0]
    with tifffile.TiffFile(pos) as tf:
        assert tf.pages[0].asarray().dtype == np.uint16 and tf.pages[0].asarray().shape[2] == 3
        assert tf.pages[0].tags.get("InterColorProfile") is not None
    # négatif brut d'une source 8 bits : jamais présenté comme du 16 bits
    assert tifffile.imread(neg).dtype == np.uint8
    assert json.loads(pos.with_suffix(".json").read_text())["acquisition"]["effective_bits"] == 8


def test_contact_sheet(tmp_path):
    items = [(f"i{i}", np.random.default_rng(i).random((50, 70, 3)).astype(np.float32)) for i in range(7)]
    p = export.contact_sheet(items, tmp_path / "planche", cols=4, title="Test")
    assert Image.open(p).size[0] > 400


def test_frame_auto_crops_film_border(gray_neg16):
    s = Source(str(gray_neg16[0])); r = Recipe(); r.convert.film_type = "bw_neg"
    h, w = s.info.height, s.info.width
    auto = s.render_full(r).image
    assert auto.shape[0] < h and auto.shape[1] < w           # bords opaques écartés
    r.geometry.frame_auto = False
    assert s.render_full(r).image.shape[:2] == (h, w)
    r.geometry.crop = [0.1, 0.1, 0.6, 0.6]                   # le recadrage manuel prime
    assert s.render_full(r).image.shape[1] == round(w * .5)
