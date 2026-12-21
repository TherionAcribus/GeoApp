# Plugin Codages binaires (`binary_codes`)

## Codes décimaux

Chaque chiffre 0-9 est écrit avec 4 à 10 bits. Les bits peuvent être groupés
(`0100 1000`) ou à la suite (`01001000`).

| Code | Bits | Particularité |
|---|---|---|
| BCD 8-4-2-1 | 4 | binaire naturel |
| Excédent-3 (Stibitz) | 4 | chiffre + 3 |
| Aiken 2-4-2-1 | 4 | autocomplémentaire |
| Gray | 4 | un seul bit change d'un chiffre au suivant |
| 5-4-2-1, 7-4-2-1, 5-3-1-1, 8-4-(-2)-(-1) | 4 | codes pondérés |
| Johnson / Libaw-Craig | 5 | compteur en anneau |
| 2 parmi 5 (7-4-2-1-0) | 5 | Deutsche Bundespost, POSTNET ; 0 = 11000 |
| 2 parmi 5 (1-2-4-7-parité) | 5 | ITF |
| Biquinaire Remington Rand 409 | 5 | 1-3-5-7-x |
| Biquinaire 5-0-4-3-2-1-0, IBM 650 (0-5-0-1-2-3-4) | 7 | 2 bits à 1 |
| Code de somme | 9 | unaire |
| 1 parmi 10 | 10 | one-hot |

En automatique, tous les codes de la bonne largeur sont proposés ; ceux qui
détectent les erreurs (nombre de bits à 1 fixe) passent devant. Les codes
pondérés acceptent une autre écriture valide (5-4-2-1 : `0101` = 5), signalée.

Tables comparées à la page « BCD » de kryptografie.de, avec deux
corrections : le code que la page appelle « Exzess-3 / Stibitz » est un code
pondéré 8 4 -2 -1 (gardé sous ce nom, le vrai excédent-3 est ajouté) ; la
table « 5311 » de la page est celle du 5421 (remplacée par une vraie table
5-3-1-1).

## EBCDIC

Octets en hexadécimal (`C2 85 89`), en binaire (`11000010`) ou en décimal,
lus dans les pages EBCDIC 273 (Allemagne), 500 (international), 037
(États-Unis) et 1140 (avec €). Exemple de kryptografie.de :
`C2 85 89 A2 97 89 85 93 92 93 81 99 A3 85 A7 A3` = « Beispielklartext ».

## IEEE 754

Nombre à virgule flottante <-> hexadécimal ou binaire, en demi (16 bits),
simple (32) ou double précision (64) ; la précision se déduit de la longueur
(4, 8 ou 16 chiffres hexadécimaux, 16, 32 ou 64 bits). π :
`400921FB54442D11` (64 bits), `40490FDB` (32 bits).
