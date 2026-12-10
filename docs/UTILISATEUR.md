# FilmScan Studio — guide de l'utilisateur

FilmScan Studio numérise des négatifs et diapositives 35 mm avec un **Minolta DiMAGE Scan
Dual II** et les développe numériquement (conversion du négatif, réglages, export). Il
fonctionne aussi sans scanner, pour développer des fichiers TIFF, PNG ou JPEG existants.

> **État du matériel.** Seules quelques fonctions du scanner ont été vérifiées sur l'appareil
> réel (voir § 8). L'interface affiche un badge « ✔ Validé » ou « ⚠ Non validé » à côté de
> chaque réglage de numérisation. Une fonction non validée peut échouer ou produire une image
> incorrecte.

## 1. Installation

**Paquet Debian/Ubuntu 22.04** (artefact de la CI, onglet *Actions* du dépôt) :

```bash
sudo apt install ./filmscanstudio_0.1.0_amd64.deb
```

Tout est installé dans `/opt/filmscanstudio` (application, Python isolé, pilote SANE corrigé).
Le SANE du système n'est ni utilisé ni modifié. Le paquet ajoute la règle udev qui donne accès
au scanner sans droits administrateur.

**Depuis le dépôt** (sans droits administrateur) :

```bash
scripts/build_driver.sh
```

```bash
packaging/install.sh
```

Le premier construit le pilote SANE isolé dans `prefix/` (environ 1 minute, accès Internet),
le second installe l'application dans `~/.local/share/filmscanstudio/app` avec un lanceur dans
le menu. Pour l'accès USB, installez une fois la règle udev :

```bash
sudo cp packaging/70-minolta-scandual2.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
```

**Essai sans scanner** : `filmscanstudio --demo` (scanner simulé et images synthétiques,
clairement signalés « DÉMO »).

## 2. Brancher et préparer le scanner

1. Branchez le scanner **directement** sur l'ordinateur (sans concentrateur USB) et allumez-le.
2. Insérez le porte-film **jusqu'à la butée** et **refermez le volet**.
3. **Attendez la fin du chargement** (environ une minute) : pendant que le moteur charge le
   porte-film, le scanner ne répond à rien. C'est normal.
4. Dans FilmScan Studio, module **Numérisation** : l'état passe à « ● Prêt » et indique le
   porte-film et le nombre de cadres détectés. La détection est automatique ; le bouton
   **Détecter** la relance.

Un seul logiciel à la fois peut utiliser le scanner : fermez les autres logiciels de
numérisation.

## 3. Numériser

Module **Numérisation** (Ctrl+1) :

- **Cadres** : cochez les vues 1 à 6 du porte-film (« Tout sélectionner » pour la bande) ;
- **Résolution** : 300 à 2820 dpi. **600 dpi est la seule résolution validée** ;
- **Mode** : « Color » (8 bits, validé) ou « 12bit Color » (non validé : la profondeur réelle
  est mesurée et affichée après la numérisation) ;
- **Exposition matérielle**, **multi-échantillonnage** : non validés ;
- **Pellicule** : dossier de destination dans la bibliothèque ;
- **Aperçu** (300 dpi, non enregistré) ou **Numériser**.

Les cadres sont numérisés l'un après l'autre (un processus par cadre). Après chaque vue, la
barre d'état indique les dimensions, la profondeur du fichier (« conteneur ») et la profondeur
**réellement utile**, mesurée sur l'image. Le fichier brut est rangé dans `RAW/` en lecture
seule : il n'est jamais modifié.

**Annuler** arrête proprement la numérisation en cours et vide la file d'attente.

### Messages et que faire

| Message | Que faire |
|---|---|
| Volet ouvert ou porte-film absent | Refermer le volet, réinsérer le porte-film jusqu'à la butée, attendre le chargement |
| Aucun porte-film détecté | Insérer le porte-film, attendre ~1 min, cliquer Détecter (la numérisation est bloquée d'ici là) |
| Le scanner ne répond pas (délai dépassé) | Après un scan, il peut rester muet plusieurs minutes : patienter puis Détecter ; sinon l'éteindre et le rallumer |
| Erreur de communication USB | **Éteindre** le scanner, attendre 10 s, le rallumer, attendre le chargement, puis **Détecter**. L'application ne réessaie pas seule : insister bloque le scanner |
| Pilote SANE isolé introuvable | Lancer `scripts/build_driver.sh` (ou indiquer le dossier : voir § 7) |

Le **Journal de diagnostic** (module Numérisation) montre les échanges avec le pilote ; il est
aussi enregistré dans `~/.local/share/filmscanstudio/logs/scanner.log`.

## 4. Développer

Module **Développement** (Ctrl+2). Tous les réglages sont **non destructifs** : ils sont
enregistrés automatiquement (une demi-seconde après chaque modification) et l'original reste
intact. Le traitement se fait en virgule flottante 32 bits.

- **Conversion** : type de film (automatique, négatif N&B, négatif couleur, diapositive, image
  positive), méthode (densité, niveaux par canal, rapport simple — **Comparer les méthodes**
  les montre côte à côte), **pipette base du film** (cliquez sur une zone non exposée du film :
  retire le masque orange), écrêtage et points noir/blanc, neutralisation des ombres et hautes
  lumières, **Verrouiller pour la pellicule** (mêmes points noir/blanc pour toute la bande) ;
- **Tonalité** : exposition, luminosité, contraste, hautes lumières, ombres, blancs, noirs,
  gamma ; **Couleur** : température, teinte, saturation, vibrance ; **Courbes** L, R, V, B ;
- **Mélangeur N&B**, **Détail** (netteté, clarté, réduction du bruit et du grain — désactivés
  par défaut pour préserver le grain) ;
- **Géométrie** : rotations, miroirs, redressement, **recadrage** (C) avec ratios 3:2, 1:1…
  ; le cadre du film est détecté automatiquement (bords opaques écartés).

Affichage : avant/après (Y), négatif (\\), côte à côte, zones écrêtées (J), ajuster (F),
100 % (Z), photo suivante/précédente (← →), plein écran (F11), masquer les panneaux (Tab).

**Préréglages** (Fomapan, Ilford HP5/FP4, Kodak Tri-X, T-Max, Portra, Gold, Ektar, Vision3…)
: ce sont des **points de départ**, pas des simulations calibrées. Copier/coller les réglages
(Ctrl+Shift+C / Ctrl+Shift+V), appliquer à la sélection, synchroniser la pellicule.

Annuler / rétablir : Ctrl+Z / Ctrl+Y (100 niveaux).

## 5. Bibliothèque

Module **Bibliothèque** (Ctrl+3) : projets et pellicules (appareil, objectif, film, ISO,
révélateur, dilution, temps, notes), grille ou bande de négatifs, recherche, tri, notes 0–5
(touches 0 à 5), favoris (P). **Importer…** (Ctrl+O) ou glisser-déposer des fichiers : ils
sont **copiés** dans `RAW/`, l'original n'est jamais touché.

Chaque pellicule est un dossier lisible sans le logiciel :
`~/FilmScanStudio-Pellicules/<pellicule>/{RAW, POSITIFS, EXPORTS, METADONNEES}` ; les réglages
de chaque vue sont aussi écrits en JSON dans `METADONNEES/`.

Retirer une pellicule de la bibliothèque **conserve** ses fichiers, sauf choix explicite.

## 6. Exporter

Module **Export** (Ctrl+4) : TIFF 16 ou 8 bits (compression sans perte), PNG 16 ou 8 bits,
JPEG ; positif, négatif brut ou les deux ; taille (côté long), profil sRGB, métadonnées et
fichier `.json` des réglages ; modèle de nommage (`{roll} {n} {name} {frame} {date}`) ;
photos sélectionnées ou pellicule entière ; **planche-contact**.

- **Annuler l'export** : la photo en cours se termine (jamais de fichier tronqué), les
  suivantes ne sont pas exportées. Fermer la fenêtre pendant un export fait de même.
- Aucun fichier n'est jamais écrasé (suffixe `_1`, `_2`…).
- Un TIFF 16 bits n'ajoute pas d'information : la profondeur réelle de l'acquisition est
  inscrite dans les métadonnées. Un négatif brut 8 bits est exporté en 8 bits.

## 7. Où sont les choses

| Quoi | Où |
|---|---|
| Pellicules (images, exports) | `~/FilmScanStudio-Pellicules/` (ou `--library DOSSIER`) |
| Base de données, journaux | `~/.local/share/filmscanstudio/` |
| Vignettes (cache, supprimable) | `~/.cache/filmscanstudio/` |
| Pilote SANE isolé | `FSS_PREFIX`, sinon `~/.config/filmscanstudio/driver.conf` (ligne `prefix=/chemin`), sinon `<application>/prefix`, `~/.local/opt/filmscanstudio-sane`, `/opt/filmscanstudio/prefix` |

Après une **fermeture inattendue** (plantage, coupure), l'application le signale au
redémarrage et rouvre la dernière photo avec ses derniers réglages enregistrés.

Langue : sélecteur en haut à droite (français / anglais).

## 8. Fonctions matérielles : ce qui est validé, ce qui ne l'est pas

Validé sur le scanner réel (`filmscan/driver/validated.json`) :

- détection du scanner, lecture des options, détection du porte-film 35 mm (6 cadres) ;
- numérisation **couleur 8 bits à 600 dpi, cadres 1 à 6** (TIFF 564 × 850 intègres).

**Non validé** (peut échouer ou être incorrect) :

- **12 bits réels** : le mode « 12bit Color » est proposé par le pilote mais n'a jamais été
  testé ; la profondeur effective n'est pas connue (voir `docs/validation/HYPOTHESE-12BITS.md`) ;
- **2820 dpi** : **échec constaté** (erreur d'E/S USB, fichier vide, cadre 3) ; les autres
  résolutions que 600 dpi ne sont pas testées ;
- **exposition matérielle** ;
- **multi-échantillonnage** ;
- **infrarouge** (option du pilote non exposée dans l'interface) ;
- **éjection du porte-film** : non implémentée (aucune commande documentée ; aucune commande
  USB non documentée n'est envoyée). Retirez le porte-film à la main, scanner au repos (moteur arrêté).

Pour faire avancer cette liste : `docs/validation/PROCEDURE.md` (une commande, rapport
automatique).
