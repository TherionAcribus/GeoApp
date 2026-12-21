# Clés de contrôle (`check_digits`)

Vérifie un numéro, donne la clé attendue s'il est faux, la calcule, ou complète
les chiffres inconnus. Une ligne = un numéro ; espaces, tirets, points et barres
sont ignorés.

## Modes

- **Vérifier / compléter les ?** : un numéro complet est déclaré valide, ou
  invalide avec la clé attendue et le numéro corrigé. Un chiffre inconnu
  s'écrit `?`, `_` ou `*` : le plugin essaie toutes les valeurs (100 000
  combinaisons au plus) et liste les numéros valides. C'est le cas typique des
  énigmes : « l'ISBN 978-2-07-03?602-? est valide, trouvez les chiffres ».
- **Calculer la clé** : ajoute la clé à un numéro qui n'en a pas. Pour l'IBAN,
  on donne le pays puis le BBAN (`FR 2004 1010 …`) ; pour le VIN, les 16
  autres caractères ; pour l'UPU S10, `RA47312482GB`.

Chaque numéro complet est accompagné de la somme de ses chiffres, de sa racine
numérique et de sa somme alternée.

## Systèmes

| Système | Règle |
| --- | --- |
| EAN-8, UPC-A, EAN-13 / ISBN-13, GTIN-14, SSCC | GS1 : poids 3-1 depuis la droite, modulo 10 |
| UPC-E | développé en UPC-A, puis GS1 |
| ISBN-10 | poids 10 à 2, modulo 11 (X = 10) |
| ISSN | poids 8 à 2, modulo 11 (X = 10) |
| IBAN | ISO 13616, modulo 97 (clé en 3e et 4e positions) |
| ISIN | lettres converties (A = 10 … Z = 35), puis Luhn |
| VIN (Amérique du Nord) | translittération et poids 8 7 6 5 4 3 2 10 0 9 … modulo 11, clé en 9e position |
| NIR (sécurité sociale) | 97 − (13 chiffres modulo 97), Corse 2A = 19, 2B = 18 |
| Clé RIB | 97 − ((89 × banque + 15 × guichet + 3 × compte) modulo 97) |
| Steuer-ID (Allemagne) | ISO 7064 MOD 11,10 |
| PZN (Allemagne) | poids 1 à 7, modulo 11 (pas de numéro si le reste vaut 10) |
| UPU S10 (envois postaux) | poids 8 6 4 2 3 5 9 7, 11 − reste (10 → 0, 11 → 5) |
| MRZ (ICAO 9303) | poids 7-3-1, A = 10 … Z = 35, `<` = 0 |
| Luhn | cartes bancaires, IMEI, SIREN, SIRET |
| Verhoeff | groupe diédral D5 |
| Damm | quasi-groupe d'ordre 10 |

En automatique, tous les systèmes dont le format correspond sont essayés. Un
numéro quelconque passe Luhn, Verhoeff ou Damm une fois sur dix : ces
algorithmes génériques (et la MRZ) ne sont proposés que si aucun système précis
ne convient, sauf Luhn pour 9, 14, 15, 16 et 19 chiffres (SIREN, SIRET, IMEI,
cartes). Quand un système valide le numéro, les autres ne sont pas affichés.

## Vecteurs de test

Tous les algorithmes sont vérifiés sur des numéros publiés : ISBN 0-306-40615-2
et 978-0-306-40615-7, EAN 4006381333931, UPC 036000291452, UPC-E 01234565,
ISSN 0317-8471, IBAN GB82 WEST 1234 5698 7654 32, ISIN US0378331005,
VIN 1M8GDM9AXKP042788, spécimen de passeport ICAO (L898902C<3, 6908061,
9406236), Verhoeff 2363, Damm 5724, Steuer-ID 86095742719,
UPU RA473124829GB.

## Écarté

- Numéros de série des billets en euros : la règle diffère selon la série
  (2002 / Europa) et je n'ai pas trouvé de source fiable.
- Clés des numéros de TVA intracommunautaire : une règle par pays.
