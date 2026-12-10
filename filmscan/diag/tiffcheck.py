"""Mesures objectives d'un TIFF produit par le scanner (ou par les tests).

Rien n'est supposé : chaque valeur est calculée à partir du fichier.
  - intégrité : lecture complète, segments de données dans les limites du fichier, octets attendus ;
  - géométrie : largeur, hauteur, canaux, profondeur du conteneur ;
  - profondeur effective : part des valeurs multiples de 16 (et de 257), nombre de niveaux distincts
    par canal, estimation des bits utiles ;
  - saturation : part des valeurs à 0 et au maximum du conteneur ;
  - lignes suspectes : lignes nulles, constantes, identiques à la précédente, bloc nul final.

Utilisable en ligne de commande : python -m filmscan.diag.tiffcheck fichier.tiff [--json]
"""
from __future__ import annotations
import json
import math
import os
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
import numpy as np

# Seuils des verdicts (documentés dans docs/validation/PROCEDURE.md)
DUP_LINES_MAX_FRAC = 0.005        # lignes non constantes identiques à la précédente : au plus 0,5 %
ZERO_TAIL_MAX_FRAC = 0.02         # bloc final de lignes nulles (transfert interrompu) : moins de 2 %
EMPTY_IMAGE_FRAC = 0.98           # image « vide » : plus de 98 % des valeurs à 0 ou au maximum
GEOMETRY_TOL_FRAC = 0.01          # écart toléré à la taille nominale (mm × dpi) : 1 % + 4 px
GEOMETRY_TOL_PX = 4


@dataclass
class ChannelStats:
    min: int
    max: int
    mean: float
    levels: int                   # nombre de valeurs distinctes
    frac_mult16: float            # part des valeurs multiples de 16
    frac_mult257: float           # part des valeurs multiples de 257 (8 bits dilatés)
    frac_zero: float
    frac_max: float               # part des valeurs au maximum du conteneur


@dataclass
class TiffReport:
    path: str
    file_size: int = 0
    readable: bool = False
    error: str = ""
    pages: int = 0
    width: int = 0
    height: int = 0
    channels: int = 0
    dtype: str = ""
    container_bits: int = 0
    compression: str = ""
    photometric: str = ""
    data_bytes: int = 0                  # octets de pixels décodés
    segments_in_file: bool = False       # tous les segments (strips/tuiles) sont dans le fichier
    effective_bits: int = 0              # bits utiles (multiples communs des valeurs)
    levels_bits: float = 0.0             # log2(nombre max de niveaux distincts d'un canal)
    frac_mult16: float = 0.0             # tous canaux
    channels_stats: list = field(default_factory=list)
    zero_lines: int = 0
    const_lines: int = 0
    dup_lines: int = 0                   # lignes non constantes identiques à la précédente
    zero_tail: int = 0                   # lignes nulles consécutives en fin d'image
    first_bad_lines: list = field(default_factory=list)
    sat_frac: float = 0.0                # part des valeurs à 0 ou au maximum

    def to_dict(self):
        return asdict(self)


def _effective_bits(arr: np.ndarray, uniq: np.ndarray | None = None) -> int:
    cbits = arr.dtype.itemsize * 8
    if cbits == 8:
        return 8
    u = (uniq if uniq is not None else np.unique(arr)).astype(np.int64)
    if u.size and np.all(u % 257 == 0):
        return 8
    for b in range(1, 16):
        if np.all(u % (1 << (16 - b)) == 0):
            return b
    return 16


def analyze(path: str | os.PathLike) -> TiffReport:
    import tifffile
    p = Path(path)
    r = TiffReport(path=str(p))
    try:
        r.file_size = p.stat().st_size
    except OSError as e:
        r.error = f"fichier absent : {e}"
        return r
    if r.file_size == 0:
        r.error = "fichier vide (0 octet)"
        return r
    try:
        with tifffile.TiffFile(str(p)) as tf:
            r.pages = len(tf.pages)
            page = tf.pages[0]
            offs, cnts = page.dataoffsets, page.databytecounts
            r.segments_in_file = bool(offs) and all(o + c <= r.file_size for o, c in zip(offs, cnts)) \
                and all(c > 0 for c in cnts)
            r.compression = getattr(page.compression, "name", str(page.compression))
            r.photometric = getattr(page.photometric, "name", str(page.photometric))
            arr = page.asarray(maxworkers=1)
    except Exception as e:                       # fichier tronqué, en-tête invalide…
        r.error = f"lecture TIFF impossible : {type(e).__name__}: {e}"
        return r
    if arr.ndim == 3 and arr.shape[0] in (3, 4) and arr.shape[-1] not in (3, 4):
        arr = np.moveaxis(arr, 0, -1)
    if arr.ndim == 2:
        arr = arr[..., None]
    r.readable = True
    r.height, r.width, r.channels = arr.shape
    r.dtype = str(arr.dtype)
    r.container_bits = arr.dtype.itemsize * 8
    r.data_bytes = int(arr.nbytes)
    vmax = np.iinfo(arr.dtype).max if arr.dtype.kind in "ui" else 1.0

    allu = []
    for c in range(r.channels):
        ch = arr[..., c]
        u, counts = np.unique(ch, return_counts=True)
        u = u.astype(np.int64)                    # évite les débordements (uint8 % 257)
        allu.append(u)
        n = ch.size
        m16 = counts[(u % 16) == 0].sum() / n if arr.dtype.kind in "ui" else 0.0
        m257 = counts[(u % 257) == 0].sum() / n if arr.dtype.kind in "ui" else 0.0
        r.channels_stats.append(ChannelStats(
            int(u[0]), int(u[-1]), float(ch.mean()), int(u.size), float(m16), float(m257),
            float((ch == 0).mean()), float((ch == vmax).mean())))
    flat_u = np.unique(np.concatenate(allu))
    r.effective_bits = _effective_bits(arr, flat_u)
    r.levels_bits = round(math.log2(max(cs.levels for cs in r.channels_stats)), 2)
    r.frac_mult16 = float(np.mean([cs.frac_mult16 for cs in r.channels_stats]))
    r.sat_frac = float(((arr == 0) | (arr == vmax)).mean())

    rows = arr.reshape(r.height, -1)
    rmin, rmax = rows.min(axis=1), rows.max(axis=1)
    const = rmin == rmax
    zero = const & (rmax == 0)
    same = np.zeros(r.height, bool)
    same[1:] = (rows[1:] == rows[:-1]).all(axis=1)
    dup = same & ~const
    r.zero_lines, r.const_lines, r.dup_lines = int(zero.sum()), int(const.sum()), int(dup.sum())
    tail = 0
    for z in zero[::-1]:
        if not z:
            break
        tail += 1
    r.zero_tail = tail
    r.first_bad_lines = [int(i) for i in np.flatnonzero(dup | zero)[:10]]
    return r


@dataclass
class Expectation:
    width: int | None = None
    height: int | None = None
    channels: int | None = None
    container_bits: int | None = None
    nominal_width: float | None = None     # taille théorique (mm / 25,4 × dpi), avec tolérance
    nominal_height: float | None = None
    bytes_read: int | None = None          # « read N bytes in total » annoncé par scanimage -v


def nominal_size(dpi: int, width_mm: float = 24.0, height_mm: float = 36.0) -> tuple[float, float]:
    return width_mm / 25.4 * dpi, height_mm / 25.4 * dpi


def verdict(r: TiffReport, exp: Expectation) -> tuple[bool, list[str]]:
    """(PASS ?, raisons). Jamais PASS si une mesure manque."""
    why = []
    if not r.readable:
        return False, [r.error or "illisible"]
    if not r.segments_in_file:
        why.append("segments de données hors du fichier (fichier tronqué)")
    if exp.width is not None and r.width != exp.width:
        why.append(f"largeur {r.width} ≠ {exp.width} annoncée")
    if exp.height is not None and r.height != exp.height:
        why.append(f"hauteur {r.height} ≠ {exp.height} annoncée")
    for got, nom, name in ((r.width, exp.nominal_width, "largeur"), (r.height, exp.nominal_height, "hauteur")):
        if nom is not None and abs(got - nom) > nom * GEOMETRY_TOL_FRAC + GEOMETRY_TOL_PX:
            why.append(f"{name} {got} trop éloignée de la valeur nominale {nom:.1f}")
    if exp.channels is not None and r.channels != exp.channels:
        why.append(f"{r.channels} canal(aux) au lieu de {exp.channels}")
    if exp.container_bits is not None and r.container_bits != exp.container_bits:
        why.append(f"conteneur {r.container_bits} bits au lieu de {exp.container_bits}")
    if exp.bytes_read is not None and exp.width and exp.height and exp.channels and exp.container_bits:
        need = exp.width * exp.height * exp.channels * exp.container_bits // 8
        if exp.bytes_read != need:
            why.append(f"scanimage a lu {exp.bytes_read} octets, {need} attendus")
    if r.dup_lines > DUP_LINES_MAX_FRAC * r.height:
        why.append(f"{r.dup_lines} lignes dupliquées (> {DUP_LINES_MAX_FRAC:.1%})")
    if r.zero_tail >= max(2, ZERO_TAIL_MAX_FRAC * r.height):
        why.append(f"{r.zero_tail} lignes nulles en fin d'image (transfert interrompu ?)")
    if r.sat_frac > EMPTY_IMAGE_FRAC:
        why.append(f"image vide ou saturée ({r.sat_frac:.1%} des valeurs à 0 ou au maximum)")
    return not why, why


def summary_line(r: TiffReport) -> str:
    if not r.readable:
        return f"ILLISIBLE : {r.error}"
    lv = "/".join(str(c.levels) for c in r.channels_stats)
    return (f"{r.width}x{r.height}x{r.channels} {r.container_bits} bits, bits utiles {r.effective_bits}, "
            f"niveaux {lv}, multiples de 16 {r.frac_mult16:.1%}, saturation {r.sat_frac:.2%}, "
            f"lignes nulles {r.zero_lines}, dupliquées {r.dup_lines}")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in a
    files = [x for x in a if x != "--json"]
    if not files:
        print(__doc__); return 2
    code = 0
    for f in files:
        r = analyze(f)
        if as_json:
            print(json.dumps(r.to_dict(), ensure_ascii=False))
        else:
            print(f"{Path(f).name}: {summary_line(r)}")
        code |= 0 if r.readable else 1
    return code


if __name__ == "__main__":
    sys.exit(main())
