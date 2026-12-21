# Chiffres modernes à clé connue (`modern_cipher`)

AES, DES, Triple DES, Blowfish et RC4. Pas de cassage : il faut la clé (ou la
phrase de passe). Le chiffré se donne en base64 ou en hexadécimal.

## Déchiffrer sans tout savoir

Les outils en ligne ne font pas tous la même chose d'une clé de mauvaise
taille, ni de l'IV. Ce qui n'est pas précisé est donc essayé, et seuls les
textes lisibles sont gardés (classés par lisibilité) :

- **algorithme** : AES, DES, 3DES, Blowfish, RC4 (et RC4-drop 768 / 3072) ;
- **mode** : ECB, CBC, CFB (bloc entier, comme OpenSSL), CFB8, OFB, CTR (l'IV est
  le compteur initial, comme OpenSSL) ;
- **IV** : celui donné ; sinon des zéros, ou le premier bloc du chiffré ;
- **clé** : lue comme texte, hexadécimal ou base64, puis prise telle quelle,
  complétée par des zéros, tronquée, ou remplacée par son SHA-256 / MD5 ;
- **format OpenSSL / CryptoJS** : un chiffré qui commence par `Salted__`
  (`U2FsdGVkX1…` en base64) contient un sel ; la clé et l'IV sont dérivés de la
  phrase de passe par EVP_BytesToKey MD5 (CryptoJS, OpenSSL ≤ 1.0), SHA-256
  (OpenSSL 1.1) ou PBKDF2-SHA256 à 10 000 tours (`openssl enc -pbkdf2`).

Un texte est gardé si presque tous ses caractères sont imprimables ; un texte
court (moins de 16 octets) doit l'être entièrement. Sur du bruit aléatoire, à
peine 0,04 % des essais passent, et aucune des 60 fausses clés essayées sur les
vecteurs de test ne donne de résultat.

## Chiffrer

Algorithme (AES par défaut), mode (CBC par défaut) et clé de la bonne taille
(ou un ajustement choisi). Sans IV, un IV aléatoire est placé en tête du
chiffré (le déchiffrement automatique le retrouve). Avec une phrase de passe
OpenSSL / CryptoJS, le résultat (`U2FsdGVkX1…`) se déchiffre avec
`CryptoJS.AES.decrypt` ou `openssl enc -d`.

## Vérifications

- vecteurs normatifs : AES (FIPS-197), DES, RC4 (Wikipédia : Key/Plaintext,
  Wiki/pedia, Secret/Attack at dawn) ;
- 14 chiffrés produits par OpenSSL 3.5 (phrase de passe MD5 et PBKDF2, clés
  brutes en ECB, CBC, CFB, OFB, CTR, pour AES, DES, 3DES, RC4 et Blowfish),
  tous déchiffrés sans préciser algorithme ni mode.

Bibliothèque : pycryptodomex (RC4 est écrit ici, pour accepter les clés de
moins de 5 octets des exemples classiques).
