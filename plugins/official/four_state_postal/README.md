# Plugin Codes postaux à 4 états (`four_state_postal`)

Les codes postaux « 4 états » n'ont qu'une largeur de barre, mais quatre
hauteurs : **F** pleine (vers le haut et le bas), **A** haute (ascendante),
**D** basse (descendante), **T** courte (« tracker », la partie centrale).

| Symbologie | Barres | Contenu | Contrôle |
|---|---|---|---|
| Royal Mail RM4SCC | A + 4 par caractère + contrôle + F | 0-9, A-Z | rangées et colonnes modulo 6 |
| PostNL KIX | 4 par caractère | 0-9, A-Z | aucun |
| Australia Post 4-State | 37, 52 ou 67 | format (FCC), DPID de 8 chiffres, information client | Reed-Solomon GF(64) |
| USPS Intelligent Mail | 65 | suivi de 20 chiffres + routage 0/5/9/11 | CRC-11 |

## Décoder

- **Texte** : lettres `FADT` (`H` = pleine, notation australienne), chiffres
  `0123` (notation Australia Post : 0 pleine, 1 haute, 2 basse, 3 courte), ou
  dessins (`┃|` pleine, `╹'` haute, `╻,` basse, `·.` courte).
- **Image** : les lecteurs généraux (zxing-cpp, zbar) ne connaissent pas ces
  codes ; les barres sont mesurées : bande centrale traversée par toutes les
  barres, puis extension de chaque barre vers le haut et vers le bas
  (`bars_image.py`). Code droit, tourné de 90° ou de 180°, petit ou un peu
  flou ; une ligne de texte au-dessus ne gêne pas.

La symbologie est reconnue d'après la longueur, les barres de début et de fin
et le contrôle ; les deux sens de lecture sont essayés (code à l'envers). Un
KIX n'a pas de contrôle : ses deux sens de lecture sont proposés.

Australia Post : le format (11 standard, 59 et 62 avec information client) et
le DPID sont donnés ; l'information client est lue avec la table C et la
table N. Intelligent Mail : identifiant de code-barres, type de service,
mailer + numéro de série, routage.

## Encoder

- RM4SCC / KIX : lettres et chiffres.
- Australia Post : DPID de 8 chiffres, suivi éventuellement de l'information
  client (table C ou N) ; format choisi d'après la longueur, ou imposé.
- Intelligent Mail : 20 chiffres de suivi puis 0, 5, 9 ou 11 chiffres de
  routage.

## Sources et vérification

- Australia Post « Customer Barcoding Technical Specifications » (2012) :
  tables N et C, Reed-Solomon ; tests sur les diagrammes 1 et 6 à 10.
- USPS-B-3200 révision H (2015) : algorithme, tables 5 parmi 13 et 2 parmi
  13, correspondance des 65 barres ; tests sur les exemples des annexes C et
  G. Deux coquilles de la spécification : l'exemple rIMb imprimé n'a que 64
  barres (le 65e « A » manque), et le routage de l'exemple « Future Use »
  vaut 22082818101 d'après ses barres (CRC valide), pas 22082810101.
- RM4SCC : jeux de test de zint (BX11LT1A, contrôle I).
