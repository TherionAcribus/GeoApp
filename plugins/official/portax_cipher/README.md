# Portax (`portax_cipher`)

Le clair est écrit en lignes sous le mot-clé ; les lignes vont par deux et
chaque paire verticale est chiffrée avec la réglette de Porta réglée par la
lettre de clé de sa colonne (A/B, C/D… : 13 réglages). Les deux lettres sont
les coins opposés d'un rectangle ; les deux autres coins les remplacent (dans
une même colonne : les deux autres lettres de la colonne). Le dernier bloc
incomplet est partagé en deux lignes égales ; un X complète un nombre impair de
lettres. Le chiffre est son propre inverse.

**Cassage** : mots du dictionnaire, puis réglage de chaque colonne par montée.
Deux lettres d'une même paire donnent la même clé : le mot affiché est un mot
du dictionnaire équivalent quand il en existe un (FOREST peut sortir FORETS),
sinon la première lettre de chaque paire.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
