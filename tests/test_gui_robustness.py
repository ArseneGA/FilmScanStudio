"""Robustesse de l'interface (offscreen) : annulation d'export, import 16 bits, reprise après plantage,
porte-film absent, fermeture propre. Scanner SIMULÉ ou faux scanimage : aucun matériel."""
import json, os, signal, subprocess, sys, textwrap, time
from pathlib import Path
import numpy as np, pytest, tifffile
from PySide6.QtWidgets import QApplication
from conftest import assert_tiff_ok, make_scene

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def qapp():
    from filmscan.ui import theme
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def spin(app, cond, timeout=30.0):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def _env(monkeypatch, tmp_path):
    from filmscan import paths
    monkeypatch.setenv("FSS_DATA", str(tmp_path / "d")); monkeypatch.setattr(paths, "DATA_DIR", tmp_path / "d")
    monkeypatch.setattr(paths, "LOG_DIR", tmp_path / "d" / "logs"); monkeypatch.setattr(paths, "CACHE_DIR", tmp_path / "c")
    paths.ensure_dirs()


@pytest.fixture(autouse=True)
def no_modal(monkeypatch):
    """Les boîtes de dialogue modales bloqueraient le test : on enregistre leur texte."""
    from PySide6.QtWidgets import QMessageBox
    shown = []
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: shown.append(a[2] if len(a) > 2 else a)))
    return shown


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    monkeypatch.setenv("FAKE_DELAY", "0.01")
    from filmscan.library.db import Library
    from filmscan.ui.main_window import MainWindow
    made = []

    def make(demo=True, recovered=False, lib=None):
        lib = lib or Library(tmp_path / "l.sqlite", tmp_path / "rolls")
        w = MainWindow(lib, demo_mode=demo, recovered=recovered); w.resize(1200, 800); w.show()
        made.append(w); return w
    yield make
    for w in made:
        w.close_clean()


def neg16(path: Path, h=900, w=1300, seed=0):
    """Négatif couleur 16 bits « réel » (bruit fin, > 8 bits utiles)."""
    rng = np.random.default_rng(seed)
    pos = make_scene(h, w, seed)
    neg = np.stack([0.9 - 0.75 * pos, 0.6 - 0.5 * pos, 0.4 - 0.33 * pos], 2) + rng.normal(0, 0.003, (h, w, 3))
    tifffile.imwrite(path, (np.clip(neg, 0, 1) * 65535).astype(np.uint16), photometric="rgb")
    return path


# ---------------------------------------------------------------- import 16 bits
def test_import_16bit_tiff_keeps_depth(qapp, window, tmp_path):
    w = window(demo=False)
    (tmp_path / "src").mkdir()
    src = neg16(tmp_path / "src" / "neg16.tif")
    before = src.read_bytes()
    w.import_files([str(src)])
    assert spin(qapp, lambda: w.s.source is not None and w.viewer.main is not None, 30)
    row = w.lib.get_photo(w.s.photo_id)
    assert row["container_bits"] == 16 and row["effective_bits"] == 16
    assert Path(row["raw_path"]).parent.name == "RAW" and src.read_bytes() == before
    a, b = tifffile.imread(src), tifffile.imread(row["raw_path"])
    assert a.dtype == b.dtype == np.uint16 and np.array_equal(a, b)          # copie bit à bit
    r = assert_tiff_ok(row["raw_path"], width=1300, height=900, channels=3, bits=16, min_effective_bits=16)
    assert min(c.levels for c in r.channels_stats) > 4096
    assert "Conteneur 16 bits" in w.st_depth.text() and "16 bits" in w.st_depth.text()
    # traitement float32 : l'aperçu n'est pas réduit à 8 bits
    assert w.s.source.full().dtype == np.float32


# ---------------------------------------------------------------- annulation d'export
def test_export_cancel(qapp, window, tmp_path):
    w = window(demo=False)
    (tmp_path / "src").mkdir()
    files = [str(neg16(tmp_path / "src" / f"n{i}.tif", 1400, 2000, seed=i)) for i in range(6)]
    w.import_files(files)
    assert spin(qapp, lambda: w.s.source is not None, 30)
    ep = w.exp_panel; w.set_module("export")
    ep.fmt.setCurrentIndex(0); ep.scope.setCurrentIndex(1); ep.dest.setText(str(tmp_path / "out"))
    ep.run_export()
    assert ep.busy() and ep.stop.isEnabled() and not ep.go.isEnabled()
    assert spin(qapp, lambda: ep.prog.value() >= 1, 60)                     # 1re photo en cours ou finie
    ep.cancel_export()
    assert spin(qapp, lambda: not ep.busy(), 120), ep.msg.text()
    r = ep.last_result
    assert r["cancelled"] and r["done"] < 6 and "annulé" in ep.msg.text()
    outs = sorted((tmp_path / "out").glob("*.tif"))
    assert len(outs) == len(r["files"]) == r["done"] < 6
    for o in outs:                                                           # chaque fichier écrit est complet
        r = assert_tiff_ok(o, channels=3, bits=16, min_effective_bits=12)
        assert 1800 < r.width <= 2000 and 1200 < r.height <= 1400       # cadre auto possible
    assert not list((tmp_path / "out").glob(".*part*")) and not list((tmp_path / "out").glob("*.part"))
    assert ep.go.isEnabled() and not ep.stop.isEnabled()
    # un nouvel export complet reste possible après l'annulation
    ep.dest.setText(str(tmp_path / "out2")); ep.scope.setCurrentIndex(0); ep.run_export()
    assert spin(qapp, lambda: not ep.busy(), 120) and not ep.last_result["cancelled"]
    assert len(list((tmp_path / "out2").glob("*.tif"))) == 1


def test_close_during_export_finishes_cleanly(qapp, window, tmp_path):
    """Fermer la fenêtre pendant un export : la photo en cours se termine, aucun fichier tronqué,
    aucune émission vers un objet détruit."""
    w = window(demo=False)
    (tmp_path / "src").mkdir()
    w.import_files([str(neg16(tmp_path / "src" / f"n{i}.tif", 1200, 1800, seed=i)) for i in range(4)])
    assert spin(qapp, lambda: w.s.source is not None, 30)
    ep = w.exp_panel; ep.scope.setCurrentIndex(1); ep.dest.setText(str(tmp_path / "out")); ep.run_export()
    assert spin(qapp, lambda: ep.prog.value() >= 1, 60)
    t0 = time.time(); w.close_clean()
    assert time.time() - t0 < 60
    assert ep.tasks.active_count() == 0 and w.s.tasks.active_count() == 0
    for o in (tmp_path / "out").glob("*.tif"):
        assert_tiff_ok(o, bits=16)
    w.close_clean()                                                          # idempotent


# ---------------------------------------------------------------- reprise après plantage
CRASHER = textwrap.dedent("""
    import os, signal, sys, time
    sys.path.insert(0, sys.argv[1])
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from pathlib import Path
    from filmscan import app as A, paths
    from PySide6.QtWidgets import QApplication
    qa = QApplication([])
    paths.ensure_dirs()
    assert A.begin_session_flag(paths.DATA_DIR) is False
    from filmscan.library.db import Library
    from filmscan.ui.main_window import MainWindow
    lib = Library(paths.DATA_DIR / "library.sqlite", Path(sys.argv[2]))
    w = MainWindow(lib, demo_mode=False); w.show()
    w.import_files([sys.argv[3]])
    pid = max(p["id"] for p in lib.photos())
    end = time.time() + 30
    while time.time() < end and not (w.s.source is not None and w.s.photo_id == pid):
        qa.processEvents(); time.sleep(0.02)
    assert w.s.photo_id == pid
    w.s.mutate(lambda r: setattr(r.develop, "ev", 0.85))
    end = time.time() + 2                       # laisse la sauvegarde automatique (500 ms) s'exécuter
    while time.time() < end:
        qa.processEvents(); time.sleep(0.02)
    print("PID", w.s.photo_id, flush=True)
    os.kill(os.getpid(), signal.SIGKILL)        # plantage brutal : aucune fermeture propre
""")


def test_recovery_after_unexpected_close(qapp, window, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    (tmp_path / "src").mkdir()
    src = neg16(tmp_path / "src" / "r.tif", 400, 600)
    script = tmp_path / "crash.py"; script.write_text(CRASHER)
    env = dict(os.environ, FSS_DATA=str(tmp_path / "d"), FAKE_DELAY="0.01")
    p = subprocess.run([sys.executable, str(script), str(ROOT), str(tmp_path / "rolls"), str(src)],
                       env=env, capture_output=True, text=True, timeout=120)
    assert p.returncode == -signal.SIGKILL, p.stderr[-2000:]
    pid = int(p.stdout.split("PID")[1].split()[0])
    from filmscan import app as A
    from filmscan.library.db import Library
    assert (tmp_path / "d" / "running.flag").exists()
    recovered = A.begin_session_flag(tmp_path / "d")
    assert recovered is True
    lib = Library(tmp_path / "d" / "library.sqlite", tmp_path / "rolls")
    assert lib.get_recipe(pid).develop.ev == 0.85                    # réglage sauvegardé avant le plantage
    assert_tiff_ok(lib.get_photo(pid)["raw_path"], bits=16)          # original intact
    w = window(demo=True, recovered=True, lib=lib)
    assert "Fermeture inattendue" in w.st_msg.text()
    assert spin(qapp, lambda: w.s.photo_id == pid, 10)              # dernière photo rouverte
    A.end_session_flag(tmp_path / "d")
    assert not (tmp_path / "d" / "running.flag").exists() and A.begin_session_flag(tmp_path / "d") is False


# ---------------------------------------------------------------- porte-film absent / volet ouvert
def _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, mode):
    from filmscan.ui.scan_panel import ScanController
    from filmscan.library.db import Library
    monkeypatch.setenv("FAKE_MODE", mode); monkeypatch.setenv("FAKE_DELAY", "0.01")
    _env(monkeypatch, tmp_path)
    lib = Library(tmp_path / "l.sqlite", tmp_path / "rolls")
    ctl = ScanController(lib, demo=False)
    ctl.detect()
    return ctl, lib


def test_missing_film_holder_blocks_scan(qapp, tmp_path, monkeypatch, fake_prefix):
    ctl, lib = _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, "noholder")
    try:
        assert spin(qapp, lambda: ctl.info is not None, 40), ctl.last_error
        assert ctl.info["holder_absent"] and not ctl.info["holder_present"]
        msgs = []; ctl.message.connect(lambda l, t: msgs.append((l, t)))
        rid = lib.add_roll(lib.projects()[0]["id"])
        ctl.start_scan([{"frame": 1, "dpi": 300, "mode": "Color", "out_path": str(tmp_path / "x.tiff"), "roll_id": rid}])
        assert msgs and msgs[-1][0] == "err" and "porte-film" in msgs[-1][1].lower()
        assert ctl.busy_op is None and not (tmp_path / "x.tiff").exists()
        calls = (tmp_path / "fake_state" / "calls.log").read_text()
        assert "--resolution" not in calls                         # aucune numérisation tentée
    finally:
        ctl.close()


def test_scan_errors_cover_then_io_error_no_auto_retry(qapp, tmp_path, monkeypatch, fake_prefix):
    """Volet ouvert : message clair, scanner toujours utilisable. Erreur d'E/S : état « erreur »,
    et AUCUNE nouvelle interrogation automatique (insister bloque le scanner) avant l'action de l'utilisateur."""
    ctl, lib = _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, "ok")
    mode_file = tmp_path / "fake_state" / "mode"
    calls = tmp_path / "fake_state" / "calls.log"
    try:
        assert spin(qapp, lambda: ctl.info is not None and ctl.busy_op is None, 40)
        msgs = []; ctl.message.connect(lambda l, t: msgs.append((l, t)))
        rid = lib.add_roll(lib.projects()[0]["id"])
        job = lambda n: {"frame": 1, "dpi": 300, "mode": "Color", "out_path": str(tmp_path / f"{n}.tiff"), "roll_id": rid}
        mode_file.write_text("cover")
        ctl.start_scan([job("c")])
        assert spin(qapp, lambda: msgs and ctl.busy_op is None, 30)
        assert msgs[-1][0] == "err" and "volet" in msgs[-1][1].lower()
        assert ctl.state == "pret" and not ctl.needs_power_cycle and not (tmp_path / "c.tiff").exists()
        mode_file.write_text("ioerror"); msgs.clear()
        ctl.start_scan([job("e1"), job("e2")])
        assert spin(qapp, lambda: msgs and ctl.busy_op is None, 30)
        assert ctl.state == "erreur" and ctl.needs_power_cycle and not ctl.queue      # la file est vidée
        n_calls = len(calls.read_text().splitlines())
        for _ in range(3):
            ctl._auto_reconnect()
        qapp.processEvents(); time.sleep(0.5)
        assert len(calls.read_text().splitlines()) == n_calls      # aucune nouvelle commande envoyée
        mode_file.write_text("ok")
        ctl.detect(manual=True)                                    # l'utilisateur a rallumé le scanner
        assert spin(qapp, lambda: ctl.state == "pret" and ctl.info is not None and ctl.busy_op is None, 40)
        assert not ctl.needs_power_cycle
    finally:
        ctl.close()


def test_cancel_never_interrupts_running_scan(qapp, tmp_path, monkeypatch, fake_prefix):
    """Sur le vrai scanner, « Annuler » vide la file mais laisse le cadre en cours se terminer :
    une commande interrompue bloque le scanner jusqu'à un cycle d'alimentation (constat du 11/12/2026)."""
    ctl, lib = _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, "ok")
    monkeypatch.setenv("FAKE_DELAY", "0.05")
    try:
        assert spin(qapp, lambda: ctl.info is not None and ctl.busy_op is None, 40)
        signalled = []; monkeypatch.setattr(ctl.client, "cancel", lambda: signalled.append(1))
        msgs = []; ctl.message.connect(lambda l, t: msgs.append((l, t)))
        rid = lib.add_roll(lib.projects()[0]["id"])
        job = lambda f: {"frame": f, "dpi": 300, "mode": "Color", "out_path": str(tmp_path / f"f{f}.tiff"), "roll_id": rid}
        ctl.start_scan([job(1), job(2), job(3)])
        assert ctl.busy_op == "scan"
        ctl.cancel()
        assert not signalled and not ctl.queue                      # aucun signal envoyé au processus
        assert any("se termine" in t for _, t in msgs)
        assert spin(qapp, lambda: ctl.busy_op is None, 60)
        assert (tmp_path / "f1.tiff").exists()                      # le cadre en cours est allé au bout
        assert not (tmp_path / "f2.tiff").exists() and not (tmp_path / "f3.tiff").exists()
        assert len(lib.photos(rid)) == 1
    finally:
        ctl.close()


def test_pause_between_frames_and_cancel_during_pause(qapp, tmp_path, monkeypatch, fake_prefix):
    """Une pause sépare deux cadres (60 s à 2820 dpi, 30 s sinon) ; l'annuler n'envoie rien au scanner."""
    from filmscan.ui.scan_panel import ScanController
    monkeypatch.delenv("FSS_FRAME_PAUSE", raising=False)
    assert ScanController.frame_pause_s(2820) == 60 and ScanController.frame_pause_s(600) == 30
    monkeypatch.setenv("FSS_FRAME_PAUSE", "2")
    ctl, lib = _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, "ok")
    calls = tmp_path / "fake_state" / "calls.log"
    try:
        assert spin(qapp, lambda: ctl.info is not None and ctl.busy_op is None, 40)
        rid = lib.add_roll(lib.projects()[0]["id"])
        job = lambda f: {"frame": f, "dpi": 300, "mode": "Color", "out_path": str(tmp_path / f"p{f}.tiff"), "roll_id": rid}
        ctl.start_scan([job(1), job(2)])
        assert spin(qapp, lambda: ctl.busy_op == "pause", 60)
        assert (tmp_path / "p1.tiff").exists() and ctl.state == "occupe"
        assert spin(qapp, lambda: (tmp_path / "p2.tiff").exists() and ctl.busy_op is None, 60)   # reprise après la pause
        ctl.start_scan([job(3), job(4)])
        assert spin(qapp, lambda: ctl.busy_op == "pause", 60)
        n = len(calls.read_text().splitlines())
        ctl.cancel()
        assert ctl.busy_op is None and ctl.state == "pret" and not ctl.queue
        qapp.processEvents(); time.sleep(2.5); qapp.processEvents()
        assert len(calls.read_text().splitlines()) == n and not (tmp_path / "p4.tiff").exists()
    finally:
        ctl.close()


def test_stalled_transfer_is_detected_quickly(fake_prefix, tmp_path, monkeypatch):
    """Transfert figé en cours de route (constaté 4 fois à 2820 dpi) : erreur STALLED en quelques secondes,
    sans attendre les 180 s du pilote, et aucun fichier partiel conservé."""
    from filmscan.driver import sane
    monkeypatch.setenv("FAKE_MODE", "stall"); monkeypatch.setenv("FSS_STALL_S", "1")
    t0 = time.time()
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("avision:libusb:001:099", out_path=str(tmp_path / "s.tiff")))
    assert e.value.code == "STALLED" and time.time() - t0 < 20
    assert not (tmp_path / "s.tiff").exists() and not (tmp_path / "s.tiff.part").exists()


def test_auto_resume_after_power_cycle(qapp, tmp_path, monkeypatch, fake_prefix):
    """Après un blocage : rien n'est envoyé au scanner tant qu'il n'a pas été rallumé (numéro USB inchangé),
    puis la numérisation reprend d'elle-même au cadre qui a échoué, suivie des cadres en attente."""
    from filmscan.driver import sane
    monkeypatch.setenv("FSS_STALL_S", "1"); monkeypatch.setenv("FSS_RESUME_DELAY", "0")
    devnum = [7]; monkeypatch.setattr(sane, "usb_devnum", lambda *a, **k: devnum[0])
    ctl, lib = _controller_with_fake(qapp, monkeypatch, tmp_path, fake_prefix, "ok")
    mode_file = tmp_path / "fake_state" / "mode"; calls = tmp_path / "fake_state" / "calls.log"
    try:
        assert spin(qapp, lambda: ctl.info is not None and ctl.busy_op is None, 40)
        msgs = []; ctl.message.connect(lambda l, t: msgs.append((l, t)))
        rid = lib.add_roll(lib.projects()[0]["id"])
        job = lambda f: {"frame": f, "dpi": 300, "mode": "Color", "out_path": str(tmp_path / f"r{f}.tiff"), "roll_id": rid}
        mode_file.write_text("stall")
        ctl.start_scan([job(4), job(5), job(6)])
        assert spin(qapp, lambda: ctl.state == "erreur" and ctl.busy_op is None, 40)
        assert [j["frame"] for j in ctl.resume_jobs] == [4, 5, 6] and ctl.needs_power_cycle and not ctl.queue
        assert any("reprendra automatiquement" in t for _, t in msgs)
        mode_file.write_text("ok")
        n = len(calls.read_text().splitlines())
        for _ in range(3):                                         # scanner pas encore rallumé : aucune commande
            ctl._auto_reconnect()
        qapp.processEvents(); time.sleep(0.5); qapp.processEvents()
        assert len(calls.read_text().splitlines()) == n and ctl.resume_jobs
        devnum[0] = 8                                              # l'utilisateur a éteint puis rallumé le scanner
        ctl._auto_reconnect()
        assert spin(qapp, lambda: all((tmp_path / f"r{f}.tiff").exists() for f in (4, 5, 6)) and ctl.busy_op is None, 90)
        assert not ctl.resume_jobs and not ctl.needs_power_cycle and ctl.state == "pret"
        assert sorted(p["frame"] for p in lib.photos(rid)) == [4, 5, 6]
        ctl.start_scan([job(1)]); mode_file.write_text("stall")    # « Annuler » abandonne aussi la reprise
        assert spin(qapp, lambda: ctl.state == "erreur", 40) and ctl.resume_jobs
        ctl.cancel()
        assert not ctl.resume_jobs
    finally:
        ctl.close()
