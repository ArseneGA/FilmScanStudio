# FilmScan Studio

Logiciel libre (MIT) de numérisation et de développement de photographies argentiques pour
Linux, pilotant le **Minolta DiMAGE Scan Dual II** (USB 0638:026a) via un pilote SANE avision
1.4.0 corrigé, installé de façon **isolée** (le SANE du système n'est jamais utilisé).

- Guide de l'utilisateur : [docs/UTILISATEUR.md](docs/UTILISATEUR.md)
- Architecture, pilote, tests, paquet : [docs/TECHNIQUE.md](docs/TECHNIQUE.md)
- Validation sur le scanner : [docs/validation/PROCEDURE.md](docs/validation/PROCEDURE.md)

```bash
scripts/build_driver.sh                      # pilote SANE isolé dans ./prefix
```

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt pytest
```

```bash
QT_QPA_PLATFORM=offscreen venv/bin/python -m pytest -q tests
```

```bash
venv/bin/python -m filmscan --demo           # essai sans scanner
```

```bash
scripts/hardware_validation.sh               # tests matériels : une commande, rapport automatique
```

Fonctions matérielles **non validées** à ce jour : 12 bits réels, 2820 dpi (échec constaté),
exposition matérielle, multi-échantillonnage, infrarouge, éjection (non implémentée).
