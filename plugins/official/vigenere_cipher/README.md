# vigenere_cipher — chiffre de Vigenère

Encode et décode avec une clé, essaie une liste de clés candidates, et
**casse le chiffre sans clé**. La clé n'avance que sur les lettres A-Z :
espaces, ponctuation, chiffres et lettres accentuées passent tels quels.

## Modes

| Mode | Comportement |
|---|---|
| `decode` | Avec `key` : déchiffrement. Sans clé ni `candidate_keys` : **cassage**. |
| `encode` | Chiffrement avec `key`. |
| `detect` | Comme `decode`, mais ne renvoie que la meilleure solution. |
| `bruteforce` | Essaie les `candidate_keys` (erreur s'il n'y en a pas). |
| `crack` | Cassage explicite (les `candidate_keys` et la `key` éventuelles sont aussi évaluées). |

Options du cassage : `language` (`auto` = français + anglais, une langue, ou
`all`), `max_key_length` (défaut 20, borné à un tiers du nombre de lettres),
`use_dictionary` (défaut vrai), `seed` (reproductibilité).

## Cassage sans clé

Budget d'environ 4 s, en sous-processus (`heavy_cpu`). Le moteur est partagé
avec `beaufort_cipher` et `gronsfeld_cipher` :
`gc_backend/plugins/code_solving/periodic_cracker.py` (modèle de langue :
`gc_backend/plugins/scoring/language_model.py`). Pour Gronsfeld, le
dictionnaire est remplacé par l'essai de toutes les clés de 1 à 4 chiffres.

1. **Statistique, pour chaque longueur de clé** : chaque colonne reçoit le
   décalage le plus vraisemblable d'après les fréquences des lettres, puis la
   clé est affinée lettre par lettre (26 décalages par position) sur
   l'objectif : moyenne des quadrigrammes, plus une prime pour les lettres qui
   tombent dans des mots courants quand le texte garde ses espaces.
2. **Dictionnaire** : les mots courants des langues choisies (3 à 15 lettres,
   ~45 000 en `auto`) sont essayés comme clé, présélectionnés sur les 120
   premières lettres, puis les 40 meilleurs sont notés complètement. Il
   prend le relais sur les textes courts, où une colonne n'a que quelques
   lettres (et où la longueur de clé statistique est bornée à n/3).
3. **Recherche itérée** sur les 4 longueurs les plus prometteuses par langue :
   1 à 3 lettres de clé tirées au hasard, nouvelle montée, jusqu'à 80 essais
   sans gain ou la fin du budget.

Une clé trouvée à la longueur 2L, 3L… est ramenée à sa période minimale
(`CLECLE` → `CLE`). Le classement retranche `1,0 × longueur de clé /
nombre de lettres` : sur un texte court sans espaces, une clé trop longue
« tord » sinon quelques lettres d'un quasi-clair pour gagner un peu de score.

Chaque proposition donne en `metadata` : `method` (`statistique`,
`dictionnaire`, `clé candidate`), `language`, `key_length`,
`bulk_keys_tried`, `cipher`, `key_length_estimates` (longueurs classées par indice de coïncidence des
colonnes, méthode de Friedman — indicatif sur un texte court),
`index_of_coincidence`, `word_boundaries`.

## Fiabilité mesurée (2026-12-14)

7 textes de 43 à 94 lettres × 6 clés (CLE, SECRET, GEOCACHE, MYSTERIEUX,
XQWZK, LABOITEAUXLETTRES) :

- **avec espaces** : 37/42 exacts ;
- **sans espaces** : 35/42 exacts.

Les échecs portent presque tous sur la clé de 17 lettres, avec 3 à 5
lettres par colonne : il faudrait un texte plus long, ou proposer la clé
en `candidate_keys`. Textes très courts (≤ 25 lettres) : résolus quand la
clé est un mot courant, grâce au dictionnaire. En dessous de 12 lettres, le
cassage est refusé.
