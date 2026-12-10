#!/bin/bash
# Désinstalle ce qu'install.sh a posé (dossier + wrappers). Rien d'autre n'est touché.
set -euo pipefail
DEST="${HOME}/.local/opt/filmscanstudio-sane"
[ "${1:-}" = "--dest" ] && DEST="$2"
[ -f "$DEST/WRAPPERS" ] || { echo "Rien à désinstaller dans $DEST"; exit 1; }
while read -r w; do [ -f "$w" ] && rm -v "$w"; done < "$DEST/WRAPPERS"
rm -rf "$DEST" && echo "Désinstallé: $DEST"
