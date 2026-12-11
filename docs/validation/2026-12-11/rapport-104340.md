# Rapport de validation matérielle — 2026-12-11 10:43

Scanner : Minolta DiMAGE Scan Dual II (USB 0638:026a) · pilote : SANE avision 1.4.0 + patches 0001–0003 (préfixe isolé).
Généré automatiquement par `scripts/hardware_validation.sh`. Aucune valeur n'est saisie à la main : chaque verdict découle des mesures ci-dessous.

**Bilan : 10 PASS, 1 FAIL**, étapes demandées : a, c, d, e

## Résultats

| Étape | Test | Verdict | Mesures clés | Motifs |
|---|---|---|---|---|
| a | Détection (scanimage -L) | **PASS** | device=avision:libusb:001:007 |  |
| a | Lecture des options et du porte-film (--help) | **PASS** | porte_film=Film holder (35mm), cadres=6, dpi=[100, 2820] |  |
| c | 2820 dpi cadre 3 | **PASS** | dimensions=2664x3996x3, taille_annoncee=2664x3996, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[186, 190, 199], part_multiples_16=0.0614, saturation=0.00646, lignes_dupliquees=0, duree_s=82.5 |  |
| d | stabilité 1/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[251, 251, 250], part_multiples_16=0.0114, saturation=0.87396, lignes_dupliquees=0, duree_s=48.9 |  |
| d | stabilité 2/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[251, 250, 251], part_multiples_16=0.0114, saturation=0.87381, lignes_dupliquees=0, ecart_moyen_1er_scan=0.969, duree_s=40.9 |  |
| d | stabilité 3/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[250, 251, 250], part_multiples_16=0.0166, saturation=0.87893, lignes_dupliquees=0, ecart_moyen_1er_scan=0.953, duree_s=40.9 |  |
| d | stabilité 4/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[250, 251, 249], part_multiples_16=0.0116, saturation=0.87406, lignes_dupliquees=0, ecart_moyen_1er_scan=0.978, duree_s=40.9 |  |
| d | stabilité 5/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[251, 249, 248], part_multiples_16=0.0126, saturation=0.87493, lignes_dupliquees=0, ecart_moyen_1er_scan=0.976, duree_s=40.9 |  |
| d | stabilité 6/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[250, 250, 249], part_multiples_16=0.0123, saturation=0.87469, lignes_dupliquees=0, ecart_moyen_1er_scan=0.946, duree_s=40.8 |  |
| d | stabilité 7/7 (600 dpi, cadre 1) | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[249, 251, 250], part_multiples_16=0.0124, saturation=0.87484, lignes_dupliquees=0, ecart_moyen_1er_scan=0.921, duree_s=40.9 |  |
| e | 12bit Color, 600 dpi cadre 1 | **FAIL** | dimensions=564x850x3, taille_annoncee=564x850, 48 bits/pixel, bits_effectifs=12, niveaux_par_canal=[253, 253, 254], part_multiples_16=1.0, saturation=0.02425, lignes_dupliquees=0, duree_s=40.7 | profondeur effective ≤ 8 bits (bits utiles 12, log2(niveaux) 7.99) |

## Profondeur du mode « 12bit Color »

- conteneur : 16 bits ; bits utiles mesurés : 12
- niveaux distincts par canal (R/V/B) : [253, 253, 254] (log2 max = 7.99)
- part des valeurs multiples de 16 : 100.00%
- table gamma envoyée (journal SANE) : 4096 (table 4096)
- conclusion mesurée : 12 bits réels = **NON**

Voir docs/validation/HYPOTHESE-12BITS.md pour l'interprétation (table gamma).

## Détail des mesures

### a — Détection (scanimage -L) : PASS

```json
{
 "usb_sysfs": {
  "present": true,
  "node": "/dev/bus/usb/001/007",
  "rw_access": true
 },
 "device": "avision:libusb:001:007",
 "attente_s": 3
}
```

### a — Lecture des options et du porte-film (--help) : PASS

```json
{
 "asic": 3,
 "modes": [
  "Color",
  "12bit Color"
 ],
 "dpi": [
  100,
  2820
 ],
 "cadres": 6,
 "porte_film": "Film holder (35mm)",
 "cadres_annonces": 6,
 "firmware": "1.23",
 "fabricant": "MINOLTA",
 "exposition": [
  0,
  1000
 ],
 "multi_echantillonnage": true,
 "infrarouge": true
}
```

### c — 2820 dpi cadre 3 : PASS

```json
{
 "duree_s": 82.5,
 "fichier": "01_c_f3_2820dpi_Color.tiff",
 "taille_annoncee": "2664x3996, 24 bits/pixel",
 "octets_lus": 31936032,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "2665x3997",
 "dimensions": "2664x3996x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  186,
  190,
  199
 ],
 "log2_niveaux": 7.64,
 "part_multiples_16": 0.0614,
 "saturation": 0.00646,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 31936272
}
```

### d — stabilité 1/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 48.9,
 "fichier": "02_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  251,
  251,
  250
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0114,
 "saturation": 0.87396,
 "saturation_haute_par_canal": [
  0.8636,
  0.86352,
  0.86328
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### d — stabilité 2/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.9,
 "fichier": "03_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  251,
  250,
  251
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0114,
 "saturation": 0.87381,
 "saturation_haute_par_canal": [
  0.86351,
  0.86342,
  0.86305
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.969
}
```

### d — stabilité 3/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.9,
 "fichier": "04_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  250,
  251,
  250
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0166,
 "saturation": 0.87893,
 "saturation_haute_par_canal": [
  0.86352,
  0.86343,
  0.86305
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.953
}
```

### d — stabilité 4/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.9,
 "fichier": "05_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  250,
  251,
  249
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0116,
 "saturation": 0.87406,
 "saturation_haute_par_canal": [
  0.86357,
  0.86346,
  0.86308
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.978
}
```

### d — stabilité 5/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.9,
 "fichier": "06_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  251,
  249,
  248
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0126,
 "saturation": 0.87493,
 "saturation_haute_par_canal": [
  0.86346,
  0.86337,
  0.86303
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.976
}
```

### d — stabilité 6/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.8,
 "fichier": "07_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  250,
  250,
  249
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0123,
 "saturation": 0.87469,
 "saturation_haute_par_canal": [
  0.86351,
  0.86343,
  0.86304
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.946
}
```

### d — stabilité 7/7 (600 dpi, cadre 1) : PASS

```json
{
 "duree_s": 40.9,
 "fichier": "08_d_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  249,
  251,
  250
 ],
 "log2_niveaux": 7.97,
 "part_multiples_16": 0.0124,
 "saturation": 0.87484,
 "saturation_haute_par_canal": [
  0.8635,
  0.86344,
  0.86304
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440,
 "ecart_moyen_1er_scan": 0.921
}
```

### e — 12bit Color, 600 dpi cadre 1 : FAIL

```json
{
 "duree_s": 40.7,
 "fichier": "09_e_f1_600dpi_12bitColor.tiff",
 "taille_annoncee": "564x850, 48 bits/pixel",
 "octets_lus": 2876400,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 16,
 "bits_effectifs": 12,
 "niveaux_par_canal": [
  253,
  253,
  254
 ],
 "log2_niveaux": 7.99,
 "part_multiples_16": 1.0,
 "saturation": 0.02425,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 2876640,
 "douze_bits_reels": false
}
```

## Contexte

- pilote : origine « dépôt », complet = True (libsane-avision = True, avision.conf 0638:026a = True)
- réglages : pause 30 s entre scans, attente max 300 s, niveau de journal SANE_DEBUG_AVISION=5
- seuils : lignes dupliquées ≤ 0.5%, bloc final nul < 2%, image vide si > 98% de valeurs extrêmes, géométrie ± 1% + 4 px
- durée totale : 11.9 min
- images et journal détaillé (non publiés) : `validation-out/2026-12-11_104340`

Les images et journaux restent hors du dépôt public. Mettre à jour `filmscan/driver/validated.json` à la main d'après ce rapport (rien n'est validé automatiquement).
