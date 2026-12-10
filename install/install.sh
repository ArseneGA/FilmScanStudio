#!/bin/bash
# Installation RÉVERSIBLE du pilote SANE/Avision Minolta (build isolé) — niveau utilisateur.
# Ne modifie AUCUN fichier système (/usr, /etc). Désinstallation: ./uninstall.sh
#   ./install.sh [--dest DIR] [--dry-run]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${HOME}/.local/opt/filmscanstudio-sane"; BIN="${HOME}/.local/bin"; DRY=0
while [ $# -gt 0 ]; do case "$1" in
  --dest) DEST="$2"; shift 2;; --dry-run) DRY=1; shift;; *) echo "option inconnue: $1"; exit 1;; esac; done
SRC="$ROOT/prefix"
[ -f "$SRC/lib/sane/libsane-avision.so.1" ] || { echo "Build absent: $SRC (lancez scripts/build_driver.sh)"; exit 1; }
run(){ if [ $DRY = 1 ]; then echo "[dry-run] $*"; else eval "$@"; fi; }
[ -e "$DEST" ] && { echo "Destination déjà présente: $DEST (lancez ./uninstall.sh --dest '$DEST' d'abord)"; exit 1; }
echo "Installation dans: $DEST   (wrappers dans: $BIN)"
run "mkdir -p '$DEST' '$BIN'"
run "cp -a '$SRC/lib' '$SRC/bin' '$DEST/'"
run "mkdir -p '$DEST/etc' && cp -a '$SRC/etc/sane.d' '$DEST/etc/'"
if [ $DRY = 0 ]; then
  printf 'avision\n' > "$DEST/etc/sane.d/dll.conf"
  grep -q '^usb 0x0638 0x026a' "$DEST/etc/sane.d/avision.conf" || printf '\nusb 0x0638 0x026a\n' >> "$DEST/etc/sane.d/avision.conf"
  cat > "$DEST/env.sh" <<EOT
# source ce fichier pour utiliser le pilote isolé (sans toucher au SANE du système)
export LD_LIBRARY_PATH="$DEST/lib:$DEST/lib/sane\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}"
export SANE_CONFIG_DIR="$DEST/etc/sane.d"
export PATH="$DEST/bin:\$PATH"
EOT
  for t in scanimage sane-find-scanner; do
    cat > "$BIN/fss-$t" <<EOT
#!/bin/bash
# wrapper FilmScanStudio (désinstaller avec install/uninstall.sh)
source "$DEST/env.sh"
exec "$DEST/bin/$t" "\$@"
EOT
    chmod +x "$BIN/fss-$t"
  done
  ( cd "$DEST" && find . -type f ! -name MANIFEST.sha256 -print0 | sort -z | xargs -0 sha256sum > MANIFEST.sha256 )
  printf '%s\n' "$BIN/fss-scanimage" "$BIN/fss-sane-find-scanner" > "$DEST/WRAPPERS"
  echo "OK. Test: fss-scanimage -L   (le SANE du système reste inchangé)"
fi
