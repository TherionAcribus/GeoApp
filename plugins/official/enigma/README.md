# Enigma

Simulateur de machine Enigma (chiffrement = déchiffrement) et recherche des
réglages inconnus. Le moteur est dans `enigma_engine.py`, le plugin dans `main.py`.

## Modèles

| Clé | Modèle | Rotors | Réflecteur | Particularités |
|-----|--------|--------|------------|----------------|
| `I` | Enigma I (Heer, Luftwaffe) | I à V | A, B, C, UKW D | tableau de connexions |
| `M3` | Enigma M3 (Kriegsmarine) | I à VIII | B, C, UKW D | tableau de connexions ; VI à VIII ont deux encoches |
| `M4` | Enigma M4 « Shark » | Beta/Gamma + I à VIII | B mince, C mince | rotor grec fixe, groupes de 4 |
| `N` | Norenigma | I à V (câblage norvégien) | UKW | tableau de connexions |
| `S` | Sondermaschine | I à III | UKW | tableau de connexions |
| `D` | Enigma D / K | I à III | UKW réglable | clavier QWERTZ, pas de connexions |
| `KS` | Swiss-K | I à III (câblage suisse) | UKW réglable | |
| `KR` | Reichsbahn (Rocket) | I à III | UKW réglable | |
| `T` | Tirpitz | I à VIII (5 encoches) | UKW réglable | |
| `Z` | Zählwerk A-865 | I à III | UKW réglable et entraîné | mécanisme à compteur |
| `G111`, `G312`, `G260` | Abwehr G | I, II, III (ou V) | UKW réglable et entraîné | mécanisme à compteur |

Mécanique : sur les modèles à leviers, le rotor du milieu fait le **double pas**
(il avance une seconde fois de suite quand il est sur son encoche, et entraîne
alors celui de gauche) ; l'encoche du rotor de gauche ne sert pas ; le rotor grec
du M4 ne bouge jamais. Les modèles à compteur (Zählwerk, G) avancent comme un
compteur kilométrique, réflecteur compris.

## Réglages

Tous de gauche à droite ; lettres ou nombres de 1 à 26.

- **Rotors** (Walzenlage) : `I II III`, `2-4-5`, `245`, `Beta II IV I` (M4 ; 3 rotors seuls = Beta).
- **Bagues** (Ringstellung) : `A A A`, `01 12 22`, `011222`. M4 : 3 ou 4 valeurs.
- **Positions** (Grundstellung) : `A A A`, `ABC`, `1 2 3`.
- **Tableau de connexions** (Steckerbrett) : `AT BL DF GJ HM NW OP QY RZ VX`.
- **Réflecteur** : par défaut UKW B (B mince sur M4) ou l'unique réflecteur du modèle ;
  `custom` + 13 paires pour un UKW D, en notation alphabétique (UKW B s'écrit
  `AY BR CU DH EQ FS GL IP JX KN MO TZ VW`).
- **Position du réflecteur** : modèles commerciaux, T, Zählwerk et G seulement.

Le texte peut contenir espaces, chiffres et ponctuation : ils sont ignorés (ou
gardés à leur place avec « Garder espaces… »). Ä, Ö, Ü, ß deviennent AE, OE, UE, SS.

## Clé de message

| Procédure | Réglage | Effet |
|-----------|---------|-------|
| Clé doublée en tête (1930-1940, GeoCoin Enigma) | `indicator = doubled` (ou `auto`, qui la détecte) | les 6 premières lettres (8 sur M4) déchiffrées à la position de départ donnent `XYZXYZ` ; le reste est déchiffré à `X Y Z` |
| Clé simple en tête (après 1940) | `indicator = single` | les 3 premières lettres donnent la clé |
| Indicateur d'en-tête | `indicator_letters = SXT` | l'indicateur, donné à part, est déchiffré à la position de départ |

En chiffrement, `message_key` (clé en clair) produit l'indicateur correspondant.
« Règles militaires » prépare le clair comme un opérateur : X pour les espaces et
la ponctuation, chiffres en toutes lettres (ZWO, SEQS…), CH → Q.

## Recherche des réglages inconnus

Un `?` dans les rotors, le réflecteur, les bagues, les positions ou la position du
réflecteur lance la recherche. Chaque réglage est jugé sur les 36 premières
lettres (quadrigrammes, maximum sur les langues choisies ; par défaut français,
anglais, allemand), les 400 meilleurs sont déchiffrés en entier puis classés.

Ordres de grandeur (Enigma I, 104 lettres, Python 3.12) :

| Inconnues | Réglages | Durée |
|-----------|----------|-------|
| positions | 17 576 | 0,2 s |
| réflecteur + bagues + positions | 52 728 | 0,4 s |
| ordre des rotors + positions | 1 054 560 | 6 s |
| tout sauf les connexions | 3 163 680 | 19 s |
| M3 : ordre des rotors + positions | 5 905 536 | 52 s (durée max 55 s) |

Une recherche estimée trop longue est refusée avec un conseil (fixer l'ordre des
rotors, donner un mot connu). Une recherche interrompue le dit.

- **Bagues et positions inconnues ensemble** : seul leur écart compte pour le
  câblage ; la bague ne règle plus que le moment où le rotor entraîne son voisin.
  La recherche fixe donc la bague de gauche à A et affine celles du milieu et de
  droite. Les bagues trouvées sont **équivalentes**, pas forcément celles d'origine.
- **Clé doublée** (`auto`, `doubled`) : avec des positions inconnues, la
  recherche repère aussi les positions de départ dont les 6 premières lettres
  donnent un motif doublé (`GEOGEO…`), ce qui retrouve la GeoCoin Enigma instantanément.
- **Clé simple ou indicateur d'en-tête** : le message ne dépend que de la clé de
  message ; la recherche la trouve directement (positions = clé de message).
- **Mot connu** (crib) : un réglage qui fait apparaître le mot passe devant. Avec
  sa position, seuls les réglages qui l'y placent sont gardés ; une position où
  une lettre du mot tomberait sur elle-même est refusée (Enigma ne chiffre jamais
  une lettre par elle-même).
- **Tableau de connexions** : il doit être connu. Sa recherche (méthode de
  Gillogly, puis escalade) demande des centaines de lettres : hors de portée
  d'un texte de géocache.
- **Texte court** (moins de 30 lettres) : plusieurs réglages peuvent donner un
  faux clair plausible ; un avertissement l'indique.

## Validation

- Vecteurs de cryptii (`test/Encoder/Enigma.js`) pour les 13 modèles : messages
  authentiques de U-Boot (M4, dont U534), cas limites du double pas vérifiés sur
  une vraie machine (M3) ; pour les modèles commerciaux et Abwehr, les vecteurs
  de cryptii, cohérents avec les câblages de cryptomuseum.com.
- Vecteurs de GC Wizard : double pas (`A D U` → `B F Y`) et GeoCoin Enigma
  (clé doublée `GEOGEO`, message « CONGRATULATION… »).
- Le chemin rapide de la recherche est comparé au simulateur sur des réglages
  tirés au hasard, pour chaque modèle.

**Écart avec GC Wizard** : GC Wizard fait avancer le rotor de gauche quand il est
sur sa propre encoche (par exemple rotor I en Q), et peut faire tourner le rotor
grec du M4 ; la machine ne le fait pas. Ses résultats diffèrent alors de ceux de
ce plugin, qui suivent la machine.
