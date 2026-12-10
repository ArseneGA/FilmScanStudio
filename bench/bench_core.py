"""Mesure du moteur Python (filmscan/core) sur une image 16 bits 2664 x 3996 (cadre 24x36 à 2820 dpi).

    python bench/bench_core.py [--repeat 3] [--json sortie.json]

Pour chaque étape : temps médian (s) et pic de mémoire Python/NumPy (tracemalloc, Mo).
L'image est synthétique (négatif couleur avec masque orange, grain, 16 bits utiles).
"""
from __future__ import annotations
import argparse, json, os, statistics, sys, tempfile, time, tracemalloc
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from filmscan.core import imageio, analysis, convert as cv, develop as dv  # noqa: E402
from filmscan.core.recipe import Recipe, Develop                           # noqa: E402
from filmscan.core.pipeline import Source, render                          # noqa: E402

H, W = 3996, 2664


def synth_negative(seed=0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    pos = 0.1 + 0.8 * (x / W) * (0.6 + 0.4 * np.sin(y / 300.0) ** 2)
    pos = np.stack([pos, pos ** 1.1, pos ** 0.9], 2)
    mask = np.array([0.95, 0.62, 0.38], np.float32)
    neg = mask * (1 - 0.8 * pos) + rng.normal(0, 0.004, (H, W, 3)).astype(np.float32)
    neg[:, :40] = 0.01; neg[:, -40:] = 0.01                      # bords opaques du porte-film
    return (np.clip(neg, 0, 1) * 65535).astype(np.uint16)


def measure(fn, repeat):
    times, peaks = [], []
    out = None
    for _ in range(repeat):
        tracemalloc.start(); tracemalloc.reset_peak()
        t0 = time.perf_counter(); out = fn(); dt = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
        times.append(dt); peaks.append(peak / 2**20)
    return {"s": round(statistics.median(times), 4), "min_s": round(min(times), 4),
            "peak_mb": round(max(peaks), 1)}, out


def typical_develop() -> Develop:
    return Develop(ev=0.3, contrast=15, highlights=-20, shadows=15, saturation=10, vibrance=10,
                   curve_l=[[0, 0], [0.5, 0.55], [1, 1]])


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--repeat", type=int, default=3); ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = {"image": f"{W}x{H}x3 uint16", "repeat": a.repeat, "numpy": np.__version__, "cpu": os.cpu_count()}
    raw = synth_negative()
    tmp = Path(tempfile.mkdtemp()) / "bench16.tif"
    import tifffile
    tifffile.imwrite(tmp, raw, photometric="rgb")
    st = {}
    st["load_raw (tiff 16 bits)"], _ = measure(lambda: imageio.load_raw(tmp), a.repeat)
    st["estimate_effective_bits"], _ = measure(lambda: imageio.estimate_effective_bits(raw), a.repeat)
    st["to_float"], f = measure(lambda: imageio.to_float(raw), a.repeat)
    st["downscale (aperçu 1600)"], _ = measure(lambda: imageio.downscale(f, 1600), a.repeat)
    st["detect_frame"], _ = measure(lambda: analysis.detect_frame(f), a.repeat)
    st["detect_film_type"], _ = measure(lambda: analysis.detect_film_type(f), a.repeat)
    r = Recipe(); r.convert.film_type = "color_neg"
    for m in ("density", "levels", "ratio"):
        r.convert.method = m
        st[f"invert ({m})"], pos = measure(lambda: cv.invert(f, r.convert, "color_neg"), a.repeat)
    r.convert.method = "density"
    pos = cv.invert(f, r.convert, "color_neg")[0]
    st["develop (neutre)"], _ = measure(lambda: dv.develop(pos, Develop()), a.repeat)
    st["develop (typique)"], _ = measure(lambda: dv.develop(pos, typical_develop()), a.repeat)
    st["develop (netteté 60)"], _ = measure(lambda: dv.develop(pos, Develop(sharpen=60)), a.repeat)
    img = dv.develop(pos, typical_develop())
    st["histogram"], _ = measure(lambda: analysis.histogram(img), a.repeat)
    st["clip_percent"], _ = measure(lambda: analysis.clip_percent(img), a.repeat)
    st["quantification 16 bits"], _ = measure(lambda: imageio._quant(img, 16), a.repeat)
    rr = Recipe(); rr.convert.film_type = "color_neg"; rr.develop = typical_develop()
    st["render_full (total)"], _ = measure(lambda: render(f, rr, max(H, W)), a.repeat)
    s = Source(str(tmp))
    st["render_preview (total)"], _ = measure(lambda: s.render_preview(rr), a.repeat)
    res["stages"] = st
    w = max(len(k) for k in st)
    print(f"{res['image']}, numpy {res['numpy']}, {res['cpu']} CPU, médiane de {a.repeat}")
    for k, v in st.items():
        print(f"  {k:<{w}}  {v['s']:8.3f} s   pic {v['peak_mb']:8.1f} Mo")
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


if __name__ == "__main__":
    main()
