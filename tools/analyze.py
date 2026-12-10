#!/usr/bin/env python3 -I
import sys, hashlib
from PIL import Image
import numpy as np
for f in sys.argv[1:]:
    im = Image.open(f); a = np.array(im)
    h = hashlib.sha256(open(f,'rb').read()).hexdigest()[:16]
    print(f"{f}: {im.size[0]}x{im.size[1]} mode={im.mode} dtype={a.dtype} sha256={h}")
    chans = [a] if a.ndim == 2 else [a[..., c] for c in range(a.shape[2])]
    bits = a.dtype.itemsize * 8
    for i, ch in enumerate(chans):
        u = np.unique(ch)
        print(f"  ch{i}: min={ch.min()} max={ch.max()} mean={ch.mean():.1f} p0.1={np.percentile(ch,0.1):.0f} p99.9={np.percentile(ch,99.9):.0f} "
              f"unique={len(u)} (container {bits}bit) zero%={(ch==0).mean()*100:.2f} sat%={(ch==np.iinfo(a.dtype).max).mean()*100:.2f}")
    # intégrité: lignes entièrement constantes / dupliquées
    flat = a.reshape(a.shape[0], -1).astype(np.int64)
    const = int(sum(1 for r in flat if r.min() == r.max()))
    dup = int((np.abs(np.diff(flat, axis=0)).sum(axis=1) == 0).sum())
    print(f"  lignes constantes={const} lignes identiques à la précédente={dup} / {a.shape[0]}")
