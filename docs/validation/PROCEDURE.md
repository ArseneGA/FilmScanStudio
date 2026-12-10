# Procédure de validation matérielle — Minolta DiMAGE Scan Dual II

Cette procédure est la seule partie qui demande le scanner. Tout le reste (pilote, tests,
rapport) est automatisé. Comptez **30 à 60 minutes** de série sans surveillance (estimation :
la durée réelle d'une numérisation à 2820 dpi n'a jamais été mesurée).

## 1. Une seule fois : accès USB sans droits administrateur

Sans cette règle, seul root peut parler au scanner :

```bash
sudo cp packaging/70-minolta-scandual2.rules /etc/udev/rules.d/
```

```bash
sudo udevadm control --reload && sudo udevadm trigger
```

(Inutile si le paquet `.deb` est installé : il pose la même règle.)

Le pilote SANE isolé est construit automatiquement s'il manque ou s'il est incomplet (environ
1 minute, accès Internet nécessaire, rien n'est écrit hors du dépôt ; un ancien `prefix/`
incomplet est déplacé en `prefix.ancien-<date>`, jamais effacé). Outils nécessaires, une fois :

```bash
sudo apt install build-essential autoconf automake libtool autopoint gettext pkg-config libusb-1.0-0-dev python3-venv
```

Pour le construire à l'avance : `scripts/build_driver.sh`.

## 2. Préparation physique (dans cet ordre)

1. **Fermez FilmScan Studio** et tout autre logiciel de numérisation (Simple Scan, XSane…).
   Deux accès simultanés au scanner sont interdits ; le script refuse de démarrer sinon.
2. Scanner **éteint**. Branchez le câble USB **directement** sur l'ordinateur (pas de
   concentrateur USB).
3. Préparez une bande de **6 vues** 35 mm dans le porte-film. Idéalement des vues variées ; pour
   la mesure 12 bits (étape e), le **cadre 1** devrait contenir des dégradés doux (ciel, mur).
4. **Allumez** le scanner et attendez la fin de son initialisation (plus aucun bruit).
5. Insérez le porte-film **jusqu'à la butée**, dans le sens prévu par le manuel du scanner,
   puis **refermez le volet avant**.
6. **Attendez que le moteur s'arrête** : le scanner charge le porte-film pendant environ une
   minute et ne répond à rien pendant ce temps. (Le script sait attendre, mais partir d'un
   scanner au repos évite une fausse alerte.)

## 3. Lancer la série (une commande)

```bash
scripts/hardware_validation.sh
```

Ne touchez plus au scanner jusqu'au message final. Le script :

| Étape | Contenu |
|---|---|
| a | détection (`scanimage -L`), lecture des options (cadres 1..6, résolutions, état du porte-film) |
| b | 600 dpi : cadre 1, puis cadres 2 à 6 — un processus `scanimage` par cadre |
| c | 2820 dpi, cadre 3 |
| d | stabilité : 7 numérisations consécutives à 600 dpi (cadre 1) |
| e | mode « 12bit Color » à 600 dpi (cadre 1) : mesure de la profondeur effective |

Règles appliquées automatiquement (apprises sur ce scanner) :

- attente jusqu'à **300 s** quand le scanner est muet (chargement du porte-film, retour du
  chariot après un scan) ; interrogation toutes les 10 s ;
- **30 s de pause** entre deux numérisations ;
- un seul processus `scanimage` à la fois (verrou partagé avec FilmScan Studio) ;
- **à la première erreur d'E/S, la série s'arrête** : insister bloque le scanner. Le rapport
  indique alors l'intervention physique à faire et la commande de reprise.

Options utiles : `--from c` (reprendre à l'étape c), `--only a,e` (étapes choisies ; a est
toujours exécutée), `--yes` (pas de compte à rebours). Ctrl+C annule proprement le scan en cours.

## 4. Si la série s'arrête

Le rapport contient une section **« Série arrêtée »** avec la cause et l'intervention :

- **erreur d'E/S / numérisation bloquée / scanner muet** : éteindre le scanner, attendre 10 s,
  rallumer, attendre la fin du chargement du porte-film (~1 min). Si cela recommence :
  éteindre, retirer le porte-film, le réinsérer jusqu'à la butée, refermer le volet, rallumer ;
- **volet ouvert / porte-film absent** : refermer le volet, réinsérer le porte-film jusqu'à la
  butée, attendre le chargement ;
- **scanner non détecté** : alimentation, câble USB, règle udev (§ 1).

Puis relancer avec la commande indiquée, par exemple `scripts/hardware_validation.sh --from c`.
Un nouveau rapport est écrit (`rapport-HHMMSS.md` s'il en existe déjà un ce jour-là).

## 5. Lire le rapport

`docs/validation/<date>/rapport.md` (et `rapport.json`, mêmes données). Il ne contient ni
chemin personnel, ni nom d'utilisateur, ni nom de machine : il peut être publié. Les images et
le journal détaillé (sortie complète de `SANE_DEBUG_AVISION=5`) restent dans
`validation-out/<date_heure>/`, ignoré par git — **ne les publiez pas**.

Pour chaque test : **PASS** ou **FAIL**, jamais PASS sans mesure. Une numérisation est PASS si :

- `scanimage` s'est terminé sans erreur et le fichier TIFF se relit entièrement (segments de
  données dans le fichier) ;
- les dimensions sont **exactement** celles annoncées par le pilote (`scanimage -v`), et à
  1 % + 4 px de la taille nominale (24 × 36 mm × dpi / 25,4) ;
- le nombre d'octets lus par `scanimage` est celui attendu ;
- moins de 0,5 % de lignes dupliquées (ligne non uniforme identique à la précédente) ;
- pas de bloc de lignes nulles en fin d'image (≥ 2 % : transfert interrompu) ;
- moins de 98 % de valeurs à 0 ou au maximum (sinon image vide ou saturée).

Colonnes à regarder :

- `dimensions` / `taille_annoncee` : géométrie réelle ;
- `bits_effectifs` : bits réellement porteurs d'information (multiples communs des valeurs) ;
- `niveaux_par_canal` : nombre de valeurs distinctes par canal ; plus de 256 ⇒ plus que 8 bits ;
- `part_multiples_16` : en mode 12 bits, le pilote multiplie les données par 16 ; 100 % est
  attendu ;
- `saturation` : part des valeurs à 0 ou au maximum (écrêtage) ;
- `ecart_moyen_1er_scan` (étape d) : répétabilité, pour information seulement ;
- `table_gamma_octets` : taille de la table gamma envoyée (voir `HYPOTHESE-12BITS.md`).

L'étape e conclut « 12 bits réels = OUI/NON » d'après les mesures.

## 6. Après la série

Rien n'est validé automatiquement. Reportez à la main les résultats dans
`filmscan/driver/validated.json` (ce fichier pilote les badges « validé / non validé » de
l'interface), en citant le rapport. Exemple pour une réussite à 2820 dpi :

```json
"scan_2820dpi": {"status": "validated", "note": "rapport docs/validation/2027-01-15/rapport.md, 2664x3996"}
```
