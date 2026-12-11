# Rapport de validation matérielle — 2026-12-10 20:48

Scanner : Minolta DiMAGE Scan Dual II (USB 0638:026a) · pilote : SANE avision 1.4.0 + patches 0001–0003 (préfixe isolé).
Généré automatiquement par `scripts/hardware_validation.sh`. Aucune valeur n'est saisie à la main : chaque verdict découle des mesures ci-dessous.

**Bilan : 1 PASS, 1 FAIL**, étapes demandées : a, b, c, d, e

## ⚠ Série arrêtée

**Cause :** lecture des options impossible (UNKNOWN)

**Intervention physique nécessaire :** Éteindre le scanner (interrupteur), attendre 10 secondes, le rallumer, attendre la fin du chargement du porte-film (le moteur s'arrête, environ 1 minute). Si l'erreur persiste : éteindre, retirer le porte-film, le réinsérer jusqu'à la butée, refermer le volet, rallumer.

Après l'intervention, reprendre avec : `scripts/hardware_validation.sh --from a`

## Résultats

| Étape | Test | Verdict | Mesures clés | Motifs |
|---|---|---|---|---|
| a | Détection (scanimage -L) | **PASS** | device=avision:libusb:001:015 |  |
| a | Lecture des options et du porte-film (--help) | **FAIL** |  | UNKNOWN : [20:49:17.343641] [avision] sane_close: | [20:49:17.343717] [avision] sane_exit: |
| b | Numérisation 600 dpi, cadres 1 à 6 | NON EXÉCUTÉ | — | série arrêtée avant cette étape |
| c | Numérisation 2820 dpi, cadre 3 | NON EXÉCUTÉ | — | série arrêtée avant cette étape |
| d | Stabilité : 7 numérisations consécutives à 600 dpi | NON EXÉCUTÉ | — | série arrêtée avant cette étape |
| e | Mode « 12bit Color » : profondeur effective | NON EXÉCUTÉ | — | série arrêtée avant cette étape |

## Détail des mesures

### a — Détection (scanimage -L) : PASS

```json
{
 "usb_sysfs": {
  "present": true,
  "node": "/dev/bus/usb/001/015",
  "rw_access": true
 },
 "device": "avision:libusb:001:015",
 "attente_s": 3
}
```

### a — Lecture des options et du porte-film (--help) : FAIL

```json
{}
```

## Contexte

- pilote : origine « dépôt », complet = True (libsane-avision = True, avision.conf 0638:026a = True)
- réglages : pause 30 s entre scans, attente max 300 s, niveau de journal SANE_DEBUG_AVISION=5
- seuils : lignes dupliquées ≤ 0.5%, bloc final nul < 2%, image vide si > 98% de valeurs extrêmes, géométrie ± 1% + 4 px
- durée totale : 0.5 min
- images et journal détaillé (non publiés) : `validation-out/2026-12-10_204849`

Les images et journaux restent hors du dépôt public. Mettre à jour `filmscan/driver/validated.json` à la main d'après ce rapport (rien n'est validé automatiquement).
