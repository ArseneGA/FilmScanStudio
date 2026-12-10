#!/bin/bash
# Usage: scan_frame.sh <frame> <dpi> [mode=Color] [tag]
# Un processus par cadre; journaux détaillés dans logs/, image dans out/.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; source "$ROOT/env.sh"
F=$1; DPI=$2; MODE=${3:-Color}; TAG=${4:-run}
W0=$(date +%s); DEV=""
for i in $(seq 1 60); do   # attend jusqu'à ~300 s que le scanner ait fini son mouvement
  DEV=$(timeout 60 scanimage -L 2>/dev/null | sed -n "s/device \`\(.*\)' is.*/\1/p")
  [ -n "$DEV" ] && break; sleep 5
done
[ -n "$DEV" ] || { echo "ERREUR: scanner non détecté après 300 s"; exit 2; }
echo "scanner disponible après $(( $(date +%s)-W0 )) s d'attente"
BASE="$ROOT/out/${TAG}_f${F}_${DPI}dpi_$(echo $MODE | tr -d ' ')"
LOG="$ROOT/logs/${TAG}_f${F}_${DPI}dpi_$(date +%H%M%S).err"
START=$(date +%s)
SANE_DEBUG_AVISION=5 timeout 900 scanimage -d "$DEV" --mode "$MODE" --resolution "$DPI" --frame "$F" --format=tiff > "$BASE.tiff" 2> "$LOG"
RC=$?
echo "frame=$F dpi=$DPI mode='$MODE' rc=$RC duree=$(( $(date +%s)-START ))s size=$(stat -c %s "$BASE.tiff") log=$LOG"
grep -E "release_unit failed|Got error|Max retry|scanimage:" "$LOG" | cut -c1-160 | sed 's/^/  ! /'
exit $RC
