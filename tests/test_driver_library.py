import os, shutil, stat, time
from pathlib import Path
import numpy as np, pytest, tifffile
from filmscan import paths
from filmscan.driver import sane
from filmscan.driver.worker import ScannerClient

HERE = Path(__file__).parent


@pytest.fixture
def fake_prefix(tmp_path, monkeypatch):
    pre = tmp_path / "prefix"; (pre / "bin").mkdir(parents=True)
    shutil.copy(HERE / "fake_scanimage.py", pre / "bin" / "scanimage")
    shutil.copytree(HERE / "data", pre / "bin" / "data")
    monkeypatch.setattr(paths, "SANE_PREFIX", pre)
    monkeypatch.setenv("FSS_PREFIX", str(pre))   # hérité par le processus worker (spawn)
    monkeypatch.setenv("FSS_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path / "data")
    return pre


def test_parse_real_options():
    caps = sane.parse_options((HERE / "data/options_minolta.txt").read_text())
    assert caps.modes == ["Color", "12bit Color"]
    assert (caps.dpi_min, caps.dpi_max) == (100, 2820) and caps.frames == 6
    assert caps.exposure == (0, 1000) and caps.has_multi_sample and caps.has_infrared
    assert caps.width_mm == 24 and caps.height_mm == 36


def test_parse_debug_info():
    i = sane.DeviceInfo("x")
    sane.parse_debug("Inquiry gives mfg=MINOLTA, model=FS-V1, product revision=1.23.\n"
                     "Holder type: Film holder (35mm)\nFrame amount: 6\nCurrent frame number: 2", i)
    assert i.firmware == "1.23" and i.holder.startswith("Film holder") and i.frame_amount == 6 and i.current_frame == 2


def test_error_classification():
    assert sane.classify_error("scanimage: open of device x failed: Scanner cover is open").code == "COVER_OPEN"
    assert sane.classify_error("open failed: Invalid argument").code == "NEEDS_REPLUG"
    assert sane.classify_error("sane_start: Error during device I/O").code == "IO_ERROR"
    assert sane.classify_error("quelque chose").code == "UNKNOWN"


def test_build_cmd_only_documented_options():
    c = sane.build_cmd(sane.ScanRequest("d", frame=3, dpi=600, exposure=120))
    assert "--exposure" in c and c[c.index("--frame") + 1] == "3"
    assert "--exposure" not in sane.build_cmd(sane.ScanRequest("d"))


def test_scan_progress_and_file(fake_prefix, tmp_path):
    prog = []
    res = sane.run_scan(sane.ScanRequest("d", frame=2, dpi=300, out_path=str(tmp_path / "s.tiff")),
                        on_progress=prog.append)
    a = tifffile.imread(res["path"])
    assert a.shape == (425, 283, 3) and a.dtype == np.uint8
    assert prog and prog[-1] == 1.0 and prog == sorted(prog)
    assert not Path(res["path"] + ".part").exists()


def test_scan_cancel(fake_prefix, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_DELAY", "0.3")
    n = {"i": 0}
    def cancel():
        n["i"] += 1; return n["i"] > 8
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("d", out_path=str(tmp_path / "c.tiff")), should_cancel=cancel)
    assert e.value.code == "CANCELLED" and not (tmp_path / "c.tiff").exists()
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.parametrize("mode,code", [("cover", "COVER_OPEN"), ("ioerror", "IO_ERROR")])
def test_scan_errors(fake_prefix, tmp_path, monkeypatch, mode, code):
    monkeypatch.setenv("FAKE_MODE", mode)
    with pytest.raises(sane.ScannerError) as e:
        sane.run_scan(sane.ScanRequest("d", out_path=str(tmp_path / "e.tiff")))
    assert e.value.code == code and not (tmp_path / "e.tiff").exists()


def test_hardware_lock_exclusive(fake_prefix):
    a, b = sane.HardwareLock(), sane.HardwareLock()
    assert a.acquire(0.2) and not b.acquire(0.3)
    a.release(); assert b.acquire(0.2)


def test_worker_process_end_to_end(fake_prefix, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_DELAY", "0.01")
    cl = ScannerClient(str(tmp_path / "w.log"))
    try:
        got = []
        def wait(kind, t=20):
            end = time.time() + t
            while time.time() < end:
                for e in cl.poll():
                    got.append(e)
                    if e[0] == kind:
                        return e
                time.sleep(0.05)
            raise AssertionError(f"pas de {kind}: {got}")
        cl.send("detect"); devs = wait("devices")[1]; assert devs[0][0].startswith("avision")
        cl.send("query", devs[0][0]); info = wait("info")[1]
        assert info["firmware"] == "1.23" and info["caps"]["dpi_max"] == 2820
        cl.send("scan", 7, sane.ScanRequest(devs[0][0], frame=1, dpi=300, out_path=str(tmp_path / "w.tiff")))
        done = wait("done"); assert done[1] == 7 and Path(done[2]["path"]).exists()
        assert any(e[0] == "progress" for e in got)
        assert cl.alive()
    finally:
        cl.close()


# ---------------------------------------------------------------- bibliothèque
@pytest.fixture
def lib(tmp_path):
    from filmscan.library.db import Library
    return Library(tmp_path / "l.sqlite", tmp_path / "rolls")


def test_library_roll_structure_and_import(lib, gray_neg16, tmp_path):
    pid = lib.projects()[0]["id"]
    rid = lib.add_roll(pid, camera="Minolta X-700", film="HP5", iso=400)
    folder = Path(lib.get_roll(rid)["folder"])
    assert {d.name for d in folder.iterdir()} == {"RAW", "POSITIFS", "EXPORTS", "METADONNEES"}
    src = gray_neg16[0]; before = src.read_bytes()
    ph = lib.import_file(rid, str(src))
    row = lib.get_photo(ph)
    assert Path(row["raw_path"]).parent.name == "RAW" and row["container_bits"] == 16
    assert not os.access(row["raw_path"], os.W_OK) or (Path(row["raw_path"]).stat().st_mode & stat.S_IWUSR) == 0
    assert src.read_bytes() == before                         # source jamais modifiée
    ph2 = lib.import_file(rid, str(src))                      # pas d'écrasement
    assert lib.get_photo(ph2)["raw_path"] != row["raw_path"]
    lib.update_photo(ph, rating=4, favorite=1)
    assert [p["id"] for p in lib.photos(rid, favorites=True)] == [ph]
    assert lib.photos(rid, search="neg16")
    lib.write_sidecar(ph); assert (folder / "METADONNEES").glob("*.json")


def test_recipe_persistence_and_presets(lib, gray_neg16):
    from filmscan.core.recipe import Recipe
    from filmscan.library import presets as P
    rid = lib.add_roll(lib.projects()[0]["id"]); ph = lib.import_file(rid, str(gray_neg16[0]))
    r = Recipe(); r.develop.ev = .4; lib.set_recipe(ph, r)
    assert lib.get_recipe(ph).develop.ev == .4                # sauvegarde automatique relue
    names = {p["name"] for p in lib.presets()}
    for n in ("Fomapan 100", "Fomapan 200", "Fomapan 400", "Ilford HP5 Plus", "Ilford FP4 Plus", "Kodak Tri-X",
              "Kodak T-Max", "Kodak Portra 160", "Kodak Portra 400", "Kodak Portra 800", "Kodak Gold",
              "Kodak Ektar", "Kodak Vision3 500T", "Redscale", "Rollei Infrared"):
        assert n in names
    out = P.apply_partial(Recipe(), P.BUILTIN["Kodak Ektar"])
    assert out.convert.film_type == "color_neg" and out.develop.saturation == 18
    lib.save_preset("Mon style", P.partial_from_recipe(r))
    with pytest.raises(ValueError):
        lib.save_preset("Kodak Ektar", {})
    lib.delete_preset("Mon style"); lib.delete_preset("Kodak Ektar")
    assert "Kodak Ektar" in {p["name"] for p in lib.presets()}


def test_delete_roll_keeps_files_by_default(lib, gray_neg16):
    rid = lib.add_roll(lib.projects()[0]["id"]); ph = lib.import_file(rid, str(gray_neg16[0]))
    raw = lib.get_photo(ph)["raw_path"]
    lib.delete_roll(rid); assert Path(raw).exists() and not lib.photos(rid)
