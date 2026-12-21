# Plugin Numérations du monde (`numeral_systems`)

Lit les nombres écrits dans d'autres numérations (et les remplace par des
chiffres arabes dans le texte), ou écrit les nombres d'un texte dans une
numération choisie.

| Famille | Numérations | Exemple |
|---|---|---|
| Chiffres d'une écriture (positionnels) | devanagari, indo-arabe, persan, bengali, gurmukhi, gujarati, oriya, tamoul, télougou, kannada, malayalam, thaï, lao, tibétain, birman, khmer, mongol, n'ko, pleine chasse — toute la catégorie Unicode des chiffres | `N ४८° ५१.२३४` → `N 48° 51.234` |
| Multiplicatives | chinois (二千零二十四 = 2024 ; financiers 壹 贰 拾 ; 廿 卅 卌), japonais, coréen sino-coréen (삼천오백 = 3500), tamoul traditionnel (௨௲௩௱௪௰௫ = 2345), éthiopien (፲፪፻፴፬ = 1234, ፻፼ = 1 000 000) | |
| Additives | hiéroglyphes égyptiens (signes de base répétés : 𓏺 1, 𓎆 10, 𓍢 100, 𓆼 1000, 𓂭 10 000, 𓆐 100 000, 𓁨 1 000 000), nombres égéens (linéaire B), nombres attiques | inscription de Karnak : 4622 |
| Positionnelles anciennes | chiffres de Suzhou (〡〢〣 … 〇), baguettes à calculer (formes verticales et horizontales alternées) | |
| Alphabétiques | grec (͵αϡπδʹ = 1984, ΣΤʹ = 6), hébreu (ה׳תשפ״ד = 5784 ; 15 = ט״ו, 16 = ט״ז), arménien (ՌՋՁԴ = 1984), cyrillique (҂з҃флг = 7533) | |

## Lecture

- Les chiffres positionnels gardent leurs zéros de tête (`००२` → `002`,
  utile pour les coordonnées) ; le séparateur décimal arabe `٫` devient `.`.
- En automatique, les lettres grecques, hébraïques et cyrilliques ne sont lues
  comme nombres que si elles portent leur signe (keraia `ʹ`, `͵` des
  milliers ; geresh `׳` / gershayim `״` ; titlo `҃`, `҂` des milliers) ; le
  coréen que s'il contient un multiplicateur (십, 백, 천, 만…) ; l'arménien
  seulement sur demande. Avec la numération choisie, tous les mots de
  l'alphabet sont lus.
- Hébreu : `א׳` vaut 1 (il peut aussi noter 1000 dans une date) ; lettres
  finales = mêmes valeurs que les autres, ou 500-900 en option.

## Écriture

Chaque nombre du texte est écrit dans la numération choisie (chinois,
financier, japonais, coréen, tamoul, éthiopien, égyptien, égéen, Suzhou,
baguettes, grec, hébreu, arménien, cyrillique, ou chiffres d'une écriture).

## Limites

Les formes groupées des hiéroglyphes (2 à 9 traits en un seul signe Unicode)
ne sont pas lues : aucune source consultée ne donne leurs valeurs. Les
valeurs des nombres égéens, attiques, de Suzhou, des baguettes et des
chiffres viennent de la base Unicode de Python.
