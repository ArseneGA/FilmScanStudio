"""Lecture / écriture d'images haute profondeur.

Les données sont chargées telles quelles (uint8/uint16) puis normalisées en
float32 [0..1] par `to_float`. La profondeur du *conteneur* est conservée dans
`ImageInfo.container_bits`; la profondeur *réelle* (bits utiles) est estimée par
`estimate_effective_bits` à partir de l'histogramme (jamais supposée).
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import threading
import numpy as np
import tifffile

_LOAD_LOCK = threading.Lock()   # décodages TIFF sérialisés : le décodeur multithread plantait sous charge
from PIL import Image


@dataclass
class ImageInfo:
    width: int
    height: int
    channels: int
    container_bits: int
    effective_bits: int
    icc: bytes | None = None
    path: str = ""


def load_raw(path: str | Path) -> tuple[np.ndarray, ImageInfo]:
    """Charge TIFF/PNG/JPEG sans conversion de profondeur. Retourne (HxWxC ou HxW, info)."""
    p = Path(path)
    icc = None
    if p.suffix.lower() in (".tif", ".tiff"):
        with _LOAD_LOCK, tifffile.TiffFile(str(p)) as tf:
            page = tf.pages[0]
            arr = page.asarray(maxworkers=1)
            tag = page.tags.get("InterColorProfile")
            if tag is not None:
                icc = bytes(tag.value)
            # 0 = WhiteIsZero : valeurs inversées par convention TIFF
            photometric = page.photometric.value if hasattr(page.photometric, "value") else int(page.photometric)
            if photometric == 0 and arr.ndim == 2:
                arr = np.iinfo(arr.dtype).max - arr
    else:
        im = Image.open(p)
        icc = im.info.get("icc_profile")
        if im.mode in ("I;16", "I;16B", "I;16L"):
            arr = np.array(im, dtype=np.uint16)
        else:
            if im.mode not in ("L", "RGB"):
                im = im.convert("RGB")
            arr = np.array(im)
    if arr.ndim == 3:
        if arr.shape[0] in (3, 4) and arr.shape[-1] not in (3, 4):
            arr = np.moveaxis(arr, 0, -1)
        if arr.shape[2] == 4:
            arr = arr[..., :3]
        if arr.shape[2] == 1:
            arr = arr[..., 0]
    if arr.dtype not in (np.uint8, np.uint16):
        if arr.dtype.kind == "f":
            arr = (np.clip(arr, 0, 1) * 65535 + .5).astype(np.uint16)
        else:
            arr = arr.astype(np.uint16)
    h, w = arr.shape[:2]
    ch = 1 if arr.ndim == 2 else arr.shape[2]
    info = ImageInfo(w, h, ch, arr.dtype.itemsize * 8, estimate_effective_bits(arr), icc, str(p))
    return arr, info


def estimate_effective_bits(arr: np.ndarray) -> int:
    """Estime les bits réellement porteurs d'information.

    Test honnête : si les valeurs 16 bits sont toutes des multiples de 257
    (8 bits dilatés) ou de 16 (12 bits dilatés), le capteur n'a pas fourni plus.
    """
    cbits = arr.dtype.itemsize * 8
    if cbits == 8:
        return 8
    sample = arr.reshape(-1)
    if sample.size > 2_000_000:
        sample = sample[:: sample.size // 2_000_000]
    u = np.unique(sample)
    if np.all(u % 257 == 0):
        return 8
    # plus petit nombre de bits b tel que toutes les valeurs soient multiples de 2^(16-b)
    for b in range(9, 16):
        if np.all(u % (1 << (16 - b)) == 0):
            return b
    return 16


def to_float(arr: np.ndarray) -> np.ndarray:
    """uint8/uint16 -> float32 [0..1] (aucune perte, pas de réduction à 8 bits)."""
    if arr.dtype == np.uint8:
        return arr.astype(np.float32) / 255.0
    if arr.dtype == np.uint16:
        return arr.astype(np.float32) / 65535.0
    return arr.astype(np.float32)


def downscale(img: np.ndarray, max_side: int) -> np.ndarray:
    """Aperçu réduit (moyenne par zone) d'une image float32."""
    import cv2
    h, w = img.shape[:2]
    k = max_side / max(h, w)
    if k >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)


def thumbnail_u8(img: np.ndarray, max_side: int = 256) -> np.ndarray:
    small = downscale(img, max_side)
    return (np.clip(small, 0, 1) * 255 + .5).astype(np.uint8)


# ---------------------------------------------------------------- export
def _quant(img: np.ndarray, bits: int) -> np.ndarray:
    img = np.clip(img, 0, 1)
    if bits == 16:
        return (img * 65535 + .5).astype(np.uint16)
    return (img * 255 + .5).astype(np.uint8)


def save_tiff(path, img: np.ndarray, bits=16, icc: bytes | None = None, compression="zlib",
              description: str = "", dpi: float | None = None):
    """TIFF 8/16 bits par canal (RGB ou monochrome). Compression sans perte."""
    data = _quant(img, bits)
    import unicodedata
    description = unicodedata.normalize("NFKD", description).encode("ascii", "ignore").decode()
    extratags = []
    if icc:
        extratags.append((34675, 7, len(icc), icc, True))
    kw = {}
    if dpi:
        kw.update(resolution=(dpi, dpi), resolutionunit="INCH")
    tifffile.imwrite(str(path), data, photometric="minisblack" if data.ndim == 2 else "rgb",
                     compression=compression if compression != "none" else None,
                     predictor=(compression == "zlib"), description=description or None,
                     extratags=extratags, **kw)


def save_png(path, img: np.ndarray, bits=16, icc: bytes | None = None):
    import cv2
    data = _quant(img, bits)
    if data.ndim == 3:
        data = data[..., ::-1]  # OpenCV = BGR
    ok, buf = cv2.imencode(".png", data, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not ok:
        raise IOError("encodage PNG impossible")
    raw = buf.tobytes()
    if icc:
        raw = _png_insert_iccp(raw, icc)
    Path(path).write_bytes(raw)


def _png_insert_iccp(png: bytes, icc: bytes) -> bytes:
    import zlib, struct
    body = b"ICC\x00\x00" + zlib.compress(icc)
    chunk = struct.pack(">I", len(body)) + b"iCCP" + body + struct.pack(">I", zlib.crc32(b"iCCP" + body))
    pos = 8 + 4 + 4 + 13 + 4  # signature + IHDR complet
    return png[:pos] + chunk + png[pos:]


def save_jpeg(path, img: np.ndarray, quality=95, icc: bytes | None = None):
    data = _quant(img, 8)
    im = Image.fromarray(data)
    im.save(str(path), "JPEG", quality=int(quality), subsampling=0, icc_profile=icc, optimize=True)


def srgb_icc() -> bytes:
    from PIL import ImageCms
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def gray_icc(gamma: float = 2.2) -> bytes | None:
    return None
