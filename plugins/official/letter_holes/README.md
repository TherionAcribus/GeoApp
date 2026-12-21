# Trous dans les lettres (`letter_holes`)

Compte les surfaces fermées (« trous ») des caractères, une énigme fréquente :
« comptez les trous de chaque mot ».

Convention, celle des caractères d'imprimerie usuels (Arial, Helvetica) :

| | 1 trou | 2 trous |
| --- | --- | --- |
| Majuscules | A D O P Q R | B |
| Minuscules | a b d e g o p q | |
| Chiffres | 0 4 6 9 | 8 |

Les lettres accentuées comptent comme leur lettre de base (les accents ne
ferment rien), æ et œ comme leurs deux lettres, ø comme o.

Ce qui dépend de la police ou de l'écriture est réglable :

- **4** fermé (1, imprimerie) ou ouvert (0, écriture à la main) ;
- **g** à une boucle (1) ou à deux (2, g d'imprimerie classique) ;
- **casse** : comme écrit, ou tout en majuscules / minuscules (B = 2 mais b = 1,
  E = 0 mais e = 1) ;
- **symboles** : # et @ = 1, % et & = 2, comptés sur demande.

Résultats : le nombre de trous de chaque mot (« 4 0 4 »), le total, et le
détail lettre par lettre ; le résultat principal se choisit.
