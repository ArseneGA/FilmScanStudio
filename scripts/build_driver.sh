#!/usr/bin/env bash
# Reconstruit le pilote SANE Avision corrigé pour le Minolta DiMAGE Scan Dual II (0638:026a),
# dans un préfixe ISOLÉ. Aucune écriture hors des dossiers choisis (--work et --prefix / --destdir).
# Le SANE du système n'est ni lu ni remplacé.
#
#   scripts/build_driver.sh [--work DIR] [--prefix DIR] [--destdir DIR] [--jobs N] [--keep-work] [--replace]
#
#   --work DIR     dossier de travail (téléchargements, sources, compilation) [build/driver]
#   --prefix DIR   préfixe d'installation du pilote isolé                     [prefix]
#                  (c'est le dossier que FilmScan Studio utilise : voir docs/TECHNIQUE.md)
#   --destdir DIR  installation « mise en scène » (paquet .deb) : les fichiers vont dans
#                  DIR/<prefix> mais le pilote est compilé pour <prefix> (chemin absolu requis)
#   --replace      si <prefix> existe sans être un pilote construit par ce script (ex. build
#                  manuel de la phase 1), il est DÉPLACÉ en <prefix>.ancien-<date> (jamais effacé)
#
# Étapes : téléchargement de SANE backends 1.4.0 (gitlab.com/sane-project/backends), contrôle
# d'intégrité, macros autoconf-archive récupérées dans m4/ (téléchargement épinglé + sha256, ou
# copie de l'autoconf-archive installé), patches/0001 → 0002 → 0003 dans l'ordre, compilation
# BACKENDS="avision test", configuration (dll.conf, avision.conf avec « usb 0x0638 0x026a »),
# vérification que libsane-avision se charge et que le backend « test » produit une image.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
SANE_VERSION="1.4.0"
SANE_URL="https://gitlab.com/sane-project/backends/-/archive/${SANE_VERSION}/backends-${SANE_VERSION}.tar.gz"
# Empreinte du CONTENU de l'archive (liste triée « sha256  chemin » de tous les fichiers, puis sha256) :
# indépendante de la recompression gzip de GitLab. Calculée sur backends-1.4.0.
SANE_TREE_SHA256="372c3c0bd8e2f38c8c36ba5dd88bfc8707ae237ffa4e1303118add77fa496157"
# Macros autoconf-archive (version 2022.09.03), sha256 vérifiés.
AA_TAG="v2022.09.03"
AA_URL="https://raw.githubusercontent.com/autoconf-archive/autoconf-archive/${AA_TAG}/m4"
declare -A AA_SHA=(
  [ax_cxx_compile_stdcxx.m4]=9df083f4aaeb7dc3f4b45066f613960325e756abe4c6cc1f156fe76d3cff2159
  [ax_cxx_compile_stdcxx_11.m4]=d75fc9fe4502eea02e8c5bfb61b88a04cd08aa6d5bd757fe66e9a9a1e4781b46
  [ax_create_stdint_h.m4]=78c3eb313c74e5577c94151982667023ea1a36ab4acf63a1a034664c525947dc
)
PATCHES=(0001-minolta-film-holder-busy-v2.patch 0002-minolta-gamma-4096-interpolation-r009.patch
         0003-minolta-robustness-frame-cover-io.patch)

WORK="$ROOT/build/driver"; PREFIX="$ROOT/prefix"; DESTDIR=""; JOBS="$(nproc 2>/dev/null || echo 2)"; KEEP=0; REPLACE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --work) WORK="$2"; shift 2;;
    --prefix) PREFIX="$2"; shift 2;;
    --destdir) DESTDIR="$2"; shift 2;;
    --jobs) JOBS="$2"; shift 2;;
    --keep-work) KEEP=1; shift;;
    --replace) REPLACE=1; shift;;
    -h|--help) sed -n '2,20p' "$0"; exit 0;;
    *) echo "option inconnue : $1" >&2; exit 2;;
  esac
done
abspath() { mkdir -p "$1" && (cd "$1" && pwd); }
case "$PREFIX" in /*) ;; *) PREFIX="$(abspath "$PREFIX")";; esac
WORK="$(abspath "$WORK")"
[ -n "$DESTDIR" ] && DESTDIR="$(abspath "$DESTDIR")"
case "$PREFIX" in /|/usr|/usr/local|/usr/*|/etc*|/lib*|/bin*|/sbin*)
  echo "Refus : le préfixe $PREFIX est un dossier système. Le pilote doit rester isolé." >&2; exit 2;; esac
INST="${DESTDIR}${PREFIX}"     # là où les fichiers sont réellement écrits

say() { printf '\n==> %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "Outil manquant : $1 ($2)" >&2; exit 3; }; }
need curl curl; need tar tar; need gcc gcc; need make make; need autoreconf autoconf; need automake automake
need libtoolize libtool; need autopoint "autopoint (gettext)"; need pkg-config pkg-config; need patch patch
pkg-config --exists libusb-1.0 || { echo "libusb-1.0 (paquet libusb-1.0-0-dev) est requis" >&2; exit 3; }

say "Dossier de travail : $WORK"
say "Préfixe du pilote  : $PREFIX${DESTDIR:+ (mis en scène dans $DESTDIR)}"
mkdir -p "$WORK/dl"

# ---------------------------------------------------------------- 1. sources
TARBALL="$WORK/dl/backends-${SANE_VERSION}.tar.gz"
if [ ! -s "$TARBALL" ]; then
  say "Téléchargement de SANE backends ${SANE_VERSION}"
  curl -fL --retry 4 --retry-delay 5 -o "$TARBALL.part" "$SANE_URL"
  mv "$TARBALL.part" "$TARBALL"
fi
rm -rf "$WORK/src"; mkdir -p "$WORK/src"
tar -xzf "$TARBALL" -C "$WORK/src" --no-same-owner
SRC="$WORK/src/backends-${SANE_VERSION}"
[ -f "$SRC/backend/avision.c" ] || { echo "Archive inattendue : backend/avision.c absent" >&2; exit 4; }
tree_sha() { (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1); }
GOT="$(tree_sha "$SRC")"
if [ "$GOT" != "$SANE_TREE_SHA256" ]; then
  echo "Contenu de l'archive inattendu (empreinte $GOT, attendue $SANE_TREE_SHA256)." >&2
  [ "${FSS_ALLOW_UNVERIFIED:-0}" = 1 ] || exit 4
  echo "FSS_ALLOW_UNVERIFIED=1 : poursuite malgré tout." >&2
else
  echo "Empreinte des sources vérifiée : $GOT"
fi

# ---------------------------------------------------------------- 2. macros autoconf-archive
say "Macros autoconf-archive dans m4/"
for f in "${!AA_SHA[@]}"; do
  dst="$SRC/m4/$f"
  if curl -fsSL --retry 3 -o "$dst.part" "$AA_URL/$f" 2>/dev/null \
     && echo "${AA_SHA[$f]}  $dst.part" | sha256sum -c --quiet - 2>/dev/null; then
    mv "$dst.part" "$dst"; echo "  $f : téléchargé ($AA_TAG), sha256 vérifié"
  else
    rm -f "$dst.part"
    sys="$(aclocal --print-ac-dir 2>/dev/null)/$f"
    [ -f "$sys" ] || { echo "Macro $f introuvable (ni téléchargement, ni paquet autoconf-archive)" >&2; exit 5; }
    cp "$sys" "$dst"; echo "  $f : copié depuis le paquet autoconf-archive installé (sha256 non épinglé)"
  fi
done

# ---------------------------------------------------------------- 3. patches
say "Application des patches (ordre 0001, 0002, 0003)"
for p in "${PATCHES[@]}"; do
  patch -d "$SRC" -p1 --forward --no-backup-if-mismatch --dry-run < "$ROOT/patches/$p" >/dev/null \
    || { echo "Le patch $p ne s'applique pas" >&2; exit 6; }
  patch -d "$SRC" -p1 --forward --no-backup-if-mismatch < "$ROOT/patches/$p"
done

# ---------------------------------------------------------------- 4. compilation
say "autogen"
# l'archive GitLab n'a ni .tarball-version ni historique git : sans ce fichier, autogen.sh
# reconstruirait une version fausse (1.2.1) à partir du dossier ChangeLogs.
echo "$SANE_VERSION" > "$SRC/.tarball-version"
(cd "$SRC" && ./autogen.sh > "$WORK/autogen.log" 2>&1) || { tail -40 "$WORK/autogen.log"; exit 7; }
say "configure (BACKENDS=\"avision test\")"
(cd "$SRC" && BACKENDS="avision test" ./configure --prefix="$PREFIX" --sysconfdir="$PREFIX/etc" \
    --localstatedir="$PREFIX/var" --disable-locking --disable-nls --without-snmp --without-avahi \
    --without-v4l --without-libcurl --without-poppler-glib --without-systemd \
    > "$WORK/configure.log" 2>&1) || { tail -60 "$WORK/configure.log"; exit 8; }
# le chargement dynamique des backends (dlopen) est indispensable : sans lui, dll ne charge rien.
# NB : ne pas passer --enable-dynamic, qui court-circuite la détection de dlopen dans SANE 1.4.0.
grep -q '^#define HAVE_DLOPEN 1' "$SRC/include/sane/config.h" \
  || { echo "ÉCHEC : dlopen non détecté par configure (backends non chargeables)" >&2; exit 8; }
say "make -j$JOBS"
(cd "$SRC" && make -j"$JOBS" > "$WORK/make.log" 2>&1) || { grep -E "error|Error" "$WORK/make.log" | tail -30; exit 9; }
say "make install → $INST"
if [ -e "$INST" ] && [ -n "$(ls -A "$INST" 2>/dev/null)" ]; then
  if [ -f "$INST/FILMSCAN-DRIVER.txt" ]; then
    rm -rf "$INST"        # pilote construit par ce script : remplacé
  elif [ "$REPLACE" = 1 ]; then
    OLD="$INST.ancien-$(date +%Y%m%d-%H%M%S)"
    mv "$INST" "$OLD"; echo "Ancien préfixe conservé : $OLD"
  else
    echo "Refus : $INST existe et n'a pas été construit par ce script (rien n'est effacé)." >&2
    echo "Relancez avec --replace pour le déplacer de côté, ou choisissez un autre --prefix." >&2
    exit 10
  fi
fi
(cd "$SRC" && make install ${DESTDIR:+DESTDIR="$DESTDIR"} > "$WORK/install.log" 2>&1) \
  || { tail -40 "$WORK/install.log"; exit 10; }

# ---------------------------------------------------------------- 5. configuration isolée
say "Configuration du préfixe isolé"
CONF="$INST/etc/sane.d"
# seul avision est actif pour l'application ; le backend « test » (compilé) ne sert qu'aux vérifications
printf '# FilmScan Studio : seul le backend avision du préfixe isolé est chargé\navision\n' > "$CONF/dll.conf"
rm -rf "$CONF/dll.d"; mkdir -p "$CONF/dll.d"
grep -q '^usb 0x0638 0x026a' "$CONF/avision.conf" || printf '\n# Minolta DiMAGE Scan Dual II\nusb 0x0638 0x026a\n' >> "$CONF/avision.conf"
cat > "$INST/FILMSCAN-DRIVER.txt" <<EOF
Pilote SANE isolé pour FilmScan Studio
SANE backends ${SANE_VERSION} + patches : ${PATCHES[*]}
Backends compilés : avision test (actif : avision)
Préfixe : ${PREFIX}
EOF

# ---------------------------------------------------------------- 6. vérifications
say "Vérifications"
export LD_LIBRARY_PATH="$INST/lib:$INST/lib/sane"
export SANE_CONFIG_DIR="$CONF"
LIB="$INST/lib/sane/libsane-avision.so.1"
[ -f "$LIB" ] || { echo "ÉCHEC : $LIB absent" >&2; exit 11; }
grep -q '^usb 0x0638 0x026a' "$CONF/avision.conf" || { echo "ÉCHEC : avision.conf sans 0638:026a" >&2; exit 11; }
# a) la bibliothèque se charge (dlopen) et exporte le point d'entrée SANE
PY="$(command -v python3 || true)"
if [ -n "$PY" ]; then
  "$PY" -I - "$LIB" <<'EOF' || { echo "ÉCHEC : libsane-avision ne se charge pas" >&2; exit 12; }
import ctypes, sys
lib = ctypes.CDLL(sys.argv[1])
for sym in ("sane_avision_init", "sane_avision_open", "sane_avision_start", "sane_avision_exit"):
    getattr(lib, sym)
print("dlopen OK :", sys.argv[1].rsplit("/", 1)[-1], "- symboles SANE présents")
EOF
fi
# b) aucune dépendance vers une libsane du système
if ldd "$LIB" | grep -E 'libsane' | grep -v "$INST" ; then
  echo "ÉCHEC : libsane-avision dépend d'une libsane extérieure au préfixe" >&2; exit 13
fi
if ldd "$INST/bin/scanimage" | grep -E 'libsane' | grep -v "$INST"; then
  echo "ÉCHEC : scanimage utilise une libsane extérieure au préfixe" >&2; exit 13
fi
# c) le patch est bien compilé (chaînes ajoutées par 0001 et 0003)
grep -aq "Minolta busy, retry" "$LIB" && grep -aq "device marked unresponsive" "$LIB" \
  || { echo "ÉCHEC : chaînes des patches absentes du binaire" >&2; exit 14; }
# d) chaîne complète via le backend « test » (aucun matériel), avec une configuration temporaire
TCONF="$WORK/testconf"; rm -rf "$TCONF"; mkdir -p "$TCONF"
printf 'test\n' > "$TCONF/dll.conf"; cp "$CONF/test.conf" "$TCONF/"
L="$(SANE_CONFIG_DIR="$TCONF" "$INST/bin/scanimage" -L 2>&1 || true)"
echo "$L" | grep -q "device \`test:0'" || { echo "ÉCHEC : scanimage -L ne voit pas le backend test : $L" >&2; exit 15; }
SANE_CONFIG_DIR="$TCONF" "$INST/bin/scanimage" -d test:0 --mode Color --depth 16 --resolution 50 --format=tiff > "$WORK/test-backend.tiff"
[ -s "$WORK/test-backend.tiff" ] || { echo "ÉCHEC : image du backend test vide" >&2; exit 16; }
echo "scanimage -L (backend test) OK ; image test : $(stat -c %s "$WORK/test-backend.tiff") octets"
# la configuration de l'application ne charge pas le backend test
L="$("$INST/bin/scanimage" -L 2>&1 || true)"
if echo "$L" | grep -q "test:"; then echo "ÉCHEC : le backend test est actif dans dll.conf" >&2; exit 15; fi
# e) le backend avision s'initialise (aucun scanner attendu ici : liste vide, pas d'erreur fatale)
SANE_DEBUG_AVISION=1 "$INST/bin/scanimage" -d avision -L >/dev/null 2>&1 || true

if [ "$KEEP" = 0 ]; then rm -rf "$WORK/src"; fi
say "Pilote prêt : $INST"
echo "FilmScan Studio le trouve automatiquement s'il est dans <dépôt>/prefix, ou via FSS_PREFIX=$PREFIX"
