"""Emplacements : racine du logiciel, SANE isolé, données utilisateur.

Pilote SANE isolé (préfixe construit par scripts/build_driver.sh) — ordre de recherche :
  1. variable d'environnement FSS_PREFIX ;
  2. fichier de configuration ~/.config/filmscanstudio/driver.conf, ligne « prefix=/chemin » ;
  3. <racine du logiciel>/prefix (dépôt ou installation utilisateur) ;
  4. ~/.local/opt/filmscanstudio-sane (install/install.sh) ;
  5. /opt/filmscanstudio/prefix (paquet .deb ; c'est aussi <racine>/prefix quand l'application y est installée).
Un emplacement n'est retenu que s'il contient bin/scanimage. Les dossiers système (/usr, /usr/local,
/) sont toujours refusés : FilmScan Studio n'utilise JAMAIS le SANE du système.
"""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("FSS_DATA", Path.home() / ".local/share/filmscanstudio"))
CONFIG_DIR = Path(os.environ.get("FSS_CONFIG", Path.home() / ".config/filmscanstudio"))
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "filmscanstudio"

SYSTEM_PREFIXES = {Path("/"), Path("/usr"), Path("/usr/local"), Path("/bin"), Path("/sbin")}
DEB_PREFIX = Path("/opt/filmscanstudio/prefix")


def is_system_prefix(p: Path) -> bool:
    try:
        rp = Path(p).resolve()
    except OSError:
        return True
    return rp in SYSTEM_PREFIXES or str(rp).startswith(("/usr/lib", "/usr/share", "/etc"))


def _config_prefix(config_dir: Path) -> Path | None:
    f = Path(config_dir) / "driver.conf"
    try:
        for line in f.read_text().splitlines():
            line = line.strip()
            if line.startswith("prefix=") and not line.startswith("#"):
                v = line.split("=", 1)[1].strip()
                if v:
                    return Path(os.path.expanduser(v))
    except OSError:
        pass
    return None


def sane_prefix_candidates(env=None, config_dir: Path | None = None) -> list[tuple[str, Path]]:
    env = os.environ if env is None else env
    out = []
    if env.get("FSS_PREFIX"):
        out.append(("FSS_PREFIX", Path(env["FSS_PREFIX"])))
    c = _config_prefix(config_dir or CONFIG_DIR)
    if c:
        out.append(("driver.conf", c))
    out += [("dépôt", ROOT / "prefix"),
            ("installation utilisateur", Path.home() / ".local/opt/filmscanstudio-sane"),
            ("paquet .deb", DEB_PREFIX)]
    return out


def resolve_sane_prefix(env=None, config_dir: Path | None = None) -> tuple[Path, str]:
    """Retourne (préfixe, origine). Si aucun n'est valide, retourne le premier candidat explicite
    (ou <racine>/prefix) : l'erreur NO_BACKEND sera signalée à l'usage, sans repli sur le système."""
    cands = sane_prefix_candidates(env, config_dir)
    for origin, p in cands:
        if is_system_prefix(p):
            continue
        if (p / "bin" / "scanimage").is_file():
            return p, origin
    explicit = [c for c in cands if c[0] in ("FSS_PREFIX", "driver.conf") and not is_system_prefix(c[1])]
    origin, p = explicit[0] if explicit else ("dépôt", ROOT / "prefix")
    return p, origin + " (introuvable)"


SANE_PREFIX, SANE_PREFIX_ORIGIN = resolve_sane_prefix()


def ensure_dirs():
    for d in (DATA_DIR, CONFIG_DIR, LOG_DIR, CACHE_DIR, CACHE_DIR / "thumbs"):
        d.mkdir(parents=True, exist_ok=True)
