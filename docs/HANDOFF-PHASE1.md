# Passation — pilote Minolta DiMAGE Scan Dual II (phase 1)

Scanner : Minolta DiMAGE Scan Dual II AF-2820U, USB `0638:026a`.
Base : SANE 1.4.0 (backend `avision`), build isolé, rien n'est installé dans le système.

## Règles à respecter
- **Aucun accès au scanner depuis le cloud.** Tout test matériel se fait sur la machine de l'utilisateur.
- Code open source uniquement. Aucun code ni dump de VueScan. Pas de commandes USB arbitraires.
- Ne pas envoyer `OBJECT_POSITION`/`LOAD_PAPER` : compatibilité non confirmée avec ce modèle.
- Ne pas modifier le SANE du système sans autorisation explicite.
- Ne rien pousser sur GitHub sans accord de l'utilisateur. Dépôt public : pas de scans, journaux ni chemins personnels.

## Correctifs (dossier `patches/`, à appliquer dans cet ordre sur SANE 1.4.0)
1. `0001` — retry borné sur BUSY de la lecture du porte-film (communautaire, `bjoepen/minolta-sane-patch`).
2. `0002` — table gamma de 4096 octets interpolée (communautaire, Research-009). Sans elle, `sane_start` échoue : le scanner attend 4096 octets, le pilote en envoyait 512.
3. `0003` — robustesse (notre travail) :
   - `frame` cohérent sans porte-film (plage 1..1, valeur 1, au lieu de 128) ;
   - lecture de l'option `frame` qui n'échoue plus ;
   - « cover open » détecté après 3 essais avec un message clair ;
   - délai court de 8 s limité aux envois de données (table gamma), puis périphérique marqué « mort » ;
   - délai de 180 s pour l'acceptation de READ/SCAN ; champs de connexion initialisés dans attach() ;
   - BUSY de fin de scan absorbé (jusqu'à ~15 s) au lieu d'être traité comme une panne ;
   - tube du lecteur fermé en cas d'échec précoce (sinon `scanimage` se bloquait indéfiniment).

## Résultats validés sur le matériel (rapports : docs/validation/2026-12-11/)
- Détection, lecture des options, porte-film 35 mm à 6 cadres.
- Six cadres à 600 dpi : 6/6 PASS, 564×850, 8 bits, aucune ligne nulle ou dupliquée.
- 2820 dpi (cadre 3) : PASS, 2664×3996.
- Stabilité : 7 scans consécutifs à 600 dpi sans erreur d'E/S (sur un cadre vide ce jour-là).

## Procédure de chargement (notice p. 29 et 101, confirmée deux fois)
1. Allumer le scanner volet fermé, sans porte-film ; attendre le voyant vert fixe.
2. Faire une lecture complète des options (le scanner répond « Empty »).
3. Abaisser le volet au repère 35 mm, insérer le porte-film flèche blanche vers le haut,
   jusqu'au repère fléché (PAS jusqu'à la butée) : le moteur le prend.
- Volet ouvert pendant le démarrage ou porte-film poussé au fond : « cover open », rien ne charge.
- Ne jamais ouvrir le volet pendant une lecture.

## Constats importants
- Après un scan interrompu (erreur d'E/S), le scanner reste muet jusqu'à un cycle d'alimentation.
- Après un changement de cadre à 2820 dpi, il met plus de 30 s à accepter READ : délai porté à 180 s.
- **Profondeur réelle** : en « 12bit Color », le fichier est en 16 bits mais 100 % des valeurs sont
  des multiples de 16. Précision effective : 8 bits (mesuré les 10 et 11/12/2026).
- Désactiver la table gamma (`option disable-gamma-table`) fait échouer le transfert.
- Hypothèse non vérifiée : la table de 4096 octets serait 2048 entrées de 16 bits
  (voir docs/validation/HYPOTHESE-12BITS.md). À valider avec l'utilisateur avant tout test.

## Constats du 11/12/2026 après-midi
- **Étalonnage à l'ouverture** : après l'allumage, le scanner annonce `MUST_DO_CALIBRATION` et le pilote lit
  249 300 octets de données de noir puis de blanc. Le code d'origine attendait 30 s puis renvoyait la commande
  (« No data arrived »), ce qui finissait en erreur et bloquait le scanner. Délai de lecture porté à 180 s,
  sans renvoi (patch 0003). Un essai réussi depuis ; preuve incomplète (les données étaient arrivées vite).
- **Blocages en plein transfert à 2820 dpi** : cause inconnue. Le scanner cesse d'accepter READ alors que
  l'hôte lit régulièrement (un bloc toutes les 88 ms). 4 blocages sur 18 scans lancés par l'application,
  aucun sur 15 lancés par script. La pause entre cadres ne les empêche pas.
- Après un blocage, un cycle d'alimentation suffit, porte-film laissé en place.
- Une commande interrompue (processus tué, annulation) bloque le scanner : ne jamais couper scanimage.
- Des déconnexions USB spontanées ont été vues une fois, sur un autre port USB ; non expliquées.

## Comportement de l'application (depuis le 11/12/2026)
- « Annuler » ne coupe jamais la commande en cours : le cadre se termine, la file est vidée.
- Pause entre deux cadres : 60 s à partir de 1200 dpi, 30 s en dessous.
- Transfert sans progression pendant 30 s : erreur `STALLED`, puis reprise automatique des cadres restants
  dès que le scanner a été rallumé (détecté par sysfs, sans commande envoyée).
- Aucune commande dans les 90 s qui suivent l'allumage (attente affichée).

## Reste à faire
1. Cause des blocages en plein transfert à 2820 dpi ; valider la reprise automatique sur le matériel.
1b. Répétabilité sur une image réelle (le cadre 1 était vide lors de la série de stabilité).
2. Profondeur réelle > 8 bits.
3. Fonctions jamais testées : exposition matérielle, multi-échantillonnage, infrarouge, éjection.

## Outils
- `tools/scan_frame.sh <cadre> <dpi> [mode] [tag]` : un scan, journal détaillé.
- `tools/stability_series.sh <tag> <dpi> <cadres...>` : série avec pause de 30 s.
- `tools/analyze.py` : profondeur, saturation, intégrité des lignes (les TIFF 16 bits doivent être lus à la main : PIL les lit mal).
- `install/install.sh` / `uninstall.sh` : installation réversible au niveau utilisateur.
