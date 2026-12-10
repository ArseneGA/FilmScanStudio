"""Accélérations Rust optionnelles (module compilé `filmscan_rs`, dossier rust/).

Repli Python automatique si le module est absent ; FSS_NO_RUST=1 force la version Python.
Seules les fonctions dont la mesure (bench/bench_core.py) montre un gain sont accélérées :
courbes (apply_lut), étapes pixel à pixel de develop(), cœur des conversions densité/rapport.
Écart toléré avec Python : voir tests/test_accel.py et docs/RUST.md.
"""
from __future__ import annotations
import os

try:
    import filmscan_rs as rs
except ImportError:            # module non compilé : tout passe par NumPy
    rs = None


def enabled() -> bool:
    return rs is not None and os.environ.get("FSS_NO_RUST", "") != "1"


def status() -> str:
    if rs is None:
        return "Python (module Rust absent)"
    return "Python (FSS_NO_RUST=1)" if not enabled() else f"Rust filmscan_rs {rs.__version__}"
