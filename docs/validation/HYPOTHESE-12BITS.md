# Hypothèse : la table gamma du Scan Dual II serait 2048 entrées de 16 bits

**Statut : proposition documentée, NON implémentée, NON testée.** Rien dans le dépôt n'envoie
une table différente de celle du pilote actuel. Toute expérience ci-dessous doit être validée
avec l'utilisateur avant d'être tentée sur le matériel, et ne doit jamais devenir le
comportement par défaut.

## 1. Ce qui est établi (lecture du code, pas du matériel)

Source : SANE backends 1.4.0, `backend/avision.c`, après les patches 0001 à 0003.

- Le Scan Dual II (`MINOLTA FS-V1`, 0638:026a) est déclaré avec `AV_12_BIT_MODE` : le pilote
  propose le mode « 12bit Color » (`bpc = 12` dans la fenêtre de numérisation).
- En lecture 12 bits, chaque échantillon est lu en 16 bits petit-boutiste puis **multiplié
  par 16** (`scale = 1 << 4`) : on attend donc 100 % de valeurs multiples de 16, et jusqu'à
  4096 niveaux par canal si les données sont réellement sur 12 bits.
- `send_gamma()` envoie, avant chaque numérisation, une table par couleur
  (commande SEND, code de type 0x81). Pour un ASIC `AV_ASIC_C2`, le pilote d'origine envoie
  512 octets ; le patch 0002 (« research 009 ») envoie pour ce seul scanner **4096 octets** :
  256 valeurs de base interpolées sur 16 octets chacune, **chaque octet étant une valeur
  8 bits** (0..255).
- Le pilote connaît un autre format : `AV_GAMMA_UINT16` (Kodak i1120), où la table est un
  tableau d'entrées **16 bits** (`(uint16_t)v << 8`). Les ASIC Cx/C1 utilisent aussi un
  transfert de 4096 octets pour une table de 2048 valeurs.
- Le journal `SANE_DEBUG_AVISION ≥ 3` affiche l'ASIC (`attach: [91] ASIC: n`, C2 = 3) et la
  taille envoyée (`send_gamma: table_raw_size: …`). Le script de validation relève ces deux
  valeurs (`asic`, `table_gamma_octets`) : on saura si la condition du patch 0002 s'applique
  réellement au scanner.

## 2. L'hypothèse

Les 4096 octets attendus par le scanner seraient **2048 entrées de 16 bits**, et non 4096
entrées de 8 bits. Conséquences si elle est vraie :

- aujourd'hui, le scanner lit chaque paire d'octets voisins (presque égaux après interpolation)
  comme une valeur 16 bits ≈ v × 257 : la courbe tonale reste à peu près correcte, mais la
  sortie ne peut prendre qu'**environ 256 valeurs** — le mode « 12 bits » serait en réalité
  limité à 8 bits utiles ;
- si l'hypothèse est fausse (entrées 8 bits), la sortie est **aussi** limitée à 256 valeurs
  (une table 8 bits ne peut pas produire plus).

Donc **la mesure de l'étape e ne suffit pas à trancher** entre les deux formats ; elle dit
seulement si la table limite la profondeur :

| Mesure étape e (niveaux par canal) | Lecture |
|---|---|
| > 256 niveaux, bits effectifs ≥ 12 | la table ne limite pas : hypothèse sans objet pour la profondeur |
| ≤ 256 niveaux | la table (8 bits, ou 16 bits mal remplie) limite la sortie : expérience utile |

## 3. Expérience préalable sans nouvelle commande (proposition)

Le backend avision accepte l'option **documentée** `option disable-gamma-table` dans
`avision.conf` : la commande de table gamma n'est plus envoyée, le scanner utilise sa table
interne. Aucune commande nouvelle n'est émise (une commande en moins).

Proposition de protocole (non câblé, à exécuter à la main, après accord) :

1. copier la configuration du préfixe dans un dossier temporaire, sans toucher l'original :
   `cp -a prefix/etc/sane.d /tmp/sane-nogamma && echo 'option disable-gamma-table' >> /tmp/sane-nogamma/avision.conf` ;
2. une seule numérisation « 12bit Color », 600 dpi, cadre 1, avec
   `SANE_CONFIG_DIR=/tmp/sane-nogamma` et `SANE_DEBUG_AVISION=5` ;
3. mesurer avec `python -m filmscan.diag.tiffcheck fichier.tiff` ;
4. vérifier dans le journal la ligne `gamma-table disabled in config - skipped!`.

Lecture : plus de 256 niveaux ⇒ c'est bien la table envoyée qui limite la profondeur.
Risque : faible (aucune commande nouvelle) ; l'image peut être plus sombre ou plus contrastée
(table interne inconnue). En cas d'erreur d'E/S : arrêt, cycle d'alimentation.

## 4. Expérience minimale qui tranche (proposition)

Modifier le pilote (nouveau patch 0004, développé **hors du cloud**, comme les patches
existants) pour envoyer, **en mode 12 bits uniquement, pour 0638:026a uniquement, et seulement
si une variable d'environnement d'expérience est posée** (par exemple
`FSS_EXPERIMENT_GAMMA16=be` ou `le`), une table de **2048 entrées 16 bits** : rampe identité
`e[i] = i × 65535 / 2047`, même commande SEND 0x81, **même longueur de transfert (4096 octets)**
que le pilote actuel. Deux variantes d'ordre des octets (gros-boutiste, petit-boutiste), une
numérisation chacune, sur le cadre de dégradés.

Résultats attendus :

| Observation | Conclusion |
|---|---|
| > 256 niveaux, rampe régulière dans un dégradé | entrées 16 bits confirmées (et l'ordre des octets) |
| image en « dents de scie » / bandes périodiques | entrées 8 bits : hypothèse réfutée |
| image normale, ≤ 256 niveaux | la table n'est pas le facteur limitant (capteur ou microprogramme) |

## 5. Risques

- **Erreur d'E/S ou blocage** : sur ce scanner, une erreur de transmission impose un cycle
  d'alimentation ; le contenu de la table ne change pas la longueur ni la nature de la commande
  (déjà acceptée à 4096 octets avec le patch 0002), mais rien ne garantit que le microprogramme
  accepte toute valeur.
- **Résultat trompeur** : l'ordre des octets inconnu impose deux essais ; une seule réussite
  ne suffit pas, il faut la reproduire.
- **Régression du mode 8 bits** : nulle si l'expérience est strictement limitée au mode
  12 bits et à la variable d'environnement ; à vérifier par une série b (600 dpi) après coup.
- **Aucune commande inventée** : la commande, son code et sa longueur existent déjà dans le
  pilote ; seul le contenu change. Aucune commande de positionnement (OBJECT_POSITION,
  LOAD_PAPER) n'est concernée.

## 6. À valider avec l'utilisateur avant toute tentative

1. Le rapport de l'étape e (mode 12 bits actuel) existe et montre ≤ 256 niveaux — sinon
   l'expérience est inutile.
2. L'expérience préalable du § 3 est acceptée (ou écartée) et son résultat connu.
3. Accord explicite sur le risque d'un cycle d'alimentation et sur le temps à y consacrer.
4. Le patch 0004 est écrit et relu hors du cloud ; il reste **désactivé par défaut** et
   n'entre pas dans `scripts/build_driver.sh` tant que l'expérience n'est pas concluante.
5. Le cadre et le dégradé de test sont choisis ; critères de réussite convenus (nombre de
   niveaux, absence de motif périodique, reproductibilité sur deux numérisations).
