#!/usr/bin/env python3
"""Faux scanimage pour les tests d'intégration du pilote (AUCUN matériel)."""
import sys, time, os, signal
args = sys.argv[1:]
HELP = open(os.path.join(os.path.dirname(__file__), "data", "options_minolta.txt")).read()
mode = os.environ.get("FAKE_MODE", "ok")
if "-L" in args:
    print("device `avision:libusb:001:099' is a Minolta Dimage Scan Dual II film scanner"); sys.exit(0)
if "--help" in args:
    if mode == "cover":
        sys.stderr.write("scanimage: open of device avision:libusb:001:099 failed: Scanner cover is open\n"); sys.exit(1)
    sys.stderr.write("[avision] attach: Inquiry gives mfg=MINOLTA, model=FS-V1, product revision=1.23.\n"
                     "[avision] get_frame_info: [0]  Holder type: Film holder (35mm)\n"
                     "[avision] get_frame_info: [2]  Frame amount: 6\n[avision] get_frame_info: [1]  Current frame number: 1\n")
    print(HELP); sys.exit(0)
if mode == "cover":
    sys.stderr.write("scanimage: open of device x failed: Scanner cover is open\n"); sys.exit(1)
if mode == "ioerror":
    sys.stderr.write("[avision] Max retry count reached: I/O error\nscanimage: sane_start: Error during device I/O\n"); sys.exit(1)
cancelled = []
signal.signal(signal.SIGINT, lambda *a: cancelled.append(1))
from PIL import Image
import numpy as np
dpi = int(args[args.index("--resolution") + 1]); frame = args[args.index("--frame") + 1]
for i in range(0, 101, 10):
    if cancelled:
        sys.stderr.write("scanimage: received signal 2\nscanimage: trying to stop scanner\n"); sys.exit(1)
    sys.stderr.write(f"Progress: {i}.0%\r"); sys.stderr.flush(); time.sleep(float(os.environ.get("FAKE_DELAY", "0.02")))
w, h = int(24 / 25.4 * dpi), int(36 / 25.4 * dpi)
a = (np.linspace(0, 255, w)[None, :].repeat(h, 0)).astype(np.uint8)
Image.fromarray(np.stack([a] * 3, 2)).save(sys.stdout.buffer, "TIFF")
