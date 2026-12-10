# FilmScan Studio — documentation technique

Python 3.10, PySide6 (Qt 6), NumPy, OpenCV, tifffile, Pillow. Cible : Ubuntu 22.04 x86_64.
Licence MIT. Le scanner est un Minolta DiMAGE Scan Dual II (USB 0638:026a, `MINOLTA FS-V1`
pour le backend SANE avision).

```
┌─────────────── interface (PySide6, fil principal) ────────────────┐
│ main_window · scan_panel · develop_panel · library_views · export │
│        Session (rendus) · ThumbCache · TaskRunner (fils)           │
└───────┬───────────────────────┬──────────────────────┬────────────┘
        │ multiprocessing       │ appels directs       │ SQLite
┌───────▼────────┐      ┌───────▼────────┐     ┌───────▼────────┐
│ driver/worker  │      │ core/ (moteur) │     │ library/db     │
│ (processus à   │      │ float32, pur   │     │ projets,       │
│  part)         │      │ NumPy/OpenCV   │     │ pellicules,    │
│ driver/sane    │      └────────────────┘     │ photos, présets│
└───────┬────────┘                             └────────────────┘
        │ subprocess : scanimage (préfixe isolé)
┌───────▼───────────────────────────────────────────┐
│ SANE 1.4.0 + patches 0001–0003, backend avision    │
│ <préfixe>/bin/scanimage, lib/sane/libsane-avision  │
└───────┬───────────────────────────────────────────┘
        │ libusb
   Minolta DiMAGE Scan Dual II
```

## 1. Pilote

### 1.1 Construction : `scripts/build_driver.sh`

1. télécharge `backends-1.4.0.tar.gz` depuis gitlab.com/sane-project/backends ; contrôle une
   **empreinte du contenu** (sha256 de la liste triée des sha256 de tous les fichiers :
   insensible à la recompression gzip de GitLab) ;
2. récupère dans `m4/` les macros autoconf-archive manquantes (`ax_cxx_compile_stdcxx.m4`,
   `ax_cxx_compile_stdcxx_11.m4`, `ax_create_stdint_h.m4`), version 2022.09.03, sha256 épinglés ;
   repli sur le paquet `autoconf-archive` installé si le téléchargement échoue ;
3. applique `patches/0001`, `0002`, `0003` dans l'ordre (refus si un patch ne s'applique pas) ;
4. `autogen.sh` (avec `.tarball-version` = 1.4.0, sinon la version serait reconstruite à tort
   en 1.2.1), `configure BACKENDS="avision test"` avec `--prefix`, `--sysconfdir`,
   `--localstatedir` **dans le préfixe**, `--disable-locking` ; ne **pas** passer
   `--enable-dynamic` (il court-circuite la détection de dlopen dans SANE 1.4.0 : le backend
   dll ne chargerait plus rien) ;
5. installe dans le préfixe (ou `DESTDIR` pour le paquet) ; `dll.conf` = `avision` seul
   (le backend `test` est compilé mais inactif, sinon `scanimage -L` listerait des
   périphériques virtuels) ; `avision.conf` reçoit `usb 0x0638 0x026a` ;
6. vérifie : `dlopen` de `libsane-avision.so.1` et de ses symboles, absence de dépendance à une
   libsane extérieure (`ldd`), présence des chaînes des patches dans le binaire, chaîne
   complète `scanimage -L` + image via le backend `test` dans une configuration temporaire.

Aucune écriture hors de `--work` et `--prefix`/`--destdir` (contrôlé en CI : aucun fichier
nouveau dans `/usr /etc /opt /lib /var/lib/dpkg`). Le préfixe ne peut pas être un dossier
système. Durée : environ 50 s sur 4 cœurs.

### 1.2 Patches (gérés hors du cloud, non modifiés ici)

| Patch | Effet (Scan Dual II uniquement) |
|---|---|
| 0001 film-holder-busy | `get_frame_info` : jusqu'à 20 nouvelles tentatives (100 ms) quand le scanner répond BUSY après la lecture du porte-film |
| 0002 gamma-4096 | table gamma de 4096 octets entièrement interpolée (au lieu de 512), si ASIC C2 |
| 0003 robustness | « fail-fast » : délais courts pour les envois de données, plus aucune commande après un échec de transmission (`io_dead`), BUSY toléré ~15 s après un scan, « cover open » abandonné après 3 lectures, cadre hors plage ramené à 1, lecture de `--frame` jamais en échec, fermeture du tube en cas d'échec du processus lecteur |

### 1.3 Trouver le préfixe : `filmscan/paths.py`

Ordre : `FSS_PREFIX` → `~/.config/filmscanstudio/driver.conf` (`prefix=/chemin`) →
`<racine>/prefix` → `~/.local/opt/filmscanstudio-sane` → `/opt/filmscanstudio/prefix`.
Un candidat n'est retenu que s'il contient `bin/scanimage` ; `/`, `/usr`, `/usr/local`, `/bin`,
`/sbin`, `/usr/lib*`, `/etc` sont **toujours refusés**. Sans préfixe valide, l'erreur
`NO_BACKEND` est affichée : **il n'existe aucun repli sur le SANE du système**.
`sane.sane_env()` place le préfixe en tête de `PATH` et `LD_LIBRARY_PATH` et fixe
`SANE_CONFIG_DIR` ; `sane.driver_check()` diagnostique le préfixe sans contacter le scanner.

### 1.4 Encapsulation : `filmscan/driver/sane.py`, `worker.py`

- Uniquement `scanimage` avec des options SANE documentées (`-L`, `--help`, `--mode`,
  `--resolution`, `--frame`, `--format=tiff`, `-p`, et sur demande `--exposure`,
  `--multi-sample`, `--quality-cal`, `-l -t -x -y`). Aucune commande USB brute ;
  aucun OBJECT_POSITION / LOAD_PAPER ; l'éjection n'est pas implémentée.
- `scanimage -L` est filtré : seuls les périphériques `avision:` (et `demo:` en mode démo).
- Le porte-film est lu dans le journal du backend (`Holder type:` : `Film holder (35mm)`,
  `Empty`, `unknown`…) ; `Empty` bloque la numérisation avec un message clair.
- Les erreurs `stderr` sont classées (`COVER_OPEN`, `IO_ERROR`, `NEEDS_REPLUG`, `TIMEOUT`,
  `BUSY`, `NO_BACKEND`, `CANCELLED`). Après `IO_ERROR`/`NEEDS_REPLUG`, la reconnexion
  automatique est **suspendue** jusqu'au clic « Détecter » (insister bloque le scanner).
- Numérisation : fichier `.part` puis renommage ; annulation par SIGINT (→ `sane_cancel`),
  `kill` après 20 s ; délai maximal 1200 s, processus tué au-delà (`TIMEOUT`).
- Le matériel est piloté par un **processus séparé** (`multiprocessing`, « spawn ») :
  l'interface ne bloque jamais. Un verrou `flock` (`~/.local/share/filmscanstudio/scanner.lock`)
  interdit deux accès simultanés, y compris avec le script de validation.
- `filmscan/driver/validated.json` décrit l'état **réellement vérifié** de chaque fonction ;
  l'interface en tire ses badges. Il se met à jour **à la main**, d'après les rapports.

### 1.5 État matériel (au moment de cette version)

| Fonction | État |
|---|---|
| détection, options, porte-film | validé |
| couleur 8 bits, 600 dpi, cadres 1–6 | validé (564 × 850) |
| 2820 dpi | **échec constaté** (E/S USB, fichier vide, cadre 3) |
| **12 bits réels** | **non validé** (jamais testé) |
| **exposition matérielle** | **non validé** |
| **multi-échantillonnage** | **non validé** |
| **infrarouge** | **non validé** (non exposé dans l'interface) |
| **éjection** | **non supporté** (aucune commande documentée) |

Note : le document de passation `docs/HANDOFF-PHASE1.md` cité par les consignes de cette phase
n'existe pas dans le dépôt ; l'état ci-dessus provient de `validated.json` et des patches.

## 2. Moteur : `filmscan/core`

Fonctions pures (NumPy/OpenCV), sans Qt, testées isolément.

- `imageio` : lecture TIFF/PNG/JPEG **sans changement de profondeur** (uint8/uint16) ;
  `estimate_effective_bits` (multiples de 257 ⇒ 8 bits dilatés, multiples de 16 ⇒ 12 bits) ;
  `to_float` → float32 [0, 1] ; écriture TIFF/PNG 8/16 bits avec profil ICC.
- `geometry` : quarts de tour, miroirs, redressement avec recadrage automatique, recadrage
  normalisé, ratios.
- `analysis` : détection du cadre (bords opaques), du type de film, histogrammes, écrêtage.
- `convert` : négatif → positif, méthodes `levels`, `density`, `ratio` ; base du film
  automatique ou à la pipette ; verrouillage par pellicule.
- `develop` : réglages en lumière linéaire, courbes, mélangeur N&B, détail (désactivé par
  défaut).
- `pipeline` : `Source` (original brut immuable + aperçu réduit) et `render()` : géométrie →
  conversion → développement.
- `recipe` : la recette (dataclasses sérialisées en JSON, clés inconnues ignorées).
- `export` : formats, négatif/positif, redimensionnement, planche-contact ; **écriture
  atomique** (fichier temporaire caché puis `os.replace`), jamais d'écrasement.

## 3. Bibliothèque : `filmscan/library`

SQLite (WAL) : `projects`, `rolls`, `photos` (chemin brut, profondeur conteneur/effective,
recette JSON, note, favori, infos de numérisation), `presets` (intégrés non modifiables).
Chaque pellicule est un dossier `RAW/ POSITIFS/ EXPORTS/ METADONNEES/` ; les originaux
importés sont copiés en lecture seule. La connexion SQLite appartient au fil principal :
les tâches de fond reçoivent des données déjà lues.

## 4. Interface : `filmscan/ui`

- `TaskRunner` (`tasks.py`) : pool de fils Qt pour rendus, vignettes, exports. Les résultats
  passent par un unique signal de l'exécuteur (livrés dans le fil principal), les rappels
  restent référencés jusqu'à la livraison. `shutdown()` : refuse les nouvelles tâches, retire
  celles en attente, annule les tâches coopératives (jeton), attend les tâches en cours
  (délai borné) ; après l'arrêt, plus aucune émission. Cela corrige
  « RuntimeError: Signal source has been deleted » à la fermeture.
- `Session` : recette courante, historique (100 niveaux), sauvegarde automatique (500 ms),
  rendus « fast / preview / full » ; `ThumbCache` : vignettes en cache disque.
- `MainWindow.close_clean()` (idempotente) : sauvegarde, export terminé proprement, tâches
  arrêtées, processus de travail arrêté.
- Reprise après plantage : témoin `running.flag` posé au lancement, retiré à la fermeture
  propre ; s'il est présent au lancement, la fenêtre le signale et rouvre la dernière photo.

## 5. Tests et CI

`QT_QPA_PLATFORM=offscreen python -m pytest -q tests` (66 tests, environ 2 minutes).

- `tests/fake_scanimage.py` imite **l'interface en ligne de commande** de scanimage et les
  messages du backend (modes `ok`, `cover`, `ioerror`, `hang`, `noholder`, `corrupt`,
  `levels8`, erreur au N-ième scan, silence après un scan, chargement du porte-film). Ce sont
  des scénarios de test, pas des mesures du matériel.
- **Chaque TIFF** écrit par un test est relu et vérifié après le test (fixture automatique :
  lecture complète, segments dans le fichier, géométrie, type) ; les tests vérifient en plus
  dimensions et profondeur effective attendues.
- `.github/workflows/ci.yml` (Ubuntu 22.04) : `tests` (Python 3.10, Qt offscreen),
  `driver` (construction du pilote, contrôle d'isolation, l'application trouve le préfixe),
  `deb` (paquet construit, installé, démarré en mode démo, désinstallé ; publié comme
  artefact de CI uniquement).

## 6. Validation matérielle

`scripts/hardware_validation.sh` → `filmscan/validation/hardware.py` ; mesures par
`filmscan/diag/tiffcheck.py` (`python -m filmscan.diag.tiffcheck fichier.tiff`). Procédure :
`docs/validation/PROCEDURE.md` ; hypothèse 12 bits : `docs/validation/HYPOTHESE-12BITS.md`.

## 7. Paquet Debian

`packaging/build_deb.sh` : tout sous `/opt/filmscanstudio` (code, venv créé avec le Python du
système cible, pilote compilé pour `/opt/filmscanstudio/prefix` puis mis en scène par
`DESTDIR`), lien `/usr/bin/filmscanstudio`, entrée de menu, icône, règle udev
`70-filmscanstudio-minolta.rules`. Aucune libsane hors de `/opt/filmscanstudio`. Taille :
environ 140 Mo compressé (PySide6 et OpenCV dominent).
