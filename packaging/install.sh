#!/usr/bin/env bash
# Installation utilisateur de FilmScan Studio (aucun droit administrateur requis).
# - copie le code et le pilote SANE corrigé (isolé) dans ~/.local/share/filmscanstudio/app
# - crée un environnement Python isolé (venv) et installe les dépendances
# - ajoute le lanceur et le raccourci dans le menu (Zorin / GNOME)
# N'installe ni ne remplace AUCUNE bibliothèque SANE du système.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${FSS_INSTALL_DIR:-$HOME/.local/share/filmscanstudio/app}"
BIN="$HOME/.local/bin"; APPS="$HOME/.local/share/applications"
echo "==> Source : $SRC"; echo "==> Destination : $DEST"
command -v python3 >/dev/null || { echo "python3 est requis"; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,10)' || { echo "Python >= 3.10 requis"; exit 1; }
python3 -m venv --help >/dev/null 2>&1 || { echo "Paquet python3-venv requis : sudo apt install python3-venv"; exit 1; }
[ -d "$SRC/prefix/lib" ] || { echo "Pilote SANE isolé introuvable ($SRC/prefix). Compilez-le d'abord (voir docs/TECHNIQUE.md)."; exit 1; }
mkdir -p "$DEST" "$BIN" "$APPS"
rsync -a --delete --exclude venv --exclude __pycache__ --exclude '.pytest_cache' --exclude out --exclude logs \
      --exclude build --exclude 'src' "$SRC/filmscan" "$SRC/bin" "$SRC/prefix" "$SRC/requirements.txt" "$SRC/LICENSE" "$DEST/"
echo "==> Environnement Python isolé"
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --quiet --upgrade pip
"$DEST/venv/bin/pip" install --quiet -r "$DEST/requirements.txt"
ln -sf "$DEST/bin/filmscanstudio" "$BIN/filmscanstudio"
sed "s#@PREFIX@#$DEST#g" "$SRC/packaging/filmscanstudio.desktop.in" > "$APPS/filmscanstudio.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true
echo "==> Test de démarrage (mode démo, sans interface)"
QT_QPA_PLATFORM=offscreen "$DEST/venv/bin/python" -c "import filmscan, PySide6, numpy, cv2, tifffile, PIL; print('dépendances OK')"
echo
echo "Installé. Lancez « FilmScan Studio » depuis le menu, ou : filmscanstudio  (mode essai : filmscanstudio --demo)"
echo "Accès USB sans root : voir packaging/70-minolta-scandual2.rules (commande sudo à lancer vous-même)."
