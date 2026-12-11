"""Validation matérielle du Minolta DiMAGE Scan Dual II — une seule commande, rapport automatique.

Lancé par scripts/hardware_validation.sh. N'utilise QUE scanimage du préfixe SANE isolé, avec des
options SANE documentées (-L, --help, --mode, --resolution, --frame, --format, -p, -v). Aucune
commande USB brute, aucun OBJECT_POSITION / LOAD_PAPER, aucune option expérimentale.

Étapes (dans cet ordre) :
  a  détection (scanimage -L) et lecture des options (cadres 1..6, état du porte-film)
  b  600 dpi, cadre 1 puis cadres 2 à 6 (un processus par cadre)
  c  2820 dpi, cadre 3
  d  stabilité : 7 numérisations consécutives à 600 dpi
  e  mode « 12bit Color » : mesure de la profondeur effective

Règles apprises sur le matériel :
  - pendant le chargement du porte-film (~1 min) le scanner ne répond à rien : on attend ;
  - après un scan il peut rester muet de quelques secondes à plusieurs minutes : attente jusqu'à 300 s ;
  - jamais deux accès concurrents (verrou partagé avec l'application + contrôle des processus) ;
  - 30 s de pause entre deux scans ;
  - à la PREMIÈRE erreur d'E/S, la série s'ARRÊTE (insister bloque le scanner) et le rapport indique
    l'intervention physique nécessaire.
Chaque test reçoit PASS ou FAIL d'après des mesures ; sans mesure, jamais PASS.
"""
from __future__ import annotations
import argparse
import getpass
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import paths
from ..driver import sane
from ..diag import tiffcheck

STEPS = ["a", "b", "c", "d", "e"]
STEP_TITLES = {
    "a": "Détection et lecture des options",
    "b": "Numérisation 600 dpi, cadres 1 à 6",
    "c": "Numérisation 2820 dpi, cadre 3",
    "d": "Stabilité : 7 numérisations consécutives à 600 dpi",
    "e": "Mode « 12bit Color » : profondeur effective",
}

INTERVENTION_IO = ("Éteindre le scanner (interrupteur), attendre 10 secondes, le rallumer, attendre la fin du "
                   "chargement du porte-film (le moteur s'arrête, environ 1 minute). Si l'erreur persiste : "
                   "éteindre, retirer le porte-film, le réinsérer jusqu'à la butée, refermer le volet, rallumer.")
INTERVENTION_COVER = ("Le scanner signale le volet ouvert ou l'absence de porte-film : refermer le volet avant, "
                      "retirer puis réinsérer le porte-film jusqu'à la butée, attendre la fin du chargement. "
                      "Si le message persiste : cycle d'alimentation (éteindre 10 s, rallumer).")
INTERVENTION_NODEV = ("Scanner non détecté : vérifier qu'il est allumé, le câble USB (port direct, sans "
                      "concentrateur), la règle udev (packaging/70-minolta-scandual2.rules), puis relancer.")
INTERVENTION_HOLDER = ("Aucun porte-film annoncé : insérer le porte-film 35 mm jusqu'à la butée, refermer le volet, "
                       "attendre la fin du chargement (~1 min), puis relancer.")


class Abort(Exception):
    """Arrêt immédiat de la série (erreur d'E/S, scanner muet, volet ouvert…)."""

    def __init__(self, reason: str, intervention: str):
        super().__init__(reason)
        self.reason, self.intervention = reason, intervention


@dataclass
class TestResult:
    step: str
    name: str
    verdict: str = "NON EXÉCUTÉ"          # PASS | FAIL | NON EXÉCUTÉ
    measures: dict = field(default_factory=dict)
    reasons: list = field(default_factory=list)
    duration_s: float = 0.0
    files: list = field(default_factory=list)


@dataclass
class Config:
    out_dir: Path
    report_root: Path
    steps: list
    pause_s: float = 30.0                 # pause minimale entre deux scans
    max_wait_s: float = 300.0             # attente maximale d'un scanner muet
    poll_s: float = 10.0                  # intervalle entre deux scanimage -L pendant l'attente
    list_timeout_s: float = 60.0
    help_timeout_s: float = 120.0
    scan_timeout_low_s: float = 900.0
    scan_timeout_high_s: float = 2400.0
    low_dpi: int = 600
    high_dpi: int = 2820
    high_frame: int = 3
    stab_count: int = 7
    stab_frame: int = 1
    deep_frame: int = 1
    deep_dpi: int = 600
    debug_level: int = 5
    countdown_s: int = 5


# ---------------------------------------------------------------- outils
class Journal:
    def __init__(self, path: Path, echo=True):
        self.path, self.echo = path, echo
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(path, "a", buffering=1, encoding="utf-8")

    def __call__(self, msg: str):
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
        self.f.write(line + "\n")
        if self.echo:
            print(line, flush=True)

    def block(self, title: str, text: str):
        self.f.write(f"----- {title} -----\n{text.rstrip()}\n----- fin {title} -----\n")


def sanitize(text: str) -> str:
    """Retire chemins personnels, nom d'utilisateur et nom de machine (rapport publiable)."""
    out = text.replace(str(paths.ROOT), "<dépôt>")
    home = str(Path.home())
    if home not in ("/", ""):
        out = re.sub(rf"(?<![\w/.-]){re.escape(home)}(?=/|\s|$|[\"'`)])", "~", out)
    user = _safe(getpass.getuser)
    if user and len(user) >= 2:
        out = re.sub(rf"(?<=/){re.escape(user)}(?=/|\b)", "<utilisateur>", out)
    host = _safe(socket.gethostname)
    if host and len(host) >= 4:
        out = re.sub(rf"\b{re.escape(host)}\b", "<machine>", out)
    return out


def _safe(fn):
    try:
        return fn()
    except Exception:
        return ""


def other_scanimage_running() -> list[int]:
    me = os.getpid()
    pids = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            if int(d.name) == me:
                continue
            comm = (d / "comm").read_text().strip()
            if comm == "scanimage":
                pids.append(int(d.name))
        except (OSError, ValueError):
            pass
    return pids


def usb_presence() -> dict:
    """Lecture de sysfs uniquement (aucune commande envoyée au périphérique)."""
    for d in Path("/sys/bus/usb/devices").glob("*"):
        try:
            if (d / "idVendor").read_text().strip() == "0638" and (d / "idProduct").read_text().strip() == "026a":
                bus, dev = int((d / "busnum").read_text()), int((d / "devnum").read_text())
                node = Path(f"/dev/bus/usb/{bus:03d}/{dev:03d}")
                return {"present": True, "node": str(node), "rw_access": os.access(node, os.R_OK | os.W_OK)}
        except (OSError, ValueError):
            continue
    return {"present": False}


# ---------------------------------------------------------------- exécution
class Runner:
    def __init__(self, cfg: Config, log: Journal):
        self.cfg, self.log = cfg, log
        self.device: str | None = None
        self.caps: sane.Capabilities | None = None
        self.info: sane.DeviceInfo | None = None
        self.results: list[TestResult] = []
        self.last_scan_end: float | None = None
        self.proc: subprocess.Popen | None = None
        self.interrupted = False
        self.abort: Abort | None = None
        self.scan_index = 0

    # -- commandes scanimage (une seule à la fois)
    def _run(self, args: list[str], timeout: float, debug: int = 0, stdout=None):
        others = other_scanimage_running()
        if others:
            raise Abort(f"un autre scanimage est en cours (pid {others}) : accès concurrent refusé",
                        "Fermer FilmScan Studio et tout autre logiciel de numérisation, puis relancer.")
        cmd = [sane.scanimage_path()] + args
        self.log("commande : scanimage " + " ".join(args))
        t0 = time.time()
        self.proc = subprocess.Popen(cmd, env=sane.sane_env(debug), stdout=stdout or subprocess.PIPE,
                                     stderr=subprocess.PIPE, start_new_session=True)
        try:
            out, err = self.proc.communicate(timeout=timeout)
            rc = self.proc.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            self.proc.kill()
            out, err = self.proc.communicate()
            rc, timed_out = None, True
        finally:
            self.proc = None
        dt = time.time() - t0
        err_t = (err or b"").decode("utf-8", "replace")
        out_t = (out or b"").decode("utf-8", "replace") if out is not None else ""
        self.log(f"  -> code {rc if not timed_out else 'DÉLAI DÉPASSÉ (processus tué)'} en {dt:.1f} s")
        return rc, out_t, err_t, dt, timed_out

    def list_devices(self) -> list[tuple[str, str]] | None:
        rc, out, err, dt, to = self._run(["-L"], self.cfg.list_timeout_s)
        if to:
            return None
        return sane.parse_list(out)

    def wait_ready(self, why: str) -> float:
        """Attend que le scanner réponde à nouveau (-L le voit), jusqu'à max_wait_s."""
        t0 = time.time()
        attempt = 0
        while True:
            attempt += 1
            devs = self.list_devices()
            if devs:
                name = devs[0][0]
                if self.device and name != self.device:
                    self.log(f"  le scanner a changé de nom USB : {self.device} -> {name}")
                self.device = name
                waited = time.time() - t0
                self.log(f"scanner prêt ({why}) après {waited:.0f} s, {attempt} interrogation(s)")
                return waited
            waited = time.time() - t0
            if waited + self.cfg.poll_s > self.cfg.max_wait_s:
                usb = usb_presence()
                hint = INTERVENTION_NODEV
                if usb.get("present") and not usb.get("rw_access"):
                    hint = ("Le scanner est visible sur le bus USB mais sans droit d'accès : installer la règle "
                            "udev (packaging/70-minolta-scandual2.rules), débrancher/rebrancher, relancer. " + hint)
                elif usb.get("present"):
                    hint = "Le scanner est visible sur le bus USB mais muet. " + INTERVENTION_IO
                raise Abort(f"scanner muet : aucune réponse après {waited:.0f} s ({why})", hint)
            self.log(f"  scanner muet ({why}), nouvelle tentative dans {self.cfg.poll_s:.0f} s "
                     f"(attendu {waited:.0f}/{self.cfg.max_wait_s:.0f} s)")
            time.sleep(self.cfg.poll_s)

    def pause_between_scans(self):
        if self.last_scan_end is not None:
            rest = self.cfg.pause_s - (time.time() - self.last_scan_end)
            if rest > 0:
                self.log(f"pause de {rest:.0f} s entre deux numérisations")
                time.sleep(rest)
        self.wait_ready("avant numérisation")

    # -- étapes
    def step_a(self):
        tr = TestResult("a", "Détection (scanimage -L)")
        t0 = time.time()
        usb = usb_presence()
        tr.measures["usb_sysfs"] = usb
        self.log(f"présence USB 0638:026a (sysfs) : {usb}")
        try:
            waited = self.wait_ready("détection initiale ; le chargement du porte-film peut durer ~1 min")
        except Abort as e:
            tr.verdict, tr.reasons = "FAIL", [e.reason]
            tr.duration_s = time.time() - t0
            self.results.append(tr)
            raise
        tr.measures.update({"device": self.device, "attente_s": round(waited)})
        tr.verdict = "PASS" if self.device and self.device.startswith("avision:") else "FAIL"
        if tr.verdict == "FAIL":
            tr.reasons.append(f"périphérique inattendu : {self.device}")
        tr.duration_s = time.time() - t0
        self.results.append(tr)

        to = TestResult("a", "Lecture des options et du porte-film (--help)")
        t0 = time.time()
        rc, out, err, dt, timed = self._run(["-d", self.device, "--help"], self.cfg.help_timeout_s,
                                            debug=self.cfg.debug_level)
        self.log.block("scanimage --help (stderr)", err)
        self.log.block("scanimage --help (stdout)", out)
        if timed:
            to.verdict, to.reasons = "FAIL", ["--help sans réponse"]
            self.results.append(to)
            raise Abort("lecture des options sans réponse (processus tué)", INTERVENTION_IO)
        if "options specific to device" not in out.lower():
            e = sane.classify_error(err)
            to.verdict, to.reasons = "FAIL", [f"{e.code} : {e.detail or e.message}"]
            self.results.append(to)
            raise Abort(f"lecture des options impossible ({e.code})",
                        INTERVENTION_COVER if e.code == "COVER_OPEN" else INTERVENTION_IO)
        caps = sane.parse_options(out)
        info = sane.DeviceInfo(self.device)
        sane.parse_debug(err, info)
        self.caps, self.info = caps, info
        asic = re.search(r"\[91\]\s+ASIC:\s+(\d+)", err)
        to.measures = {"asic": int(asic.group(1)) if asic else None, "modes": caps.modes, "dpi": [caps.dpi_min, caps.dpi_max], "cadres": caps.frames,
                       "porte_film": info.holder or "(non annoncé)", "cadres_annonces": info.frame_amount,
                       "firmware": info.firmware, "fabricant": info.vendor,
                       "exposition": caps.exposure, "multi_echantillonnage": caps.has_multi_sample,
                       "infrarouge": caps.has_infrared}
        why = []
        if "Color" not in caps.modes:
            why.append("mode Color absent")
        if caps.frames != 6:
            why.append(f"--frame 1..{caps.frames} au lieu de 1..6")
        if (caps.dpi_min, caps.dpi_max) != (100, 2820):
            why.append(f"résolutions {caps.dpi_min}..{caps.dpi_max} au lieu de 100..2820")
        if not info.holder_present:
            why.append(f"porte-film non annoncé ({info.holder or 'aucune information'})")
        to.verdict, to.reasons = ("PASS" if not why else "FAIL"), why
        to.duration_s = time.time() - t0
        self.results.append(to)
        if info.holder_absent:
            raise Abort("aucun porte-film annoncé par le scanner (Holder type: Empty)", INTERVENTION_HOLDER)

    def scan(self, step: str, name: str, frame: int, dpi: int, mode: str = "Color",
             timeout: float | None = None, extra_check=None) -> TestResult:
        self.pause_between_scans()
        self.scan_index += 1
        tr = TestResult(step, name)
        tag = f"{self.scan_index:02d}_{step}_f{frame}_{dpi}dpi_{mode.replace(' ', '')}"
        tif = self.cfg.out_dir / f"{tag}.tiff"
        part = tif.with_suffix(".tiff.part")
        errf = self.cfg.out_dir / f"{tag}.stderr.log"
        timeout = timeout or (self.cfg.scan_timeout_high_s if dpi > 1200 else self.cfg.scan_timeout_low_s)
        args = ["-d", self.device, "-v", "-p", "--format=tiff", "--mode", mode, "--resolution", str(dpi),
                "--frame", str(frame)]
        t0 = time.time()
        with open(part, "wb") as fo:
            rc, _, err, dt, timed = self._run(args, timeout, debug=self.cfg.debug_level, stdout=fo)
        self.last_scan_end = time.time()
        errf.write_text(err, encoding="utf-8")
        self.log.block(f"stderr {tag}", "\n".join(l for l in err.replace("\r", "\n").splitlines()
                                                    if l.strip() and "Progress:" not in l)[-20000:])
        tr.duration_s = time.time() - t0
        tr.measures["duree_s"] = round(dt, 1)
        tr.measures["fichier"] = tif.name
        tr.files.append(tif.name)
        if part.exists():
            if rc == 0 and not timed:
                part.replace(tif)
            elif part.stat().st_size > 0:      # données partielles gardées pour diagnostic, jamais en .tiff
                part.replace(tif.with_suffix(".echec.bin")); tr.files = [tif.with_suffix(".echec.bin").name]
            else:
                part.unlink(); tr.files = []
        io_signs = [s for s in ("Max retry count reached", "device marked unresponsive", "Got error",
                                "Error during device I/O") if s in err]
        if self.interrupted:
            tr.verdict, tr.reasons = "FAIL", ["interrompu par l'utilisateur"]
            self.results.append(tr)
            raise Abort("série interrompue par l'utilisateur (Ctrl+C)", "Aucune : relancer quand vous le souhaitez.")
        if timed:
            tr.verdict, tr.reasons = "FAIL", [f"aucune fin de numérisation après {timeout:.0f} s (processus tué)"]
            self.results.append(tr)
            raise Abort(f"numérisation bloquée ({name})", INTERVENTION_IO)
        if rc != 0:
            e = sane.classify_error(err)
            tr.verdict, tr.reasons = "FAIL", [f"scanimage code {rc} : {e.code} — {e.detail or e.message}"]
            tr.measures["octets_recus"] = sum((self.cfg.out_dir / f).stat().st_size for f in tr.files)
            self.results.append(tr)
            raise Abort(f"erreur scanner pendant « {name} » ({e.code})",
                        INTERVENTION_COVER if e.code == "COVER_OPEN" else INTERVENTION_IO)
        # mesures
        announced = re.search(r"scanning image of size (\d+)x(\d+) pixels at (\d+) bits/pixel", err)
        nread = re.search(r"read (\d+) bytes in total", err)
        exp = tiffcheck.Expectation(channels=3, container_bits=16 if "12bit" in mode or "16bit" in mode else 8)
        nw, nh = tiffcheck.nominal_size(dpi)
        exp.nominal_width, exp.nominal_height = nw, nh
        if announced:
            exp.width, exp.height = int(announced.group(1)), int(announced.group(2))
            tr.measures["taille_annoncee"] = f"{exp.width}x{exp.height}, {announced.group(3)} bits/pixel"
        if nread:
            exp.bytes_read = int(nread.group(1))
            tr.measures["octets_lus"] = exp.bytes_read
        rep = tiffcheck.analyze(tif)
        ok, why = tiffcheck.verdict(rep, exp)
        if not announced:
            ok = False
            why.append("taille annoncée par scanimage -v absente : impossible de vérifier la géométrie")
        if io_signs:
            tr.measures["alertes_journal"] = io_signs
        gam = re.findall(r"send_gamma: table_raw_size: (\d+), table_size: (\d+)", err)
        if gam:                                   # fait mesurable pour docs/validation/HYPOTHESE-12BITS.md
            tr.measures["table_gamma_octets"] = f"{gam[-1][0]} (table {gam[-1][1]})"
        tr.measures.update({
            "taille_nominale": f"{nw:.0f}x{nh:.0f}",
            "dimensions": f"{rep.width}x{rep.height}x{rep.channels}",
            "conteneur_bits": rep.container_bits,
            "bits_effectifs": rep.effective_bits,
            "niveaux_par_canal": [c.levels for c in rep.channels_stats],
            "log2_niveaux": rep.levels_bits,
            "part_multiples_16": round(rep.frac_mult16, 4),
            "saturation": round(rep.sat_frac, 5),
            "saturation_haute_par_canal": [round(c.frac_max, 5) for c in rep.channels_stats],
            "lignes_nulles": rep.zero_lines, "lignes_constantes": rep.const_lines,
            "lignes_dupliquees": rep.dup_lines, "bloc_final_nul": rep.zero_tail,
            "taille_octets": rep.file_size,
        })
        if extra_check and rep.readable:
            ok2, why2 = extra_check(rep, tr)
            ok, why = ok and ok2, why + why2
        tr.verdict, tr.reasons = ("PASS" if ok else "FAIL"), why
        self.log(f"{name} : {tr.verdict} — {tiffcheck.summary_line(rep)}" + (f" — {'; '.join(why)}" if why else ""))
        self.results.append(tr)
        if "device marked unresponsive" in err:
            raise Abort("le pilote a marqué le scanner comme muet après une erreur de transmission", INTERVENTION_IO)
        return tr

    def step_b(self):
        for f in range(1, 7):
            self.scan("b", f"600 dpi cadre {f}", f, self.cfg.low_dpi)

    def step_c(self):
        self.scan("c", f"{self.cfg.high_dpi} dpi cadre {self.cfg.high_frame}", self.cfg.high_frame, self.cfg.high_dpi)

    def step_d(self):
        first = None

        def repeat(rep, tr):
            # répétabilité (mesure seulement, sans effet sur le verdict) : écart moyen au 1er scan
            nonlocal first
            import tifffile
            import numpy as np
            a = tifffile.imread(rep.path).astype(np.int32)
            if first is None:
                first = a
            elif a.shape == first.shape:
                tr.measures["ecart_moyen_1er_scan"] = round(float(np.abs(a - first).mean()), 3)
            return True, []
        for i in range(1, self.cfg.stab_count + 1):
            self.scan("d", f"stabilité {i}/{self.cfg.stab_count} (600 dpi, cadre {self.cfg.stab_frame})",
                      self.cfg.stab_frame, self.cfg.low_dpi, extra_check=repeat)

    def step_e(self):
        if self.caps and "12bit Color" not in self.caps.modes:
            tr = TestResult("e", "12bit Color", "FAIL", reasons=["mode « 12bit Color » non proposé par le pilote"])
            self.results.append(tr)
            return

        def deep_check(rep, tr):
            tr.measures["douze_bits_reels"] = rep.effective_bits >= 12 and rep.levels_bits > 8
            if rep.levels_bits <= 8 or rep.effective_bits <= 8:
                return False, [f"profondeur effective ≤ 8 bits (bits utiles {rep.effective_bits}, "
                               f"log2(niveaux) {rep.levels_bits})"]
            return True, []
        self.scan("e", f"12bit Color, {self.cfg.deep_dpi} dpi cadre {self.cfg.deep_frame}", self.cfg.deep_frame,
                  self.cfg.deep_dpi, mode="12bit Color", extra_check=deep_check)


# ---------------------------------------------------------------- rapport
def write_report(cfg: Config, runner: Runner, started: float, driver: dict, report_path: Path) -> Path:
    R = runner.results
    n_pass = sum(r.verdict == "PASS" for r in R)
    n_fail = sum(r.verdict == "FAIL" for r in R)
    lines = [f"# Rapport de validation matérielle — {time.strftime('%Y-%m-%d %H:%M', time.localtime(started))}", "",
             "Scanner : Minolta DiMAGE Scan Dual II (USB 0638:026a) · pilote : SANE avision 1.4.0 + patches 0001–0003 "
             "(préfixe isolé).", "Généré automatiquement par `scripts/hardware_validation.sh`. Aucune valeur n'est "
             "saisie à la main : chaque verdict découle des mesures ci-dessous.", "",
             f"**Bilan : {n_pass} PASS, {n_fail} FAIL**, étapes demandées : {', '.join(cfg.steps)}", ""]
    if runner.abort:
        lines += ["## ⚠ Série arrêtée", "", f"**Cause :** {runner.abort.reason}", "",
                  f"**Intervention physique nécessaire :** {runner.abort.intervention}", ""]
        done = {r.step for r in R}
        rest = [s for s in cfg.steps if s not in done or s == R[-1].step] if R else cfg.steps
        if rest:
            lines += [f"Après l'intervention, reprendre avec : `scripts/hardware_validation.sh --from {rest[0]}`", ""]
    lines += ["## Résultats", "", "| Étape | Test | Verdict | Mesures clés | Motifs |", "|---|---|---|---|---|"]
    for r in R:
        m = r.measures
        key = ", ".join(f"{k}={m[k]}" for k in ("dimensions", "taille_annoncee", "bits_effectifs", "niveaux_par_canal",
                                                 "part_multiples_16", "saturation", "lignes_dupliquees",
                                                 "ecart_moyen_1er_scan", "duree_s",
                                                 "device", "porte_film", "cadres", "dpi") if k in m)
        lines.append(f"| {r.step} | {r.name} | **{r.verdict}** | {key} | {'; '.join(r.reasons)} |")
    executed = {r.step for r in R}
    for s in cfg.steps:
        if s not in executed:
            lines.append(f"| {s} | {STEP_TITLES[s]} | NON EXÉCUTÉ | — | série arrêtée avant cette étape |")
    deep = [r for r in R if r.step == "e" and "bits_effectifs" in r.measures]
    if deep:
        m = deep[0].measures
        lines += ["", "## Profondeur du mode « 12bit Color »", "",
                  f"- conteneur : {m['conteneur_bits']} bits ; bits utiles mesurés : {m['bits_effectifs']}",
                  f"- niveaux distincts par canal (R/V/B) : {m['niveaux_par_canal']} (log2 max = {m['log2_niveaux']})",
                  f"- part des valeurs multiples de 16 : {m['part_multiples_16']:.2%}",
                  f"- table gamma envoyée (journal SANE) : {m.get('table_gamma_octets', 'non trouvée dans le journal')}",
                  f"- conclusion mesurée : 12 bits réels = **{'OUI' if m.get('douze_bits_reels') else 'NON'}**",
                  "", "Voir docs/validation/HYPOTHESE-12BITS.md pour l'interprétation (table gamma)."]
    lines += ["", "## Détail des mesures", ""]
    for r in R:
        lines += [f"### {r.step} — {r.name} : {r.verdict}", "", "```json",
                  json.dumps(r.measures, ensure_ascii=False, indent=1), "```", ""]
    lines += ["## Contexte", "",
              f"- pilote : origine « {driver.get('origin')} », complet = {driver.get('ok')} "
              f"(libsane-avision = {driver.get('libsane_avision')}, avision.conf 0638:026a = {driver.get('usb_id_configured')})",
              f"- réglages : pause {cfg.pause_s:.0f} s entre scans, attente max {cfg.max_wait_s:.0f} s, "
              f"niveau de journal SANE_DEBUG_AVISION={cfg.debug_level}",
              f"- seuils : lignes dupliquées ≤ {tiffcheck.DUP_LINES_MAX_FRAC:.1%}, bloc final nul < "
              f"{tiffcheck.ZERO_TAIL_MAX_FRAC:.0%}, image vide si > {tiffcheck.EMPTY_IMAGE_FRAC:.0%} de valeurs extrêmes, "
              f"géométrie ± {tiffcheck.GEOMETRY_TOL_FRAC:.0%} + {tiffcheck.GEOMETRY_TOL_PX} px",
              f"- durée totale : {(time.time() - started) / 60:.1f} min",
              f"- images et journal détaillé (non publiés) : `{_shown_dir(cfg.out_dir)}`", "",
              "Les images et journaux restent hors du dépôt public. Mettre à jour `filmscan/driver/validated.json` "
              "à la main d'après ce rapport (rien n'est validé automatiquement)."]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(sanitize("\n".join(lines)) + "\n", encoding="utf-8")
    data = {"started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(started)),
            "aborted": runner.abort and {"reason": runner.abort.reason, "intervention": runner.abort.intervention},
            "results": [r.__dict__ for r in R]}
    report_path.with_name(report_path.stem + ".json").write_text(
        sanitize(json.dumps(data, ensure_ascii=False, indent=1)) + "\n", encoding="utf-8")
    return report_path


def _shown_dir(d: Path) -> str:
    try:
        return str(d.resolve().relative_to(paths.ROOT.resolve()))
    except ValueError:
        return f"<dossier choisi>/{d.name}"


def report_path_for(cfg: Config, started: float) -> Path:
    d = cfg.report_root / time.strftime("%Y-%m-%d", time.localtime(started))
    p = d / "rapport.md"
    if p.exists():
        p = d / f"rapport-{time.strftime('%H%M%S', time.localtime(started))}.md"
    return p


# ---------------------------------------------------------------- entrée
def parse_args(argv=None) -> Config:
    ap = argparse.ArgumentParser(prog="hardware_validation",
                                 description="Validation matérielle du Minolta DiMAGE Scan Dual II (rapport automatique)")
    ap.add_argument("--from", dest="from_step", choices=STEPS, help="reprendre à partir de cette étape")
    ap.add_argument("--only", help="étapes à exécuter, ex. a,c")
    ap.add_argument("--out", help="dossier des images et du journal (défaut : validation-out/<date_heure>)")
    ap.add_argument("--report-root", default=str(paths.ROOT / "docs" / "validation"))
    ap.add_argument("--pause", type=float, default=float(os.environ.get("FSS_HV_PAUSE", 30)))
    ap.add_argument("--max-wait", type=float, default=float(os.environ.get("FSS_HV_MAX_WAIT", 300)))
    ap.add_argument("--poll", type=float, default=float(os.environ.get("FSS_HV_POLL", 10)))
    ap.add_argument("--scan-timeout", type=float, default=float(os.environ.get("FSS_HV_SCAN_TIMEOUT", 0)) or None,
                    help="délai maximal d'une numérisation (défaut : 900 s, 2400 s au-delà de 1200 dpi)")
    ap.add_argument("--stab-frame", type=int, default=1)
    ap.add_argument("--yes", action="store_true", help="pas de compte à rebours avant de commencer")
    a = ap.parse_args(argv)
    steps = STEPS
    if a.only:
        steps = [s.strip() for s in a.only.split(",") if s.strip() in STEPS]
    elif a.from_step:
        steps = STEPS[STEPS.index(a.from_step):]
    if "a" not in steps:
        steps = ["a"] + steps       # la détection précède toujours : il faut le nom du périphérique
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    out = Path(a.out) if a.out else paths.ROOT / "validation-out" / stamp
    cfg = Config(out_dir=out, report_root=Path(a.report_root), steps=steps, pause_s=a.pause,
                 max_wait_s=a.max_wait, poll_s=a.poll, stab_frame=a.stab_frame,
                 countdown_s=0 if a.yes else 5)
    if a.scan_timeout:
        cfg.scan_timeout_low_s = cfg.scan_timeout_high_s = a.scan_timeout
    return cfg


def run(cfg: Config) -> int:
    started = time.time()
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    log = Journal(cfg.out_dir / "journal.log")
    runner = Runner(cfg, log)
    log(f"FilmScan Studio — validation matérielle, étapes {','.join(cfg.steps)}")
    driver = sane.driver_check()
    log(f"pilote isolé : {sanitize(json.dumps(driver, ensure_ascii=False))}")
    report = report_path_for(cfg, started)

    def on_sigint(*_):
        runner.interrupted = True
        if runner.proc and runner.proc.poll() is None:
            runner.proc.send_signal(signal.SIGINT)       # sane_cancel propre
        else:
            raise KeyboardInterrupt
    old = signal.signal(signal.SIGINT, on_sigint)
    lock = None
    try:
        if not driver["ok"]:
            raise Abort("pilote SANE isolé incomplet ou introuvable",
                        "Construire le pilote : scripts/build_driver.sh (puis relancer).")
        lock = sane.HardwareLock()
        if not lock.acquire(timeout=2):
            raise Abort("le scanner est déjà utilisé par FilmScan Studio ou un autre processus",
                        "Fermer FilmScan Studio, puis relancer.")
        for i in range(cfg.countdown_s, 0, -1):
            print(f"Démarrage dans {i} s… (Ctrl+C pour annuler)", flush=True)
            time.sleep(1)
        for s in cfg.steps:
            log(f"=== étape {s} : {STEP_TITLES[s]} ===")
            getattr(runner, f"step_{s}")()
    except Abort as e:
        runner.abort = e
        log(f"ARRÊT : {e.reason}")
        log(f"INTERVENTION : {e.intervention}")
    except KeyboardInterrupt:
        runner.abort = Abort("série interrompue par l'utilisateur (Ctrl+C)", "Aucune : relancer quand vous le souhaitez.")
        log("ARRÊT : interruption utilisateur")
    finally:
        signal.signal(signal.SIGINT, old)
        if lock:
            lock.release()
    path = write_report(cfg, runner, started, driver, report)
    log(f"rapport : {sanitize(str(path))}")
    fails = sum(r.verdict == "FAIL" for r in runner.results)
    print(f"\nRapport : {path}\n{sum(r.verdict == 'PASS' for r in runner.results)} PASS, {fails} FAIL"
          + (f" — SÉRIE ARRÊTÉE : {runner.abort.reason}" if runner.abort else ""))
    return 0 if not fails and not runner.abort else 1


def main(argv=None):
    return run(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
