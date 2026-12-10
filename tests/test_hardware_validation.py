"""Le programme de validation matérielle, exécuté de bout en bout contre le FAUX scanimage.

Ces tests vérifient la logique (ordre, attentes, arrêt à la première erreur d'E/S, verdicts,
rapport sans chemin personnel). Ils ne disent RIEN du comportement du vrai scanner.
"""
import json, os
from pathlib import Path
import pytest
from filmscan import paths
from filmscan.driver import sane
from filmscan.validation import hardware as hv


def run_hv(tmp_path, *extra, **env):
    args = ["--out", str(tmp_path / "out"), "--report-root", str(tmp_path / "docs"), "--pause", "0.05",
            "--max-wait", "6", "--poll", "0.2", "--yes", *extra]
    for k, v in env.items():
        os.environ[k] = str(v)
    try:
        code = hv.main(args)
    finally:
        for k in env:
            os.environ.pop(k, None)
    reports = sorted((tmp_path / "docs").rglob("rapport*.md"))
    assert reports, "aucun rapport écrit"
    rep = reports[-1]
    data = json.loads(rep.with_suffix(".json").read_text())
    return code, rep.read_text(), data


def calls(tmp_path):
    f = tmp_path / "fake_state" / "calls.log"
    return f.read_text().splitlines() if f.exists() else []


def scans_called(tmp_path):
    return [c for c in calls(tmp_path) if "--resolution" in c]


def test_full_series_all_pass(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path)
    res = data["results"]
    assert code == 0 and data["aborted"] is None
    assert [r["step"] for r in res] == ["a", "a"] + ["b"] * 6 + ["c"] + ["d"] * 7 + ["e"]
    assert all(r["verdict"] == "PASS" for r in res)
    # jamais de PASS sans mesure : chaque scan porte dimensions, profondeur, lignes, saturation
    for r in res[2:]:
        m = r["measures"]
        for k in ("dimensions", "taille_annoncee", "bits_effectifs", "niveaux_par_canal", "part_multiples_16",
                  "saturation", "lignes_dupliquees", "octets_lus"):
            assert k in m, (r["name"], k)
    sc = scans_called(tmp_path)
    assert len(sc) == 15
    assert all("--frame" in c and "-v" in c.split() for c in sc)
    frames_b = [c.split("--frame ")[1].split()[0] for c in sc[:6]]
    assert frames_b == ["1", "2", "3", "4", "5", "6"]
    assert "--resolution 2820" in sc[6] and "--frame 3" in sc[6]
    assert all("--resolution 600" in c for c in sc[7:14]) and "12bit Color" in sc[14]
    e = res[-1]["measures"]
    assert e["conteneur_bits"] == 16 and e["bits_effectifs"] == 12 and e["part_multiples_16"] == 1.0
    assert "12 bits réels = **OUI**" in md
    # aucun chemin personnel ni nom de machine dans le rapport
    assert str(Path.home()) + "/" not in md and str(tmp_path) not in md.replace("<dépôt>", "")
    # aucune option non documentée ou expérimentale envoyée
    allowed = {"-L", "-d", "--help", "-v", "-p", "--format=tiff", "--mode", "--resolution", "--frame"}
    for c in calls(tmp_path):
        toks = c.split()[1:]
        assert {t for t in toks if t.startswith("-")} <= allowed, c


def test_stops_at_first_io_error(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, FAKE_FAIL_ON_SCAN=3)
    assert code == 1 and data["aborted"]
    assert "cycle" in data["aborted"]["intervention"] or "Éteindre" in data["aborted"]["intervention"]
    assert len(scans_called(tmp_path)) == 3              # aucune tentative après l'erreur d'E/S
    assert calls(tmp_path)[-1].find("--resolution") >= 0  # ni -L, ni --help après l'erreur
    assert "Série arrêtée" in md and "Intervention physique nécessaire" in md
    assert "--from b" in md
    for s in ("c", "d", "e"):
        assert f"| {s} | {hv.STEP_TITLES[s]} | NON EXÉCUTÉ" in md


def test_resume_from_step(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--from", "d")
    assert code == 0
    assert [r["step"] for r in data["results"]] == ["a", "a"] + ["d"] * 7 + ["e"]


def test_waits_for_mute_scanner_after_scan(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--only", "b", FAKE_MUTE_AFTER_SCAN=0.8)
    assert code == 0
    journal = (tmp_path / "out" / "journal.log").read_text()
    assert "scanner muet" in journal and "nouvelle tentative" in journal


def test_waits_for_motor_loading_at_start(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--only", "a", FAKE_MOTOR_S=1.0)
    assert code == 0 and data["results"][0]["measures"]["attente_s"] >= 0


def test_mute_forever_aborts_with_intervention(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--max-wait", "1.5", FAKE_MOTOR_S=1000)
    assert code == 1 and "muet" in data["aborted"]["reason"]
    assert data["results"][0]["verdict"] == "FAIL"           # la détection apparaît comme un échec mesuré
    assert not scans_called(tmp_path)


def test_hung_scanimage_is_killed_and_series_stops(fake_prefix, tmp_path, monkeypatch):
    # -L et --help répondent, la numérisation se bloque : délai dépassé -> arrêt, pas d'insistance
    code, md, data = run_hv(tmp_path, "--only", "b", "--scan-timeout", "2")
    assert code == 0                                       # contrôle : la série normale passe
    real = fake_prefix / "bin" / "scanimage"
    body = real.read_text()
    real.write_text(body.replace('if mode == "hang":', 'if mode == "hang" or ("--resolution" in args and os.environ.get("FAKE_HANG_SCAN")):'))
    code, md, data = run_hv(tmp_path / "2", "--only", "b", "--scan-timeout", "2", FAKE_HANG_SCAN=1)
    assert code == 1 and "bloquée" in data["aborted"]["reason"]
    assert data["results"][-1]["verdict"] == "FAIL"


def test_cover_open_stops_with_cover_intervention(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, FAKE_MODE="cover")
    assert code == 1 and "volet" in data["aborted"]["intervention"]


def test_no_holder_stops_before_any_scan(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, FAKE_MODE="noholder")
    assert code == 1 and "porte-film" in data["aborted"]["intervention"]
    assert not scans_called(tmp_path)


def test_12bit_limited_to_8bit_levels_is_fail(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--only", "e", FAKE_MODE="levels8")
    e = data["results"][-1]
    assert e["step"] == "e" and e["verdict"] == "FAIL" and e["measures"]["bits_effectifs"] == 8
    assert "12 bits réels = **NON**" in md


def test_corrupt_image_fails_measure_but_series_continues(fake_prefix, tmp_path):
    code, md, data = run_hv(tmp_path, "--only", "b", FAKE_MODE="corrupt")
    b = [r for r in data["results"] if r["step"] == "b"]
    assert len(b) == 6 and all(r["verdict"] == "FAIL" for r in b) and data["aborted"] is None


def test_refuses_concurrent_access(fake_prefix, tmp_path):
    lock = sane.HardwareLock(); assert lock.acquire(0.5)      # FilmScan Studio « utilise » le scanner
    try:
        code, md, data = run_hv(tmp_path)
    finally:
        lock.release()
    assert code == 1 and "déjà utilisé" in data["aborted"]["reason"] and not calls(tmp_path)


def test_missing_driver_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SANE_PREFIX", tmp_path / "absent")
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path / "data")
    code, md, data = run_hv(tmp_path)
    assert code == 1 and "build_driver.sh" in data["aborted"]["intervention"]
