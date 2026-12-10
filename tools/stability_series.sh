#!/bin/bash
# Série de stabilité: N cadres consécutifs (un processus par cadre, 30 s de pause)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; TAG=${1:-stab}; shift; DPI=${1:-600}; shift
for f in "$@"; do
  sleep 30
  "$ROOT/tools/scan_frame.sh" "$f" "$DPI" Color "$TAG" || { echo "ECHEC cadre $f"; exit 1; }
done
echo "SERIE TERMINEE OK"
