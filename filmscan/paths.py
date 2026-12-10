"""Emplacements : racine du logiciel, SANE isolé, données utilisateur."""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SANE_PREFIX = Path(os.environ.get("FSS_PREFIX", ROOT / "prefix"))
DATA_DIR = Path(os.environ.get("FSS_DATA", Path.home() / ".local/share/filmscanstudio"))
CONFIG_DIR = Path(os.environ.get("FSS_CONFIG", Path.home() / ".config/filmscanstudio"))
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "filmscanstudio"


def ensure_dirs():
    for d in (DATA_DIR, CONFIG_DIR, LOG_DIR, CACHE_DIR, CACHE_DIR / "thumbs"):
        d.mkdir(parents=True, exist_ok=True)
