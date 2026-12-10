"""Point d'entrée : python -m filmscan [--demo] [--lang fr|en]."""
from __future__ import annotations
import argparse, os, sys, time, traceback
from pathlib import Path


def begin_session_flag(data_dir: Path) -> bool:
    """Pose le témoin d'exécution. Retourne True si le précédent lancement ne s'est pas terminé proprement
    (témoin resté en place : plantage, arrêt forcé, coupure)."""
    flag = Path(data_dir) / "running.flag"
    recovered = flag.exists()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text(str(os.getpid()))
    return recovered


def end_session_flag(data_dir: Path) -> None:
    try:
        (Path(data_dir) / "running.flag").unlink()
    except FileNotFoundError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="filmscanstudio")
    ap.add_argument("--demo", action="store_true", help="mode démo : scanner simulé + images synthétiques")
    ap.add_argument("--lang", choices=("fr", "en"))
    ap.add_argument("--library", help="dossier des pellicules")
    ap.add_argument("--screenshot", help="(test) enregistre une capture puis quitte")
    a = ap.parse_args(argv)
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QSettings
    from . import paths
    from .ui import theme, i18n
    paths.ensure_dirs()
    app = QApplication(sys.argv[:1]); app.setApplicationName("FilmScanStudio"); app.setOrganizationName("FilmScanStudio")
    st = QSettings("FilmScanStudio", "app")
    lang = a.lang or st.value("lang", "fr")
    if a.lang: st.setValue("lang", a.lang)
    i18n.set_lang(lang)
    theme.apply(app)
    from PySide6.QtGui import QIcon
    ic = paths.ROOT / "filmscan" / "resources" / "filmscan.svg"
    if ic.exists(): app.setWindowIcon(QIcon(str(ic)))

    def hook(t, v, tb):
        msg = "".join(traceback.format_exception(t, v, tb))
        with open(paths.LOG_DIR / "errors.log", "a") as f: f.write(time.strftime("%F %T ") + msg + "\n")
        sys.stderr.write(msg)
    sys.excepthook = hook

    recovered = begin_session_flag(paths.DATA_DIR)
    from .library.db import Library
    from .ui.main_window import MainWindow
    db = paths.DATA_DIR / ("library_demo.sqlite" if a.demo else "library.sqlite")
    root = Path(a.library) if a.library else (paths.DATA_DIR / "demo_pellicules" if a.demo else Path.home() / "FilmScanStudio-Pellicules")
    lib = Library(db, root)
    w = MainWindow(lib, demo_mode=a.demo, recovered=recovered)
    w.resize(1500, 900); w.show()
    if a.screenshot:
        from PySide6.QtCore import QTimer
        mod = os.environ.get("FSS_SHOT_MODULE")
        if mod: QTimer.singleShot(int(os.environ.get("FSS_SHOT_DELAY", "9000")) - 1500, lambda: w.set_module(mod))
        QTimer.singleShot(int(os.environ.get("FSS_SHOT_DELAY", "9000")), lambda: (w.grab().save(a.screenshot), app.quit()))
    code = app.exec()
    try: w.close_clean()
    except Exception: pass
    end_session_flag(paths.DATA_DIR)
    return code


if __name__ == "__main__":
    sys.exit(main())
