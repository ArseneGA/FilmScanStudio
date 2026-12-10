#!/usr/bin/env bash
# Désinstallation de FilmScan Studio. Vos pellicules (~/FilmScanStudio-Pellicules) et votre base ne sont PAS supprimées
# sauf avec --purge-data (la base et les réglages uniquement ; jamais les images).
set -euo pipefail
DEST="${FSS_INSTALL_DIR:-$HOME/.local/share/filmscanstudio/app}"
rm -rf "$DEST"
rm -f "$HOME/.local/bin/filmscanstudio" "$HOME/.local/share/applications/filmscanstudio.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$HOME/.local/share/applications" || true
if [ "${1:-}" = "--purge-data" ]; then
  rm -rf "$HOME/.local/share/filmscanstudio" "$HOME/.config/filmscanstudio" "$HOME/.cache/filmscanstudio"
  echo "Base de données, réglages et cache supprimés. Les dossiers de pellicules sont conservés."
fi
echo "FilmScan Studio désinstallé."
