# Rapport de validation matérielle — 2026-12-11 09:42

Scanner : Minolta DiMAGE Scan Dual II (USB 0638:026a) · pilote : SANE avision 1.4.0 + patches 0001–0003 (préfixe isolé).
Généré automatiquement par `scripts/hardware_validation.sh`. Aucune valeur n'est saisie à la main : chaque verdict découle des mesures ci-dessous.

**Bilan : 8 PASS, 1 FAIL**, étapes demandées : a, b, c, d, e

## ⚠ Série arrêtée

**Cause :** erreur scanner pendant « 2820 dpi cadre 3 » (IO_ERROR)

**Intervention physique nécessaire :** Éteindre le scanner (interrupteur), attendre 10 secondes, le rallumer, attendre la fin du chargement du porte-film (le moteur s'arrête, environ 1 minute). Si l'erreur persiste : éteindre, retirer le porte-film, le réinsérer jusqu'à la butée, refermer le volet, rallumer.

Après l'intervention, reprendre avec : `scripts/hardware_validation.sh --from c`

## Résultats

| Étape | Test | Verdict | Mesures clés | Motifs |
|---|---|---|---|---|
| a | Détection (scanimage -L) | **PASS** | device=avision:libusb:001:006 |  |
| a | Lecture des options et du porte-film (--help) | **PASS** | porte_film=Film holder (35mm), cadres=6, dpi=[100, 2820] |  |
| b | 600 dpi cadre 1 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[189, 200, 177], part_multiples_16=0.0886, saturation=0.02223, lignes_dupliquees=0, duree_s=40.5 |  |
| b | 600 dpi cadre 2 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[122, 130, 121], part_multiples_16=0.1497, saturation=0.13206, lignes_dupliquees=0, duree_s=43.5 |  |
| b | 600 dpi cadre 3 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[123, 134, 124], part_multiples_16=0.0413, saturation=0.00517, lignes_dupliquees=0, duree_s=43.3 |  |
| b | 600 dpi cadre 4 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[116, 124, 116], part_multiples_16=0.0667, saturation=0.00413, lignes_dupliquees=0, duree_s=43.5 |  |
| b | 600 dpi cadre 5 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[127, 137, 127], part_multiples_16=0.045, saturation=0.00539, lignes_dupliquees=0, duree_s=43.5 |  |
| b | 600 dpi cadre 6 | **PASS** | dimensions=564x850x3, taille_annoncee=564x850, 24 bits/pixel, bits_effectifs=8, niveaux_par_canal=[127, 137, 127], part_multiples_16=0.0456, saturation=0.00487, lignes_dupliquees=0, duree_s=43.4 |  |
| c | 2820 dpi cadre 3 | **FAIL** | duree_s=63.0 | scanimage code 9 : IO_ERROR — scanimage: sane_read: Error during device I/O |
| d | Stabilité : 7 numérisations consécutives à 600 dpi | NON EXÉCUTÉ | — | série arrêtée avant cette étape |
| e | Mode « 12bit Color » : profondeur effective | NON EXÉCUTÉ | — | série arrêtée avant cette étape |

## Détail des mesures

### a — Détection (scanimage -L) : PASS

```json
{
 "usb_sysfs": {
  "present": true,
  "node": "/dev/bus/usb/001/006",
  "rw_access": true
 },
 "device": "avision:libusb:001:006",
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

### b — 600 dpi cadre 1 : PASS

```json
{
 "duree_s": 40.5,
 "fichier": "01_b_f1_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  189,
  200,
  177
 ],
 "log2_niveaux": 7.64,
 "part_multiples_16": 0.0886,
 "saturation": 0.02223,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### b — 600 dpi cadre 2 : PASS

```json
{
 "duree_s": 43.5,
 "fichier": "02_b_f2_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  122,
  130,
  121
 ],
 "log2_niveaux": 7.02,
 "part_multiples_16": 0.1497,
 "saturation": 0.13206,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### b — 600 dpi cadre 3 : PASS

```json
{
 "duree_s": 43.3,
 "fichier": "03_b_f3_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  123,
  134,
  124
 ],
 "log2_niveaux": 7.07,
 "part_multiples_16": 0.0413,
 "saturation": 0.00517,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### b — 600 dpi cadre 4 : PASS

```json
{
 "duree_s": 43.5,
 "fichier": "04_b_f4_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  116,
  124,
  116
 ],
 "log2_niveaux": 6.95,
 "part_multiples_16": 0.0667,
 "saturation": 0.00413,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### b — 600 dpi cadre 5 : PASS

```json
{
 "duree_s": 43.5,
 "fichier": "05_b_f5_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  127,
  137,
  127
 ],
 "log2_niveaux": 7.1,
 "part_multiples_16": 0.045,
 "saturation": 0.00539,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### b — 600 dpi cadre 6 : PASS

```json
{
 "duree_s": 43.4,
 "fichier": "06_b_f6_600dpi_Color.tiff",
 "taille_annoncee": "564x850, 24 bits/pixel",
 "octets_lus": 1438200,
 "table_gamma_octets": "4096 (table 4096)",
 "taille_nominale": "567x850",
 "dimensions": "564x850x3",
 "conteneur_bits": 8,
 "bits_effectifs": 8,
 "niveaux_par_canal": [
  127,
  137,
  127
 ],
 "log2_niveaux": 7.1,
 "part_multiples_16": 0.0456,
 "saturation": 0.00487,
 "saturation_haute_par_canal": [
  0.0,
  0.0,
  0.0
 ],
 "lignes_nulles": 0,
 "lignes_constantes": 0,
 "lignes_dupliquees": 0,
 "bloc_final_nul": 0,
 "taille_octets": 1438440
}
```

### c — 2820 dpi cadre 3 : FAIL

```json
{
 "duree_s": 63.0,
 "fichier": "07_c_f3_2820dpi_Color.tiff",
 "octets_recus": 64176
}
```

## Contexte

- pilote : origine « dépôt », complet = True (libsane-avision = True, avision.conf 0638:026a = True)
- réglages : pause 30 s entre scans, attente max 300 s, niveau de journal SANE_DEBUG_AVISION=5
- seuils : lignes dupliquées ≤ 0.5%, bloc final nul < 2%, image vide si > 98% de valeurs extrêmes, géométrie ± 1% + 4 px
- durée totale : 9.2 min
- images et journal détaillé (non publiés) : `validation-out/2026-12-11_094211`

Les images et journaux restent hors du dépôt public. Mettre à jour `filmscan/driver/validated.json` à la main d'après ce rapport (rien n'est validé automatiquement).
