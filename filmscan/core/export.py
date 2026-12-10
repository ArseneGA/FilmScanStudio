"""Export : TIFF 8/16, PNG 8/16, JPEG ; négatif brut et/ou positif ; planche-contact."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import json, os, time
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from . import imageio
from .recipe import Recipe
from .pipeline import Source

FORMATS = {
    "tiff16": ("tif", 16), "tiff8": ("tif", 8), "png16": ("png", 16), "png8": ("png", 8), "jpeg": ("jpg", 8),
}
SOFTWARE = "FilmScan Studio"


@dataclass
class ExportOptions:
    fmt: str = "tiff16"
    kind: str = "positive"            # positive | negative | both
    resize_long: int | None = None    # côté long en pixels (None = natif)
    jpeg_quality: int = 95
    embed_icc: bool = True
    compression: str = "zlib"         # zlib | none (TIFF) -- sans perte
    metadata: bool = True
    naming: str = "{roll}_{n:03d}_{name}"
    start_number: int = 1
    dest: str = ""


def unique_path(p: Path) -> Path:
    k, q = 1, p
    while q.exists():                                   # jamais d'écrasement
        q = p.with_name(f"{p.stem}_{k}{p.suffix}"); k += 1
    return q


def _resize(img: np.ndarray, long_side: int | None) -> np.ndarray:
    if not long_side:
        return img
    h, w = img.shape[:2]
    k = long_side / max(h, w)
    if abs(k - 1) < 1e-3:
        return img
    out = cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))),
                     interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    return out.reshape(out.shape[0], out.shape[1], -1) if img.ndim == 3 else out


def write_image(path: Path, img: np.ndarray, opt: ExportOptions, note: str = "", bits_override=None) -> Path:
    """img float32 HxWxC (C=1 ou 3). Écrit dans le format choisi et retourne le chemin final."""
    ext, bits = FORMATS[opt.fmt]
    bits = bits_override or bits
    mono = img.ndim == 3 and img.shape[2] == 1
    data = img[..., 0] if mono else img
    icc = imageio.srgb_icc() if (opt.embed_icc and not mono) else None
    p = unique_path(path.with_suffix("." + ext))
    desc = f"{SOFTWARE}. {note}" if opt.metadata else ""
    # écriture atomique : fichier temporaire puis renommage (jamais de fichier final tronqué)
    tmp = p.with_name(f".{p.stem}.part.{ext}")
    try:
        if ext == "tif":
            imageio.save_tiff(tmp, data, bits=bits, icc=icc, compression=opt.compression, description=desc)
        elif ext == "png":
            imageio.save_png(tmp, data, bits=bits, icc=icc)
        else:
            if mono:
                data = np.repeat(data[..., None], 3, axis=2)
            imageio.save_jpeg(tmp, data, quality=opt.jpeg_quality, icc=icc)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return p


def _raw_to_float_native(raw: np.ndarray):
    return imageio.to_float(raw)


def export_photo(photo: dict, recipe: Recipe, roll: dict, opt: ExportOptions, n: int, dest: Path,
                 src: Source | None = None) -> list[Path]:
    src = src or Source(photo["raw_path"])
    base = opt.naming.format(roll=roll["name"], n=n, name=photo["name"], frame=photo.get("frame") or 0,
                             date=roll.get("date") or "")
    base = "".join(c if c not in '/\\:*?"<>|' else "_" for c in base)
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    info = src.info
    honest = (f"Acquisition: conteneur {info.container_bits} bits, profondeur effective estimée "
              f"{info.effective_bits} bits. Traitement float32.")
    if opt.kind in ("negative", "both"):
        neg = _resize(imageio.to_float(src.raw), opt.resize_long)
        # le négatif brut garde la profondeur d'origine (jamais de fausse profondeur)
        nb = 16 if info.container_bits == 16 else 8
        o = ExportOptions(**{**opt.__dict__, "fmt": opt.fmt if FORMATS[opt.fmt][1] <= nb or opt.fmt == "jpeg" else
                             ("tiff8" if opt.fmt.startswith("tiff") else "png8")})
        out.append(write_image(dest / f"{base}_NEG", neg, o, "Négatif brut. " + honest))
    if opt.kind in ("positive", "both"):
        res = src.render_full(recipe)
        img = _resize(res.image, opt.resize_long)
        out.append(write_image(dest / (f"{base}_POS" if opt.kind == "both" else base), img, opt,
                               f"Positif développé ({res.film_type}). " + honest))
        src.release_full()
    if opt.metadata:
        side = out[-1].with_suffix(".json")
        side = unique_path(side)
        side.write_text(json.dumps({"software": SOFTWARE, "source": photo["raw_path"], "recipe": recipe.to_dict(),
                                    "acquisition": {"container_bits": info.container_bits,
                                                    "effective_bits": info.effective_bits},
                                    "exported": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=2, ensure_ascii=False))
    return out


def contact_sheet(items: list[tuple[str, np.ndarray]], path: Path, cols: int = 6, cell: int = 280,
                  title: str = "", jpeg: bool = False) -> Path:
    """items : [(légende, image float32 HxWxC)] -> planche-contact 8 bits (aperçu, pas un master)."""
    rows = (len(items) + cols - 1) // cols
    pad, cap = 12, 22
    W, H = cols * (cell + pad) + pad, rows * (cell + cap + pad) + pad + (34 if title else 0)
    sheet = Image.new("RGB", (W, H), (24, 24, 26))
    d = ImageDraw.Draw(sheet)
    top = 0
    if title:
        d.text((pad, 10), title, fill=(220, 220, 220)); top = 34
    for i, (label, im) in enumerate(items):
        r, c = divmod(i, cols)
        u8 = imageio.thumbnail_u8(im, cell)
        pim = Image.fromarray(u8 if u8.ndim == 3 and u8.shape[2] == 3 else u8.reshape(u8.shape[0], u8.shape[1]), )
        pim = pim.convert("RGB")
        x = pad + c * (cell + pad) + (cell - pim.width) // 2
        y = top + pad + r * (cell + cap + pad) + (cell - pim.height) // 2
        sheet.paste(pim, (x, y))
        d.text((pad + c * (cell + pad), top + pad + r * (cell + cap + pad) + cell + 4), label[:36], fill=(170, 170, 175))
    p = unique_path(path.with_suffix(".jpg" if jpeg else ".png"))
    sheet.save(p, quality=92) if jpeg else sheet.save(p)
    return p
