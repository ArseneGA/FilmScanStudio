"""Robustesse du pilote encapsulé (faux scanimage, aucun matériel), résolution du préfixe, mesures TIFF."""
import os, time
from pathlib import Path
import numpy as np, pytest, tifffile
from filmscan import paths
from filmscan.driver import sane
from filmscan.diag import tiffcheck
from conftest import assert_tiff_ok, install_fake_prefix


def _no_scanimage_left():
    for d in Path("/proc").glob("[0-9]*"):
        try:
            if (d / "comm").read_text().strip() == "scanimage" and (d / "status").read_text().find("State:\tZ") < 0:
                return False
        except OSError:
            pass
    return True


# ---------------------------------------------------------------- scanner muet
def test_mute_scanner_scan_times_out_and_is_killed(fake_prefix, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "hang")
    t0 = time.time()
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("d", out_path=str(tmp_path / "m.tiff")), timeout=2)
    assert e.value.code == "TIMEOUT" and "muet" in e.value.message
    assert time.time() - t0 < 15
    assert not (tmp_path / "m.tiff").exists() and not list(tmp_path.glob("*.part"))
    assert _no_scanimage_left()                              # le processus bloqué a été tué


def test_mute_scanner_detect_and_query_timeout(fake_prefix, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "hang")
    for fn in (lambda: sane.detect(timeout=1.5), lambda: sane.query("d", timeout=1.5)):
        with pytest.raises(sane.ScannerError) as e:
            fn()
        assert e.value.code == "TIMEOUT"


def test_worker_survives_mute_scanner(fake_prefix, tmp_path, monkeypatch):
    """Le processus de travail reste vivant et répond après un délai dépassé."""
    from filmscan.driver.worker import ScannerClient
    monkeypatch.setenv("FAKE_MODE", "hang")
    cl = ScannerClient(str(tmp_path / "w.log"))
    try:
        req = sane.ScanRequest("avision:libusb:001:099", out_path=str(tmp_path / "x.tiff"))
        cl.send("scan", 1, req)
        time.sleep(1.0)
        cl.cancel()                                     # SIGINT ignoré par le faux scanner muet -> kill à 20 s
        end, got = time.time() + 40, []
        while time.time() < end and not any(e[0] == "error" for e in got):
            got += cl.poll(); time.sleep(0.1)
        err = [e for e in got if e[0] == "error"]
        assert err and err[0][2] == "CANCELLED" and cl.alive()
    finally:
        cl.close()
    assert not (tmp_path / "x.tiff").exists()


# ---------------------------------------------------------------- volet ouvert / porte-film absent
def test_cover_open_on_query_and_scan(fake_prefix, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "cover")
    with pytest.raises(sane.ScannerError) as e:
        sane.query("d")
    assert e.value.code == "COVER_OPEN" and "volet" in e.value.message.lower()
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("d", out_path=str(tmp_path / "c.tiff")))
    assert e.value.code == "COVER_OPEN" and not (tmp_path / "c.tiff").exists()


def test_no_film_holder_is_reported(fake_prefix, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "noholder")
    info = sane.query("d")
    assert info.holder == "Empty" and info.holder_absent and not info.holder_present
    assert info.caps.frames == 1                         # le pilote corrigé n'annonce plus que 1..1
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("d", out_path=str(tmp_path / "n.tiff")))
    assert e.value.code == "COVER_OPEN"


def test_holder_states_parsing():
    for text, present, absent in (("Holder type: Film holder (35mm)", True, False), ("Holder type: Empty", False, True),
                                  ("Holder type: unknown", False, False), ("", False, False)):
        i = sane.DeviceInfo("x"); sane.parse_debug(text, i)
        assert (i.holder_present, i.holder_absent) == (present, absent), text


# ---------------------------------------------------------------- préfixe isolé
def test_prefix_resolution_order_and_system_refused(tmp_path):
    a = install_fake_prefix(tmp_path / "a"); b = install_fake_prefix(tmp_path / "b")
    cfg = tmp_path / "cfg"; cfg.mkdir()
    (cfg / "driver.conf").write_text(f"# commentaire\nprefix={b}\n")
    assert paths.resolve_sane_prefix({"FSS_PREFIX": str(a)}, cfg) == (a, "FSS_PREFIX")
    assert paths.resolve_sane_prefix({}, cfg) == (b, "driver.conf")
    # un préfixe système n'est jamais retenu, même demandé explicitement
    p, origin = paths.resolve_sane_prefix({"FSS_PREFIX": "/usr"}, tmp_path / "vide")
    assert p != Path("/usr") and not paths.is_system_prefix(p)
    # préfixe absent : chemin explicite retourné, marqué introuvable (pas de repli sur le système)
    p, origin = paths.resolve_sane_prefix({"FSS_PREFIX": str(tmp_path / "nulle_part")}, tmp_path / "vide")
    if not (paths.ROOT / "prefix" / "bin" / "scanimage").exists():
        assert p == tmp_path / "nulle_part" and "introuvable" in origin


def test_scanimage_path_never_system(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "SANE_PREFIX", Path("/usr"))
    with pytest.raises(sane.ScannerError) as e:
        sane.scanimage_path()
    assert e.value.code == "NO_BACKEND" and "système" in e.value.message
    monkeypatch.setattr(paths, "SANE_PREFIX", tmp_path / "absent")
    with pytest.raises(sane.ScannerError) as e:
        sane.scanimage_path()
    assert e.value.code == "NO_BACKEND" and "build_driver" in e.value.message


def test_sane_env_points_only_to_prefix(fake_prefix):
    env = sane.sane_env()
    assert env["SANE_CONFIG_DIR"] == str(fake_prefix / "etc/sane.d")
    assert env["LD_LIBRARY_PATH"].split(":")[0] == f"{fake_prefix}/lib"
    assert env["PATH"].split(":")[0] == f"{fake_prefix}/bin"
    assert sane.driver_check(fake_prefix)["ok"]


# ---------------------------------------------------------------- mesures TIFF
def test_tiffcheck_measures_12bit_container(tmp_path):
    rng = np.random.default_rng(0)
    a = (rng.integers(0, 4096, (120, 80, 3)).astype(np.uint16) << 4)
    p = tmp_path / "d12.tiff"; tifffile.imwrite(p, a, photometric="rgb")
    r = assert_tiff_ok(p, width=80, height=120, channels=3, bits=16)
    assert r.effective_bits == 12 and r.frac_mult16 == 1.0 and r.levels_bits > 11
    ok, why = tiffcheck.verdict(r, tiffcheck.Expectation(80, 120, 3, 16, bytes_read=a.nbytes))
    assert ok, why


def test_tiffcheck_detects_fake_depth(tmp_path):
    a8 = np.random.default_rng(1).integers(0, 256, (64, 64, 3)).astype(np.uint16) * 257
    p = tmp_path / "fake16.tiff"; tifffile.imwrite(p, a8, photometric="rgb")
    r = tiffcheck.analyze(p)
    assert r.effective_bits == 8 and r.levels_bits <= 8


@pytest.mark.allow_bad_tiff
def test_tiffcheck_detects_corruption(tmp_path):
    a = np.random.default_rng(2).integers(0, 256, (200, 50, 3)).astype(np.uint8)
    good = tmp_path / "g.tiff"; tifffile.imwrite(good, a, photometric="rgb")
    trunc = tmp_path / "t.tiff"; trunc.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    r = tiffcheck.analyze(trunc)
    assert not tiffcheck.verdict(r, tiffcheck.Expectation())[0]
    empty = tmp_path / "e.tiff"; empty.write_bytes(b"")
    assert not tiffcheck.analyze(empty).readable
    c = a.copy(); c[50:60] = c[50]; c[-20:] = 0
    bad = tmp_path / "b.tiff"; tifffile.imwrite(bad, c, photometric="rgb")
    r = tiffcheck.analyze(bad)
    assert r.dup_lines == 9 and r.zero_tail == 20
    ok, why = tiffcheck.verdict(r, tiffcheck.Expectation(50, 200, 3, 8))
    assert not ok and any("dupliquées" in w for w in why) and any("fin d'image" in w for w in why)
    ok, why = tiffcheck.verdict(tiffcheck.analyze(good), tiffcheck.Expectation(51, 200, 3, 8))
    assert not ok and "largeur" in why[0]


def test_tiffcheck_geometry_nominal():
    w, h = tiffcheck.nominal_size(600)
    r = tiffcheck.TiffReport(path="x", readable=True, segments_in_file=True, width=564, height=850, channels=3,
                             container_bits=8)
    # 564x850 : taille mesurée sur le matériel à 600 dpi (validated.json) -> dans la tolérance
    assert tiffcheck.verdict(r, tiffcheck.Expectation(nominal_width=w, nominal_height=h))[0]
    r.width = 500
    assert not tiffcheck.verdict(r, tiffcheck.Expectation(nominal_width=w, nominal_height=h))[0]


def test_warmup_wait_after_power_on(monkeypatch):
    """Aucune commande dans les 90 s qui suivent l'allumage : interrogé trop tôt, le scanner se bloque."""
    monkeypatch.delenv("FSS_WARMUP_S", raising=False)
    assert sane.warmup_s() == 90
    monkeypatch.setenv("FSS_WARMUP_S", "3")
    up = [1.0]; t0 = time.time()
    monkeypatch.setattr(sane, "usb_connected_s", lambda *a, **k: up[0] + (time.time() - t0))
    notes = []
    waited = sane.wait_warmup(on_state=notes.append)
    assert 1.5 <= waited <= 3.5 and notes and "mise en route" in notes[0]
    up[0] = 500.0
    assert sane.wait_warmup() == 0                              # scanner allumé depuis longtemps : pas d'attente
    monkeypatch.setattr(sane, "usb_connected_s", lambda *a, **k: None)
    assert sane.wait_warmup() == 0                              # scanner absent : pas de blocage
