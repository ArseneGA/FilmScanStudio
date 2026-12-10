"""Test d'intégration de l'interface (offscreen) avec le scanner SIMULÉ : aucune pièce de matériel."""
import json, os, time
from pathlib import Path
import numpy as np, pytest, tifffile
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt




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


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    from filmscan import paths
    monkeypatch.setenv("FSS_DATA", str(tmp_path / "d")); monkeypatch.setattr(paths, "DATA_DIR", tmp_path / "d")
    monkeypatch.setattr(paths, "LOG_DIR", tmp_path / "d" / "logs"); monkeypatch.setattr(paths, "CACHE_DIR", tmp_path / "c")
    monkeypatch.setenv("FAKE_DELAY", "0.01")
    paths.ensure_dirs()
    from filmscan.library.db import Library
    from filmscan.ui.main_window import MainWindow
    lib = Library(tmp_path / "l.sqlite", tmp_path / "rolls")
    w = MainWindow(lib, demo_mode=True); w.resize(1400, 850); w.show()
    yield w
    w.close_clean()


def test_full_workflow(qapp, win, tmp_path):
    w = win
    # 1. scanner simulé détecté
    assert spin(qapp, lambda: w.ctl.state == "pret" and w.ctl.info, 40), w.ctl.last_error
    assert w.ctl.info["firmware"] == "DEMO" and w.ctl.info["caps"]["dpi_max"] == 2820
    # 2. démo : images synthétiques signalées
    w.load_demo()
    assert spin(qapp, lambda: w.viewer.main is not None)
    assert all(r["demo"] == 1 for r in w.lib.photos(w.roll_id))
    pid = w.s.photo_id
    # 3. réglage + annulation + sauvegarde auto
    w.s.mutate(lambda r: setattr(r.develop, "ev", 0.7))
    assert w.s.recipe.develop.ev == 0.7 and w.b_undo.isEnabled()
    w.s.flush(); assert w.lib.get_recipe(pid).develop.ev == 0.7
    w.s.do_undo(); assert w.s.recipe.develop.ev == 0.0
    w.s.do_redo(); assert w.s.recipe.develop.ev == 0.7
    # 4. copier / coller / préréglage
    w.s.copy_settings(); other = [r["id"] for r in w.model.rows if r["id"] != pid][0]
    w.s.paste_settings([other]); assert w.lib.get_recipe(other).develop.ev == 0.7
    w.s.apply_preset_to([other], {"develop": {"saturation": 18}}); assert w.lib.get_recipe(other).develop.saturation == 18
    # 5. numérisation simulée du cadre 2 à 300 dpi
    w.set_module("scan"); got = []
    w.ctl.scanDone.connect(lambda p, path: got.append((p, path)))
    w.scan_panel.frame_btns[1].setChecked(True); w.scan_panel.dpi.setCurrentText("300")
    w.scan_panel.refresh_rolls(w.roll_id); w.scan_panel._scan()
    assert spin(qapp, lambda: got, 40), w.ctl.last_error
    row = w.lib.get_photo(got[0][0])
    assert row["origin"] == "scan" and row["demo"] == 1 and row["frame"] == 2
    a = tifffile.imread(row["raw_path"]); assert a.shape[2] == 3 and row["width"] == a.shape[1]
    from conftest import assert_tiff_ok
    assert_tiff_ok(row["raw_path"], width=row["width"], height=row["height"], channels=3, bits=8)
    import stat as _st                                       # original en lecture seule
    assert (Path(row["raw_path"]).stat().st_mode & (_st.S_IWUSR | _st.S_IWGRP | _st.S_IWOTH)) == 0
    # 6. export TIFF 16 bits du lot
    w.set_module("export"); ep = w.exp_panel
    ep.fmt.setCurrentIndex(0); ep.scope.setCurrentIndex(1); ep.dest.setText(str(tmp_path / "out"))
    ep.run_export()
    ok = spin(qapp, lambda: ep.go.isEnabled() and list((tmp_path / "out").glob("*.tif")), 60)
    assert ok, ep.msg.text()
    outs = sorted((tmp_path / "out").glob("*.tif")); assert len(outs) == len(w.lib.photos(w.roll_id))
    for o in outs:
        b = tifffile.imread(o); assert b.dtype == np.uint16 and (b.ndim == 2 or b.shape[-1] == 3)
        r = assert_tiff_ok(o, bits=16)
        src_bits = json.loads(o.with_suffix(".json").read_text())["acquisition"]["effective_bits"]
        levels = max(c.levels for c in r.channels_stats)
        if src_bits > 8:
            assert levels > 256                       # la profondeur de la source est conservée
        else:
            assert levels <= 256                      # source 8 bits : aucune profondeur inventée
    # 7. tous les modules se rendent sans exception
    for m in ("library", "develop", "scan", "export"):
        w.set_module(m); qapp.processEvents(); assert not w.grab().isNull()


def test_scan_error_is_reported_not_crash(qapp, win, monkeypatch):
    w = win
    assert spin(qapp, lambda: w.ctl.state == "pret", 40)
    msgs = []
    w.ctl.message.connect(lambda l, t: msgs.append((l, t)))
    # chemin illisible -> le worker doit signaler l'erreur et rester vivant
    from filmscan.driver import sane
    w.ctl.client.send("scan", 99, sane.ScanRequest(w.ctl.devices[0][0], dpi=99999, out_path="/proc/nope/x.tiff"))
    w.ctl.busy_op = "scan"
    assert spin(qapp, lambda: msgs or w.ctl.state != "occupe", 20)
    assert w.ctl.client.alive()
