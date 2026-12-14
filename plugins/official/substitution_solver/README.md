# substitution_solver — solveur de substitution simple

Résout un cryptogramme à substitution monoalphabétique **sans clé** : chaque
symbole du chiffré remplace toujours la même lettre du clair, et le plugin
retrouve la correspondance qui rend le texte le plus proche d'une langue.

## Utilisation

| Champ | Rôle |
|---|---|
| `text` | Texte chiffré. Espaces, ponctuation et casse sont conservés. |
| `mode` | `decode` (sans clé : résolution automatique ; avec clé : déchiffrement direct) ou `encode` (clé obligatoire). |
| `input_format` | `letters` (défaut) ou `symbols` : symboles quelconques séparés par des espaces, `/` ou `\|` entre les mots (alphabet de symboles transcrit à la main, nombres…). 26 symboles distincts au plus. |
| `language` | `auto` (français + anglais), une langue (`fr en de nl es it pt pl`) ou `all`. |
| `known_mappings` | Correspondances sûres, `Q=E, X=N` (chiffré=clair), fixées pendant la recherche. |
| `known_words` | Mots présents dans le clair (`NORD, EST`), placés sur les mots chiffrés de même motif de lettres. Ne marche que si le chiffré garde la séparation des mots. |
| `effort` | `rapide` (~1,5 s), `normal` (~4 s), `approfondi` (~12 s). |
| `key` | Alphabet chiffré de 26 lettres (A clair → 1re lettre) ou mot-clé (`GEOCACHE` → `GEOCAHBDFIJ…`). |

Chaque proposition donne en `metadata` la langue, la table `mapping`
(chiffré→clair), les avertissements, et en mode lettres l'alphabet chiffré
complet (`parameters.key`), réutilisable pour rejouer le déchiffrement.

## Fonctionnement

- **Modèle de langue** : `gc_backend/plugins/scoring/language_model.py`,
  partagé avec le cassage de `vigenere_cipher`.
- **Objectif** : log-probabilité moyenne des quadrigrammes (tables de
  `gc_backend/plugins/scoring/resources/quadgrams`), plus, si les mots sont
  séparés, une prime pour les lettres qui tombent dans des mots courants de la
  langue (`common_words`). Sans ce terme, un texte court se fait battre par du
  charabia « prononçable ».
- **Recherche** : montée par échanges de deux lettres, recherche locale itérée
  (perturbations de la meilleure clé), relances aléatoires, puis polissage par
  rotations de trois lettres (un cycle de trois lettres fausses ne se corrige
  pas par un seul échange).
- **Texte sans espaces** : les meilleurs optimums sont repris avec le
  découpage en mots du scorer (`_lang_vocabulary` : coût = log du rang de
  fréquence), qui distingue REGARDAIT de REMARFAIT mieux que les quadrigrammes.
- **Classement** : par l'objectif de la recherche, pas par le score générique
  (qui départage mal deux clés voisines). `enable_scoring` est donc à `false` ;
  la confiance affichée vient du score générique (il voit aussi les
  coordonnées), atténuée pour les textes courts ou à indice de coïncidence bas.

## Fiabilité mesurée (2026-12-14, effort normal, 12 textes de 43 à 94 lettres)

- **Mots séparés** : 11/12 exacts, 99,7 % des lettres justes. L'échec restant
  porte sur des lettres vues une seule fois (J, Z), intrinsèquement ambiguës.
- **Sans espaces** : 5 à 8/12 exacts selon les exécutions (la recherche est
  bornée en temps), ~85-90 % des lettres justes. Les textes courts répétitifs
  et les coordonnées écrites en toutes lettres restent difficiles : leur vrai
  clair a parfois un moins bon score de quadrigrammes que les fausses pistes.
- **Moins de 40 symboles** : plusieurs solutions plausibles (avertissement) ;
  `known_words` ou `known_mappings` lèvent l'ambiguïté. En dessous de 15
  symboles, la résolution sans clé est refusée.

Non pris en charge : substitution homophonique (plus de 26 symboles),
placement des mots connus dans un texte sans espaces.
