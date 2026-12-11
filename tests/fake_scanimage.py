#!/usr/bin/env python3
"""Faux scanimage pour les tests d'intégration (AUCUN matériel, AUCUNE commande USB).

Ce programme imite seulement l'interface en ligne de commande de scanimage et les messages de
journal du backend avision observés ou lisibles dans avision.c. Les comportements « matériels »
simulés (silence, porte-film absent…) sont des SCÉNARIOS DE TEST, pas des mesures.

Variables d'environnement :
  FAKE_MODE   ok | cover | ioerror | hang | noholder | corrupt | levels8
              hang     : ne répond jamais (scanner muet) — -L, --help et scan bloquent
              noholder : le backend annonce « Holder type: Empty » ; un scan échoue (cover open)
              corrupt  : image avec lignes dupliquées et bloc final nul
              levels8  : en 12 bits, seulement 256 niveaux (8 bits dilatés)
  FAKE_DELAY            pause entre deux paliers de progression (s)
  FAKE_STATE            dossier d'état partagé entre appels (compteur de scans, horodatage) ;
                        un fichier FAKE_STATE/mode remplace FAKE_MODE (bascule pendant un test)
  FAKE_FAIL_ON_SCAN=N   le N-ième scan échoue avec une erreur d'E/S (compteur dans FAKE_STATE)
  FAKE_MUTE_AFTER_SCAN  durée (s) pendant laquelle -L ne voit plus le scanner après un scan
  FAKE_MOTOR_S          durée (s) de « chargement du porte-film » au premier appel : -L muet
"""
import json, os, signal, sys, time

args = sys.argv[1:]
HERE = os.path.dirname(os.path.abspath(__file__))
HELP = open(os.path.join(HERE, "data", "options_minolta.txt")).read()
mode = os.environ.get("FAKE_MODE", "ok")
state_dir = os.environ.get("FAKE_STATE")
if state_dir and os.path.exists(os.path.join(state_dir, "mode")):      # bascule en cours de test
    mode = open(os.path.join(state_dir, "mode")).read().strip() or mode
DEV = "avision:libusb:001:099"


def load_state():
    if not state_dir:
        return {}
    try:
        return json.load(open(os.path.join(state_dir, "state.json")))
    except Exception:
        return {}


def save_state(st):
    if state_dir:
        os.makedirs(state_dir, exist_ok=True)
        json.dump(st, open(os.path.join(state_dir, "state.json"), "w"))


st = load_state()
if state_dir:                                   # journal des appels (un par invocation)
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "calls.log"), "a") as f:
        f.write(f"{time.time():.3f} {' '.join(args)}\n")
st.setdefault("first_call", time.time())
save_state(st)

if mode == "hang":
    signal.signal(signal.SIGINT, signal.SIG_IGN)       # même SIGINT n'y fait rien : il faut tuer
    while True:
        time.sleep(1)


def muted():
    now = time.time()
    if now - st["first_call"] < float(os.environ.get("FAKE_MOTOR_S", "0")):
        return True
    return now - st.get("last_scan_end", 0) < float(os.environ.get("FAKE_MUTE_AFTER_SCAN", "0"))


if "-L" in args:
    if not muted():
        print(f"device `{DEV}' is a Minolta Dimage Scan Dual II film scanner")
    else:
        print("\nNo scanners were identified. If you were expecting something different,")
    sys.exit(0)

if "--help" in args:
    if mode == "cover":
        sys.stderr.write(f"scanimage: open of device {DEV} failed: Scanner cover is open\n"); sys.exit(1)
    holder, amount, frames = ("Empty", 0, "1..1") if mode == "noholder" else ("Film holder (35mm)", 6, "1..6")
    sys.stderr.write("[avision] attach: Inquiry gives mfg=MINOLTA, model=FS-V1, product revision=1.23.\n"
                     f"[avision] get_frame_info: [0]  Holder type: {holder}\n"
                     f"[avision] get_frame_info: [2]  Frame amount: {amount}\n"
                     "[avision] get_frame_info: [1]  Current frame number: 1\n")
    print(HELP.replace("--frame 1..6", f"--frame {frames}")); sys.exit(0)

# ------------------------------------------------------------------ numérisation
st["scans"] = st.get("scans", 0) + 1
save_state(st)


def end(code):
    st["last_scan_end"] = time.time(); save_state(st); sys.exit(code)


if mode in ("cover", "noholder"):
    sys.stderr.write("[avision] wait_ready: scanner reports cover/holder open (3 times)\n"
                     f"scanimage: open of device {DEV} failed: Scanner cover is open\n"); end(1)
fail_on = int(os.environ.get("FAKE_FAIL_ON_SCAN", "0") or 0)
if mode == "ioerror" or (fail_on and st["scans"] == fail_on):
    sys.stderr.write("[avision] Max retry count reached: I/O error\nscanimage: sane_start: Error during device I/O\n"); end(1)

cancelled = []
signal.signal(signal.SIGINT, lambda *a: cancelled.append(1))
import numpy as np
import tifffile, io

verbose = "-v" in args
dpi = int(args[args.index("--resolution") + 1]); frame = int(args[args.index("--frame") + 1])
smode = args[args.index("--mode") + 1] if "--mode" in args else "Color"
w, h = int(24 / 25.4 * dpi), int(36 / 25.4 * dpi)
deep = "12bit" in smode
if verbose:
    sys.stderr.write(f"scanimage: scanning image of size {w}x{h} pixels at {48 if deep else 24} bits/pixel\n"
                     "scanimage: acquiring RGB frame\n")
for i in range(0, 101, 10):
    if cancelled:
        sys.stderr.write("scanimage: received signal 2\nscanimage: trying to stop scanner\n"); end(1)
    sys.stderr.write(f"Progress: {i}.0%\r"); sys.stderr.flush(); time.sleep(float(os.environ.get("FAKE_DELAY", "0.02")))
    if mode == "stall" and i >= 30:          # transfert figé : plus aucune donnée, le processus ne rend pas la main
        time.sleep(600)

rng = np.random.default_rng(frame)
ramp = np.linspace(0.05, 0.95, w)[None, :].repeat(h, 0)
base = np.stack([ramp, ramp * 0.8 + 0.1, ramp * 0.6 + 0.2], 2) + rng.normal(0, 0.01, (h, w, 3))
base = np.clip(base, 0, 1)
if deep:
    if mode == "levels8":
        a = ((base * 255).round().astype(np.uint16)) * 257
    else:
        a = ((base * 4095).round().astype(np.uint16)) << 4          # 12 bits utiles, cadrés à gauche
else:
    a = (base * 255).round().astype(np.uint8)
if mode == "corrupt":
    a[h // 3: h // 3 + h // 20] = a[h // 3]                           # lignes répétées
    a[-h // 10:] = 0                                                  # fin de transfert perdue
buf = io.BytesIO(); tifffile.imwrite(buf, a, photometric="rgb")
sys.stdout.buffer.write(buf.getvalue()); sys.stdout.flush()
if verbose:
    sys.stderr.write(f"scanimage: read {a.nbytes} bytes in total\n")
end(0)
