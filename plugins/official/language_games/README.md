# Plugin Jeux de langage (`language_games`)

Code et décode les « langues de cour de récréation ». En décodage
automatique, tous les jeux sont essayés ; ceux dont la règle couvre le
texte (au moins la moitié des voyelles, consonnes ou mots concernés, un
quart des mots pour le louchebem) sont classés par le score de langue.

| Jeu | Règle | Exemple |
|---|---|---|
| Javanais (fr) | `av` devant chaque groupe de voyelles qui suit une consonne ou commence un mot | bonjour → bavonjavour |
| Louchebem (fr) | consonne(s) initiale(s) remplacée(s) par `l`, déplacées à la fin + suffixe (`em` à l'encodage) | boucher → loucherbem, fou → loufoque |
| Langage F / farfallino | voyelle → voyelle + `f` + voyelle | bonjour → bofonjoufour |
| Langue en P (jeringonza, P-taal) | voyelle → voyelle + `p` + voyelle | casa → capasapa |
| B-Sprache (de) | voyelle → voyelle + `b` + voyelle | Regel → Rebegebel |
| Löffelsprache (de) | voyelle → voyelle + `lew` + voyelle | So → Solewo |
| Hühnersprache (de) | voyelle → voyelle + `h` + voyelle + `def` + voyelle | ist → ihidefist |
| Gräfnisch (ch) | voyelle → voyelle + `n` + voyelle + `f` + voyelle | Kinder → Kinifindenefer |
| Räubersprache / rövarspråket | consonne → consonne + `o` + consonne | Kalle → Kokalollole |
| Opish (en) | `op` après chaque consonne | Why → Wophopy |
| Turkey Irish (en) | `ab` devant chaque voyelle | this → thabis |
| Ubbi Dubbi (en) | `ub` devant chaque groupe de voyelles | hello → hubellubo |
| Erbsensprache (de) | chaque lettre épelée : + `erbse` après une consonne, + `rbse` après une voyelle | Satz → Serbse arbse terbse zerbse |
| Pig Latin (en) | consonne(s) initiale(s) déplacées + `ay` ; voyelle initiale + `yay` | who → owhay, and → andyay |

Règles allemandes et anglaises d'après la page « Spielsprachen » de
kryptografie.de, dont les exemples servent de tests.

## Décodage

- Les **échos** (B-Sprache, F, P…) se retirent sans ambiguïté. Les deux
  usages des diphtongues sont acceptés (`eibei` comme `ebei` pour « ei »).
- Les **préfixes** (javanais…) : le `av` d'origine d'un mot n'est pas
  confondu avec l'infixe (`lavavavabavo` → lavabo).
- **Pig Latin** et **louchebem** sont ambigus (`owhay` = who ou how ?) : pour
  chaque mot, on garde le candidat le plus fréquent du vocabulaire anglais ou
  français ; un mot inconnu prend le cas le plus courant (une consonne
  déplacée). Un vrai mot de la langue est laissé tel quel.

## Non traités

- **Verlan** : l'inversion des syllabes est irrégulière (femme → meuf,
  flic → keuf, lourd → relou), pas de règle réversible.
- **Kontrabass-Chinesisch** (toutes les voyelles remplacées par une seule) :
  l'information est perdue.
