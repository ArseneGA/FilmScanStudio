"""Processus de travail matériel séparé : l'interface ne bloque jamais sur le scanner.

Protocole (multiprocessing.Queue, messages = tuples picklables) :
  UI -> worker : ("detect",) ("query", device) ("scan", job_id, ScanRequest) ("quit",)
                 l'annulation passe par un multiprocessing.Event partagé
  worker -> UI : ("state", texte) ("devices", [...]) ("info", dict) ("progress", job_id, fraction)
                 ("done", job_id, meta) ("error", job_id, code, message, detail) ("log", ligne)
"""
from __future__ import annotations
import multiprocessing as mp
import queue
import time
import traceback
from . import sane
from .. import paths


def _worker_main(cmd_q, evt_q, cancel_evt, log_path):
    import os
    parent = os.getppid()
    lock = sane.HardwareLock()
    lf = open(log_path, "a", buffering=1)

    def log(line):
        lf.write(time.strftime("%H:%M:%S ") + line + "\n")
        evt_q.put(("log", line))

    while True:
        try:
            msg = cmd_q.get(timeout=0.5)
        except queue.Empty:
            if os.getppid() != parent:      # l'application a disparu : ne pas rester orphelin
                break
            continue
        op = msg[0]
        if op == "quit":
            break
        job = msg[1] if op == "scan" else None
        try:
            if not lock.acquire(timeout=5):
                raise sane.ScannerError("LOCKED", "Un autre processus utilise déjà le scanner.")
            try:
                if op in ("detect", "query", "scan"):
                    w = sane.wait_warmup(on_state=lambda t: evt_q.put(("state", t)))
                    if w:
                        log(f"mise en route : attente de {w:.0f} s après l'allumage")
                if op == "detect":
                    evt_q.put(("state", "Détection du scanner…"))
                    devs = sane.detect()
                    log(f"detect -> {devs}")
                    evt_q.put(("devices", devs))
                elif op == "query":
                    evt_q.put(("state", "Lecture de l'état du scanner…"))
                    info = sane.query(msg[1])
                    d = info.to_dict()
                    log(f"query -> fw={info.firmware} holder={info.holder!r} frames={info.frame_amount}")
                    evt_q.put(("info", d))
                elif op == "scan":
                    cancel_evt.clear()
                    req = msg[2]
                    log(f"scan job={job} frame={req.frame} dpi={req.dpi} mode={req.mode}")
                    meta = sane.run_scan(req, on_progress=lambda f: evt_q.put(("progress", job, f)),
                                         should_cancel=cancel_evt.is_set, on_log=log)
                    evt_q.put(("done", job, meta))
            finally:
                lock.release()
        except sane.ScannerError as e:
            log(f"ERREUR {e.code}: {e.message} [{e.detail}]")
            evt_q.put(("error", job, e.code, e.message, e.detail))
        except Exception as e:  # ne jamais tuer le worker
            log("EXCEPTION " + traceback.format_exc())
            evt_q.put(("error", job, "INTERNAL", f"Erreur interne : {e}", traceback.format_exc()))


class ScannerClient:
    """Côté interface : envoie des commandes, récupère des événements sans bloquer."""

    def __init__(self, log_path: str, demo: bool = False):
        import os
        if demo:                                   # scanner SIMULÉ : jamais de matériel
            os.environ["FSS_PREFIX"] = str(prepare_demo_prefix())
            os.environ["FSS_ROOT"] = str(paths.ROOT)
        ctx = mp.get_context("spawn")
        self.cmd_q, self.evt_q = ctx.Queue(), ctx.Queue()
        self.cancel_evt = ctx.Event()
        self.proc = ctx.Process(target=_worker_main, args=(self.cmd_q, self.evt_q, self.cancel_evt, log_path),
                                daemon=True)
        self.proc.start()

    def send(self, *msg):
        self.cmd_q.put(msg)

    def cancel(self):
        self.cancel_evt.set()

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.evt_q.get_nowait())
            except queue.Empty:
                return out

    def alive(self) -> bool:
        return self.proc.is_alive()

    def close(self):
        try:
            self.cmd_q.put(("quit",))
            self.proc.join(3)
        finally:
            if self.proc.is_alive():
                self.proc.terminate()


def prepare_demo_prefix():
    """Crée un préfixe SANE factice (scanner simulé) dans le dossier de données."""
    import shutil, sys
    pre = paths.DATA_DIR / "demo_prefix"
    (pre / "bin").mkdir(parents=True, exist_ok=True)
    src = paths.ROOT / "filmscan" / "driver" / "demo"
    shutil.copy(src / "options_minolta.txt", pre / "bin" / "options_minolta.txt")
    dst = pre / "bin" / "scanimage"
    text = (src / "scanimage").read_text().split("\n", 1)[1]
    dst.write_text(f"#!{sys.executable}\n" + text); dst.chmod(0o755)
    return pre
