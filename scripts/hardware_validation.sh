#!/usr/bin/env bash
# Validation matérielle du Minolta DiMAGE Scan Dual II — UNE commande.
#
#   scripts/hardware_validation.sh            # toutes les étapes a → e
#   scripts/hardware_validation.sh --from c   # reprise après une intervention physique
#   scripts/hardware_validation.sh --only a,e # étapes choisies (a est toujours exécutée)
#
# Avant de lancer : suivre docs/validation/PROCEDURE.md (volet fermé, porte-film inséré jusqu'à la
# butée, scanner allumé, chargement terminé). Le script :
#   - construit le pilote SANE isolé s'il est absent (scripts/build_driver.sh → ./prefix) ;
#   - prépare un environnement Python minimal (numpy, tifffile) si nécessaire (./venv) ;
#   - exécute les étapes a → e, un processus scanimage à la fois, avec les attentes et pauses
#     apprises sur le matériel, et S'ARRÊTE à la première erreur d'E/S ;
#   - écrit le rapport : docs/validation/<date>/rapport.md (sans chemin personnel) ;
#   - garde images et journal détaillé dans validation-out/ (jamais publiés : .gitignore).
set -euo pipefail
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
cd "$ROOT"

PY=""
for cand in "$ROOT/venv/bin/python" "$(command -v python3 || true)"; do
  [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c 'import numpy, tifffile' 2>/dev/null && { PY="$cand"; break; }
done
if [ -z "$PY" ]; then
  echo "==> Environnement Python minimal (numpy, tifffile) dans ./venv"
  python3 -m venv "$ROOT/venv"
  "$ROOT/venv/bin/pip" install --quiet numpy tifffile imagecodecs
  PY="$ROOT/venv/bin/python"
fi

# pilote isolé : construit s'il manque ou s'il est incomplet (un ancien ./prefix est déplacé, jamais effacé)
if ! "$PY" -c 'import sys; from filmscan.driver import sane; sys.exit(0 if sane.driver_check()["ok"] else 1)' 2>/dev/null; then
  if [ -n "${FSS_PREFIX:-}" ]; then
    echo "FSS_PREFIX=$FSS_PREFIX ne contient pas un pilote complet ; corrigez-le ou retirez la variable." >&2
    exit 2
  fi
  echo "==> Pilote SANE isolé absent ou incomplet : construction dans ./prefix (environ 1 minute)"
  "$ROOT/scripts/build_driver.sh" --prefix "$ROOT/prefix" --replace
fi

exec "$PY" -m filmscan.validation.hardware "$@"
