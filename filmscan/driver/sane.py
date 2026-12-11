"""Encapsulation du backend SANE Avision corrigé (installé de façon isolée dans prefix/).

On pilote `scanimage` du préfixe isolé : jamais les bibliothèques SANE du système.
Aucune commande USB brute n'est émise : uniquement des options SANE documentées.

Le préfixe est résolu par filmscan.paths (FSS_PREFIX, driver.conf, emplacements connus) ; un
préfixe système (/usr, /usr/local) est toujours refusé.

Fonctions validées sur le matériel (voir filmscan/driver/validated.json et docs/TECHNIQUE.md) :
  - détection, lecture des options, état du porte-film (journal du backend)
  - numérisation couleur 8 bits à 600 dpi, cadres 1 à 6
Tout le reste est exposé comme « non validé » tant qu'un test matériel ne l'a pas prouvé.
"""
from __future__ import annotations
import os, re, select, signal, subprocess, time, fcntl, json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from .. import paths

# Fonctions réellement testées sur le Minolta DiMAGE Scan Dual II (mis à jour à la main d'après les
# rapports de scripts/hardware_validation.sh : docs/validation/<date>/rapport.md)
VALIDATED_FILE = paths.ROOT / "filmscan" / "driver" / "validated.json"


def load_validated() -> dict:
    try:
        return json.loads(VALIDATED_FILE.read_text())
    except Exception:
        return {}


class ScannerError(Exception):
    def __init__(self, code: str, message: str, detail: str = ""):
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail


ERROR_MAP = [  # (motif stderr, code, message utilisateur)
    ("cover is open", "COVER_OPEN",
     "Volet ouvert ou porte-film absent. Insérez le porte-film jusqu'en butée, refermez le volet, puis réessayez."),
    ("invalid argument", "NEEDS_REPLUG",
     "Le scanner ne répond pas (périphérique réinitialisé ou occupé). Éteignez-le, rallumez-le, attendez la fin de son initialisation."),
    ("error during device i/o", "IO_ERROR",
     "Erreur de communication USB. Le scanner doit probablement être éteint puis rallumé avant de réessayer."),
    ("device busy", "BUSY", "Le scanner est occupé (initialisation ou retour du chariot). Patientez quelques secondes."),
    ("no such file", "NO_BACKEND", "Backend SANE isolé introuvable (dossier prefix/)."),
    ("timed out", "TIMEOUT", "Le scanner ne répond pas (délai USB dépassé). Il peut rester muet plusieurs minutes "
     "après une numérisation : patientez, puis réessayez ; si cela persiste, éteignez-le et rallumez-le."),
    ("operation was cancelled", "CANCELLED", "Numérisation annulée."),
]


def classify_error(stderr: str) -> ScannerError:
    low = stderr.lower()
    for pat, code, msg in ERROR_MAP:
        if pat in low:
            last = [l for l in stderr.splitlines() if "scanimage:" in l][-1:] or [""]
            return ScannerError(code, msg, last[0])
    tail = " | ".join(stderr.strip().splitlines()[-2:])
    return ScannerError("UNKNOWN", "Erreur inattendue du scanner.", tail)


def sane_env(debug: int = 0) -> dict:
    p = paths.SANE_PREFIX
    env = dict(os.environ)
    libs = f"{p}/lib:{p}/lib/sane"
    env["LD_LIBRARY_PATH"] = libs + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    env["SANE_CONFIG_DIR"] = str(p / "etc/sane.d")
    env["PATH"] = f"{p}/bin:" + env.get("PATH", "")
    env["LC_ALL"] = "C"
    if debug:
        env["SANE_DEBUG_AVISION"] = str(debug)
    return env


STALL_MSG = ("Le scanner s'est figé en plein transfert. Éteignez-le 10 secondes puis rallumez-le, "
             "en laissant le porte-film en place.")


def stall_after_s() -> float:
    """Délai sans progression (après le début du transfert) au-delà duquel le scan est déclaré figé.
    En fonctionnement normal l'écart maximal mesuré entre deux blocs est de 1,6 s (11/12/2026)."""
    return float(os.environ.get("FSS_STALL_S", "30"))


def usb_devnum(vendor: str = "0638", product: str = "026a") -> int | None:
    """Numéro USB courant du scanner, lu dans sysfs : AUCUNE commande n'est envoyée au périphérique.
    Il change à chaque rallumage, ce qui permet de détecter un cycle d'alimentation."""
    try:
        for d in Path("/sys/bus/usb/devices").iterdir():
            try:
                if (d / "idVendor").read_text().strip() == vendor and (d / "idProduct").read_text().strip() == product:
                    return int((d / "devnum").read_text().strip())
            except (OSError, ValueError):
                continue
    except OSError:
        pass
    return None


def usb_connected_s(vendor: str = "0638", product: str = "026a") -> float | None:
    """Secondes écoulées depuis l'allumage (énumération USB) du scanner, lues dans sysfs."""
    try:
        for d in Path("/sys/bus/usb/devices").iterdir():
            try:
                if (d / "idVendor").read_text().strip() == vendor and (d / "idProduct").read_text().strip() == product:
                    return int((d / "power" / "connected_duration").read_text().strip()) / 1000.0
            except (OSError, ValueError):
                continue
    except OSError:
        pass
    return None


def warmup_s() -> float:
    """Délai minimal entre l'allumage du scanner et la première commande. Interrogé 24 s puis 56 s après
    l'allumage, le scanner a échoué à s'ouvrir (étalonnage sans données) et s'est bloqué (11/12/2026)."""
    return float(os.environ.get("FSS_WARMUP_S", "90"))


def wait_warmup(on_state=None, should_stop=lambda: False) -> float:
    """Attend la fin de la mise en route du scanner sans rien lui envoyer. Retourne le temps attendu."""
    waited = 0.0
    while not should_stop():
        up = usb_connected_s()
        left = warmup_s() - up if up is not None else 0
        if left <= 0:
            break
        if on_state:
            on_state(f"Scanner allumé depuis {up:.0f} s : attente de sa mise en route ({left:.0f} s)…")
        step = min(2.0, left); time.sleep(step); waited += step
    return waited


TIMEOUT_MSG = ("Le scanner ne répond pas (délai dépassé). Après une numérisation il peut rester muet de quelques "
               "secondes à plusieurs minutes : patientez puis cliquez Détecter. Si cela persiste, éteignez-le, "
               "rallumez-le et attendez la fin du chargement du porte-film.")


def scanimage_path() -> str:
    pre = Path(paths.SANE_PREFIX)
    if paths.is_system_prefix(pre):
        raise ScannerError("NO_BACKEND", f"Préfixe refusé ({pre}) : FilmScan Studio n'utilise jamais le SANE du système.")
    exe = pre / "bin" / "scanimage"
    if not exe.exists():
        raise ScannerError("NO_BACKEND", "Pilote SANE isolé introuvable. Construisez-le avec scripts/build_driver.sh "
                                         "ou indiquez son emplacement (FSS_PREFIX ou ~/.config/filmscanstudio/driver.conf).",
                           str(exe))
    return str(exe)


def driver_check(prefix: Path | None = None) -> dict:
    """État du pilote isolé (diagnostic, script de validation). Ne contacte pas le scanner."""
    pre = Path(prefix or paths.SANE_PREFIX)
    conf = pre / "etc" / "sane.d"
    av = conf / "avision.conf"
    d = {"prefix": str(pre), "origin": getattr(paths, "SANE_PREFIX_ORIGIN", ""),
         "system_prefix": paths.is_system_prefix(pre),
         "scanimage": (pre / "bin" / "scanimage").is_file(),
         "libsane_avision": (pre / "lib" / "sane" / "libsane-avision.so.1").exists(),
         "dll_conf": (conf / "dll.conf").is_file(),
         "usb_id_configured": av.is_file() and any(l.split()[:3] == ["usb", "0x0638", "0x026a"]
                                                   for l in av.read_text(errors="replace").splitlines())}
    d["ok"] = d["scanimage"] and d["libsane_avision"] and d["dll_conf"] and d["usb_id_configured"] and not d["system_prefix"]
    return d


class HardwareLock:
    """Un seul accès matériel à la fois, même entre processus."""
    def __init__(self):
        paths.ensure_dirs()
        self.f = open(paths.DATA_DIR / "scanner.lock", "w")

    def acquire(self, timeout: float = 5.0) -> bool:
        end = time.time() + timeout
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.time() > end:
                    return False
                time.sleep(0.1)

    def release(self):
        try:
            fcntl.flock(self.f, fcntl.LOCK_UN)
        except OSError:
            pass


# ------------------------------------------------------------------ données
@dataclass
class Capabilities:
    modes: list = field(default_factory=list)
    dpi_min: int = 0
    dpi_max: int = 0
    frames: int = 0               # intervalle de --frame
    width_mm: float = 0.0
    height_mm: float = 0.0
    exposure: tuple | None = None
    has_multi_sample: bool = False
    has_infrared: bool = False
    has_quality_cal: bool = False
    options_raw: str = ""


@dataclass
class DeviceInfo:
    name: str                      # ex. avision:libusb:001:011
    model: str = ""
    vendor: str = ""
    firmware: str = ""
    holder: str = ""               # "Film holder (35mm)", "Empty" (aucun porte-film) ou vide (inconnu)
    holder_present: bool = False   # vrai seulement si le backend a annoncé un porte-film réel
    holder_absent: bool = False    # vrai seulement si le backend a annoncé « Empty » (aucun porte-film)
    frame_amount: int = 0
    current_frame: int = 0
    caps: Capabilities = field(default_factory=Capabilities)

    def to_dict(self):
        return asdict(self)


SUPPORTED_BACKENDS = ("avision:", "demo:")    # demo: scanner SIMULÉ du mode démo uniquement


def parse_list(text: str) -> list[tuple[str, str]]:
    """Périphériques annoncés par scanimage -L, limités au backend avision (et au simulateur démo)."""
    out = []
    for m in re.finditer(r"device `([^']+)' is a (.+)", text):
        if m.group(1).startswith(SUPPORTED_BACKENDS):
            out.append((m.group(1), m.group(2).strip()))
    return out


def parse_options(help_text: str) -> Capabilities:
    c = Capabilities(options_raw=help_text)
    m = re.search(r"--mode ([^\[\n]+)", help_text)
    if m:
        c.modes = [s.strip() for s in m.group(1).split("|") if s.strip()]
    m = re.search(r"--resolution (\d+)\.\.(\d+)", help_text)
    if m:
        c.dpi_min, c.dpi_max = int(m.group(1)), int(m.group(2))
    m = re.search(r"--frame (\d+)\.\.(\d+)", help_text)
    if m:
        c.frames = int(m.group(2))
    m = re.search(r"\n\s+-x 0\.\.([\d.]+)mm", help_text)
    if m:
        c.width_mm = float(m.group(1))
    m = re.search(r"\n\s+-y 0\.\.([\d.]+)mm", help_text)
    if m:
        c.height_mm = float(m.group(1))
    m = re.search(r"--exposure (\d+)\.\.(\d+)%", help_text)
    if m:
        c.exposure = (int(m.group(1)), int(m.group(2)))
    c.has_multi_sample = "--multi-sample" in help_text
    c.has_infrared = "--infra-red" in help_text
    c.has_quality_cal = "--quality-cal" in help_text
    return c


def parse_debug(stderr: str, info: DeviceInfo) -> None:
    m = re.search(r"model=([^,]+), product revision=([^\s.]*\.?\d*)", stderr)
    if m:
        info.firmware = m.group(2).rstrip(".")
    m = re.search(r"Inquiry gives mfg=([^,]+)", stderr)
    if m:
        info.vendor = m.group(1)
    holders = re.findall(r"Holder type: (.+)", stderr)
    if holders:
        info.holder = holders[-1].strip()
    # avision.c : 1=APS, 2=Film holder (35mm), 3=Slide holder, 0xff=Empty, autre=unknown
    info.holder_present = info.holder not in ("", "Empty", "unknown")
    info.holder_absent = info.holder == "Empty"
    m = re.findall(r"Frame amount: (\d+)", stderr)
    if m:
        info.frame_amount = int(m[-1])
    m = re.findall(r"Current frame number: (\d+)", stderr)
    if m:
        info.current_frame = int(m[-1])


# ------------------------------------------------------------------ opérations
def detect(timeout: float = 60.0) -> list[tuple[str, str]]:
    try:
        r = subprocess.run([scanimage_path(), "-L"], env=sane_env(), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ScannerError("TIMEOUT", TIMEOUT_MSG, "scanimage -L sans réponse")
    return parse_list(r.stdout)


def query(device: str, timeout: float = 300.0) -> DeviceInfo:
    """Ouvre le périphérique (options + état du porte-film). Peut échouer proprement.
    Délai long : juste après l'allumage, l'ouverture fait un étalonnage complet, et un processus tué en
    cours de commande laisse le scanner bloqué jusqu'à un cycle d'alimentation."""
    try:
        r = subprocess.run([scanimage_path(), "-d", device, "--help"], env=sane_env(debug=5),
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ScannerError("TIMEOUT", TIMEOUT_MSG, "scanimage --help sans réponse")
    if "options specific to device" not in r.stdout.lower():
        raise classify_error(r.stderr)
    info = DeviceInfo(name=device)
    info.caps = parse_options(r.stdout)
    parse_debug(r.stderr, info)
    m = re.search(r"avision", device)
    info.model = "Minolta DiMAGE Scan Dual II" if info.vendor.upper().startswith("MINOLTA") else (info.vendor or "Avision")
    return info


@dataclass
class ScanRequest:
    device: str
    frame: int = 1
    dpi: int = 600
    mode: str = "Color"
    out_path: str = ""
    exposure: int | None = None         # %, option matérielle (non validée)
    multi_sample: bool = False          # non validé
    quality_cal: bool | None = None
    area: tuple | None = None           # (l, t, x, y) en mm
    debug: int = 3


def build_cmd(req: ScanRequest) -> list[str]:
    cmd = [scanimage_path(), "-d", req.device, "-p", "--format=tiff", "--mode", req.mode,
           "--resolution", str(req.dpi), "--frame", str(req.frame)]
    if req.exposure is not None and req.exposure != 100:
        cmd += ["--exposure", str(req.exposure)]
    if req.multi_sample:
        cmd += ["--multi-sample=yes"]
    if req.quality_cal is not None:
        cmd += [f"--quality-cal={'yes' if req.quality_cal else 'no'}"]
    if req.area:
        l, t, x, y = req.area
        cmd += ["-l", str(l), "-t", str(t), "-x", str(x), "-y", str(y)]
    return cmd


def run_scan(req: ScanRequest, on_progress=None, should_cancel=lambda: False, on_log=None,
             timeout: float = 1200.0) -> dict:
    """Lance scanimage, suit la progression réelle, annule proprement (SIGINT -> sane_cancel)."""
    out = Path(req.out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(out.suffix + ".part")
    cmd = build_cmd(req)
    t0 = time.time()
    err_buf = b""
    with open(part, "wb") as fo:
        proc = subprocess.Popen(cmd, stdout=fo, stderr=subprocess.PIPE, env=sane_env(req.debug),
                                start_new_session=True)
        fd = proc.stderr.fileno()
        cancelled = False
        stalled = False
        last_pct = -1.0
        last_progress_t = time.time()
        while True:
            r, _, _ = select.select([fd], [], [], 0.2)
            eof = False
            if r:
                chunk = os.read(fd, 65536)
                eof = not chunk
                if chunk:
                    err_buf += chunk
                    txt = chunk.decode("utf-8", "replace")
                    for m in re.finditer(r"Progress: ([\d.]+)%", txt):
                        pct = float(m.group(1))
                        if pct > last_pct:
                            last_progress_t = time.time()
                        last_pct = pct
                        if on_progress:
                            on_progress(last_pct / 100.0)
                    if on_log:
                        for line in txt.replace("\r", "\n").splitlines():
                            if line.strip() and "Progress:" not in line:
                                on_log(line)
            if eof or (proc.poll() is not None and not r):
                break
            if should_cancel() and not cancelled:
                cancelled = True
                proc.send_signal(signal.SIGINT)       # sane_cancel propre
                kill_at = time.time() + 20
            if cancelled and time.time() > kill_at:
                proc.kill()
            if time.time() - t0 > timeout:
                proc.kill(); cancelled = None
            # transfert commencé puis plus aucune progression : le scanner est figé et ne se rétablira pas
            # sans cycle d'alimentation. Inutile d'attendre les 180 s du pilote ; l'arrêt du processus ne
            # peut plus rien aggraver.
            if (not stalled and not cancelled and 0 < last_pct < 99.5
                    and time.time() - last_progress_t > stall_after_s()):
                stalled = True
                proc.kill()
        rc = proc.wait()
    err = err_buf.decode("utf-8", "replace")
    if stalled:
        part.unlink(missing_ok=True)
        raise ScannerError("STALLED", STALL_MSG, f"plus aucune donnée depuis {stall_after_s():.0f} s à {last_pct:.0f} %")
    if cancelled:
        part.unlink(missing_ok=True)
        raise ScannerError("CANCELLED", "Numérisation annulée.")
    if cancelled is None:
        part.unlink(missing_ok=True)
        raise ScannerError("TIMEOUT", TIMEOUT_MSG, f"numérisation sans fin après {timeout:.0f} s (processus arrêté)")
    if rc != 0 or part.stat().st_size == 0:
        part.unlink(missing_ok=True)
        raise classify_error(err)
    part.replace(out)
    return {"path": str(out), "seconds": time.time() - t0, "rc": rc, "stderr_tail": err[-2000:]}


def wait_for_device(timeout: float = 120.0, poll: float = 5.0, should_cancel=lambda: False):
    """Reconnexion : attend qu'un scanner réapparaisse (le nom USB change après un cycle d'alimentation)."""
    end = time.time() + timeout
    while time.time() < end and not should_cancel():
        try:
            devs = detect(timeout=40)
            if devs:
                return devs
        except ScannerError:
            pass
        time.sleep(poll)
    return []
