#!/usr/bin/env bash
# Construit le paquet Debian/Ubuntu de FilmScan Studio (cible : Ubuntu 22.04 x86_64, Python 3.10).
#
#   packaging/build_deb.sh [--out DIR] [--version X.Y.Z] [--python /usr/bin/python3] [--work DIR]
#
# Contenu du paquet (tout sous /opt/filmscanstudio, rien ne remplace le SANE du système) :
#   /opt/filmscanstudio/filmscan        code de l'application
#   /opt/filmscanstudio/venv            environnement Python isolé (numpy, OpenCV, tifffile, Pillow, PySide6)
#   /opt/filmscanstudio/prefix          pilote SANE avision 1.4.0 corrigé (scripts/build_driver.sh)
#   /opt/filmscanstudio/bin/filmscanstudio, /usr/bin/filmscanstudio (lien)
#   /usr/share/applications/filmscanstudio.desktop, icône
#   /lib/udev/rules.d/70-filmscanstudio-minolta.rules (accès USB non-root au 0638:026a)
# Le venv doit être créé avec le Python du système cible (/usr/bin/python3 = 3.10 sur Ubuntu 22.04).
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
OUT="$ROOT/dist"; PY="/usr/bin/python3"; WORK=""
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$ROOT/pyproject.toml")"
while [ $# -gt 0 ]; do case "$1" in
  --out) OUT="$2"; shift 2;; --version) VERSION="$2"; shift 2;; --python) PY="$2"; shift 2;;
  --work) WORK="$2"; shift 2;; *) echo "option inconnue : $1" >&2; exit 2;; esac; done
WORK="${WORK:-$(mktemp -d)}"; mkdir -p "$WORK" "$OUT"
APP=/opt/filmscanstudio
PKG="$WORK/pkg"; rm -rf "$PKG"; mkdir -p "$PKG$APP" "$PKG/DEBIAN"
PYVER="$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
"$PY" -c 'import sys; assert sys.version_info >= (3, 10)' || { echo "Python >= 3.10 requis" >&2; exit 2; }
echo "==> FilmScan Studio $VERSION, Python $PYVER ($PY), travail : $WORK"

echo "==> Pilote SANE isolé (compilé pour $APP/prefix, mis en scène dans le paquet)"
"$ROOT/scripts/build_driver.sh" --work "$WORK/driver" --prefix "$APP/prefix" --destdir "$PKG"
rm -rf "$PKG$APP/prefix/include" "$PKG$APP/prefix/share/doc" "$PKG$APP/prefix/share/man" \
       "$PKG$APP/prefix/lib/pkgconfig"
find "$PKG$APP/prefix" -name '*.la' -delete

echo "==> Application"
cp -a "$ROOT/filmscan" "$PKG$APP/"
find "$PKG$APP/filmscan" -name '__pycache__' -prune -exec rm -rf {} +
install -m 644 "$ROOT/requirements.txt" "$ROOT/LICENSE" "$PKG$APP/"
mkdir -p "$PKG$APP/bin"
cat > "$PKG$APP/bin/filmscanstudio" <<'EOF'
#!/bin/sh
# Lanceur FilmScan Studio (paquet .deb) : Python isolé + pilote SANE isolé de /opt/filmscanstudio.
HERE=/opt/filmscanstudio
[ -x "$HERE/prefix/bin/scanimage" ] && export FSS_PREFIX="${FSS_PREFIX:-$HERE/prefix}"
export PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}"
exec "$HERE/venv/bin/python" -m filmscan "$@"
EOF
chmod 755 "$PKG$APP/bin/filmscanstudio"

echo "==> Environnement Python isolé"
"$PY" -m venv "$PKG$APP/venv"
"$PKG$APP/venv/bin/python" -m pip install --quiet --upgrade pip
"$PKG$APP/venv/bin/python" -m pip install --quiet --no-compile -r "$ROOT/requirements.txt"
# le venv est relocalisable tant qu'on l'appelle par venv/bin/python (lien vers le Python système) :
# on retire les scripts dont la première ligne pointe vers le dossier de construction
for f in "$PKG$APP/venv/bin/"*; do
  [ -L "$f" ] && continue
  if head -c 200 "$f" | grep -q "$PKG"; then rm -f "$f"; fi
done
grep -rlI "$PKG" "$PKG$APP/venv" 2>/dev/null | while read -r f; do sed -i "s#$PKG##g" "$f"; done
find "$PKG$APP/venv" -name '__pycache__' -prune -exec rm -rf {} +
readlink "$PKG$APP/venv/bin/python" | grep -q '^/' || ln -sfn "$(readlink -f "$PY")" "$PKG$APP/venv/bin/python"

echo "==> Intégration au bureau et udev"
mkdir -p "$PKG/usr/bin" "$PKG/usr/share/applications" "$PKG/usr/share/icons/hicolor/scalable/apps" \
         "$PKG/lib/udev/rules.d" "$PKG/usr/share/doc/filmscanstudio"
ln -s "$APP/bin/filmscanstudio" "$PKG/usr/bin/filmscanstudio"
sed -e "s#@PREFIX@/bin/filmscanstudio#/usr/bin/filmscanstudio#" -e "s#@PREFIX@/filmscan/resources/filmscan.svg#filmscanstudio#" \
    "$ROOT/packaging/filmscanstudio.desktop.in" > "$PKG/usr/share/applications/filmscanstudio.desktop"
install -m 644 "$ROOT/filmscan/resources/filmscan.svg" "$PKG/usr/share/icons/hicolor/scalable/apps/filmscanstudio.svg"
install -m 644 "$ROOT/packaging/70-minolta-scandual2.rules" "$PKG/lib/udev/rules.d/70-filmscanstudio-minolta.rules"
install -m 644 "$ROOT/LICENSE" "$PKG/usr/share/doc/filmscanstudio/copyright"

SIZE="$(du -sk "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: filmscanstudio
Version: $VERSION
Architecture: amd64
Maintainer: FilmScan Studio <noreply@users.noreply.github.com>
Installed-Size: $SIZE
Depends: python$PYVER, libusb-1.0-0, libegl1, libgl1, libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libdbus-1-3, libglib2.0-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0
Section: graphics
Priority: optional
Description: numérisation et développement de négatifs argentiques
 FilmScan Studio pilote le Minolta DiMAGE Scan Dual II (USB 0638:026a) via un
 pilote SANE avision corrigé, installé de façon isolée dans /opt/filmscanstudio
 (le SANE du système n'est ni utilisé ni modifié), et développe les négatifs
 (conversion, réglages en virgule flottante, export TIFF 16 bits).
EOF
cat > "$PKG/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
  command -v udevadm >/dev/null 2>&1 && { udevadm control --reload-rules || true; udevadm trigger --subsystem-match=usb --attr-match=idVendor=0638 || true; }
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF
cat > "$PKG/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = remove ] || [ "$1" = purge ]; then
  command -v udevadm >/dev/null 2>&1 && udevadm control --reload-rules || true
  rm -rf /opt/filmscanstudio/filmscan/__pycache__ 2>/dev/null || true
fi
exit 0
EOF
chmod 755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"

DEB="$OUT/filmscanstudio_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group --build -Zxz "$PKG" "$DEB"
echo "==> Paquet : $DEB ($(du -h "$DEB" | cut -f1))"
