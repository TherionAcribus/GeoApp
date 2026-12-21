# Gromark (`gromark_cipher`)

Gronsfeld à alphabet chiffré mélangé et clé courante. L'alphabet chiffré : le
mot-clé (sans répétitions) puis le reste de l'alphabet, écrits en lignes, et
les colonnes relevées dans l'ordre alphabétique des lettres du mot-clé
(ENIGMA -> AJRXEBKSYGFPVIDOUMHQWNCLTZ). La clé : une amorce de 5 chiffres
prolongée par sommes de chiffres voisins sans retenue. Le chiffré s'écrit
précédé de l'amorce et suivi du dernier chiffre de clé (contrôle, vérifié au
décodage).

**Cassage** : l'amorce doit être connue (en tête du chiffré, ou dans le champ).
L'alphabet chiffré est cherché : mots du dictionnaire, puis montée par
échanges. Il faut une centaine de lettres (100 à 150 à l'ACA).

La fiche ACA a une coquille dans sa note sur REPEATED : son bloc répète le D
et oublie le G ; l'alphabet correct est AGMVDIOXECKSZPFLURBJQYTHNW.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
