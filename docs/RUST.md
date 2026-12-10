# Branche `rust-core` : accélérations Rust mesurées (optionnelles)

Branche expérimentale, **non destinée à être fusionnée dans `main`** sans décision explicite.
L'application reste une application Python/Qt : le module Rust `filmscan_rs` (PyO3, rayon)
n'accélère que quelques fonctions du moteur, avec **repli Python automatique** s'il n'est pas
compilé, et `FSS_NO_RUST=1` pour forcer NumPy.

## 1. Méthode

- `bench/bench_core.py` : image synthétique **16 bits 2664 × 3996 × 3** (cadre 24 × 36 mm à
  2820 dpi : négatif couleur avec masque orange, grain, bords opaques), chaque étape du
  moteur mesurée isolément ; temps **médian de 5 exécutions** ; pic de mémoire des allocations
  Python/NumPy (`tracemalloc`).
- Machine de mesure : conteneur cloud, 4 processeurs virtuels Intel Xeon 2,1 GHz, Python 3.10,
  NumPy 2.2.6, Rust 1.97 (`--release`, LTO). Les valeurs absolues dépendent de la machine ;
  les rapports Python/Rust sont l'information utile.
- Résultats bruts : `bench/results/python.json`, `bench/results/rust.json`.

## 2. Mesure du moteur Python (avant toute modification)

| Étape | Python (s) | Pic mémoire (Mo) |
|---|---:|---:|
| lecture TIFF 16 bits | 0,070 | 69 |
| estimation de la profondeur effective | 0,043 | 8 |
| conversion en float32 | 0,078 | 244 |
| aperçu réduit (1600 px) | 0,017 | 20 |
| détection du cadre | 0,052 | 124 |
| détection du type de film | 0,094 | 123 |
| inversion « densité » | 0,843 | 499 |
| inversion « niveaux » | 0,381 | 244 |
| inversion « rapport » | 0,590 | 377 |
| développement neutre | 0,153 | 244 |
| **développement typique** (exposition, contraste, ombres/HL, saturation, vibrance, courbe) | **4,335** | **894** |
| développement avec netteté | 0,287 | 487 |
| histogramme | 0,038 | 10 |
| pourcentage d'écrêtage | 0,306 | 51 |
| quantification 16 bits | 0,126 | 366 |
| **rendu complet pleine résolution** | **5,324** | **946** |
| rendu d'aperçu | 0,798 | 244 |

Le développement typique domine : à lui seul, l'application d'une courbe (`np.interp` en
float64 sur 32 millions de valeurs) coûtait 2,6 s ; chaque réglage NumPy fait une ou
plusieurs passes complètes avec tableaux temporaires de 128 Mo.

## 3. Ce qui a été porté, et pourquoi

Seules les fonctions où la mesure montrait un coût notable **et** un calcul pixel à pixel
(sans dépendance spatiale) :

| Fonction Rust | Remplace | Raison |
|---|---|---|
| `apply_lut` | `develop.apply_lut` (`np.interp`) | 2,6 s par courbe |
| `develop_tone` | étapes 1–4 de `develop()` en une passe | ~0,2–0,5 s par réglage, temporaires |
| `develop_color` | écrêtage, courbes L/R/V/B, saturation/vibrance en une passe | saturation 0,9 s |
| `invert_power` | cœur des méthodes « densité » et « rapport » | 0,6–0,8 s, 500 Mo de pic |

**Non portés**, car la mesure ne justifie rien (déjà rapides, ou dominés par OpenCV/tifffile) :
lecture/écriture TIFF, conversion float32, aperçu, détection du cadre et du type, méthode
« niveaux », histogrammes, quantification, flous de netteté/clarté (OpenCV, inchangés).

## 4. Résultats (même machine, médiane de 5)

| Étape | Python (s) | Rust (s) | Gain | Pic Python (Mo) | Pic Rust (Mo) |
|---|---:|---:|---:|---:|---:|
| inversion « densité » | 0,843 | 0,508 | 1,7× | 499 | 133 |
| inversion « rapport » | 0,590 | 0,337 | 1,8× | 377 | 133 |
| développement neutre | 0,153 | 0,098 | 1,6× | 244 | 122 |
| **développement typique** | **4,335** | **0,497** | **8,7×** | **894** | **122** |
| développement avec netteté | 0,287 | 0,273 | 1,1× | 487 | 366 |
| **rendu complet pleine résolution** | **5,324** | **0,949** | **5,6×** | **946** | **227** |
| rendu d'aperçu (1600 px) | 0,798 | 0,213 | 3,7× | 244 | 244 |
| autres étapes (non portées) | — | — | 0,9–1,1× (bruit de mesure) | identique | identique |

Le calcul du rendu pleine résolution d'une numérisation 2820 dpi passe de 5,3 s à 0,95 s et
son pic de mémoire de ~950 Mo à ~230 Mo (l'écriture du fichier TIFF n'est pas comptée).

## 5. Validation contre Python (tolérance documentée)

`tests/test_accel.py` compare Rust et NumPy (référence, `FSS_NO_RUST=1`) sur des images
contenant des valeurs hors de [0, 1], couleur et N&B, vues non contiguës, verrouillage par
pellicule, pipette, 150 combinaisons aléatoires de réglages, rendu complet :

- **tolérance : |Rust − Python| ≤ 5 × 10⁻⁶** (float32, échelle [0, 1]) **et au plus 1 niveau**
  d'écart après quantification 16 bits ;
- mesuré : `apply_lut` et « niveaux » **identiques bit à bit** ; développement ≤ 1,3 × 10⁻⁶ ;
  « densité » ≤ 3,6 × 10⁻⁷ ; « rapport » ≤ 6 × 10⁻⁸ ; jamais plus d'1 niveau sur 65 535.

Origine des écarts : `powf` et produit scalaire de luminance évalués dans un ordre légèrement
différent (fusion des passes) ; l'ordre des opérations float32 de Python est sinon répliqué.

La suite complète (79 tests) passe avec Rust actif **et** avec `FSS_NO_RUST=1`.

## 6. Construire et utiliser

```bash
pip install maturin
```

```bash
cd rust && maturin develop --release
```

```bash
python -c "from filmscan.core import accel; print(accel.status())"
```

Sans cette étape, rien ne change : `accel.status()` indique « Python (module Rust absent) ».
Le paquet `.deb` de `main` n'inclut pas le module.

## 7. Limites

- Gain mesuré sur 4 cœurs : `rayon` répartit les pixels ; sur 2 cœurs le gain sera moindre.
- Le flou (netteté, clarté, grain) reste dans OpenCV : le rendu avec netteté ne gagne presque
  rien (1,1×).
- Le module dépend de l'ABI stable Python ≥ 3.10 (`abi3-py310`) ; une roue doit être construite
  par plateforme.
