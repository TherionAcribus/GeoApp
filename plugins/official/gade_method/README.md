# Méthode Gade (`gade_method`)

Une façon, proposée par le géocacheur danois Gade, de tirer d'un mot (un nom de
rue, un nom propre…) toutes les variables d'une formule :

1. chaque lettre est remplacée par son rang dans l'alphabet (A = 1 … Z = 26) ;
   les nombres du texte sont gardés tels quels, les accents ignorés ;
2. tous les chiffres obtenus sont triés du plus petit au plus grand ;
3. les chiffres de 0 à 9 qui manquent sont ajoutés à la suite, dans l'ordre
   croissant (0 d'abord), pour que chacun figure au moins une fois ;
4. l'alphabet est écrit sous la ligne : A prend le 1er chiffre, B le 2e…

Exemple (aide du module PowerShell PSGC) : « MyCache » -> 13 25 3 1 3 8 5 ->
112333558, complété par 04679 -> A=1, B=1, C=2, D=3, E=3, F=3, G=5, H=5, I=8,
J=0, K=4, L=6, M=7, N=9.

Au-delà de 26 chiffres, les derniers sont ignorés (et signalés).

## Formule

Une formule facultative est évaluée avec ces variables :

- coordonnée complète (`N 48° 5A.(B+C)D E 007° 1F.GHI`, S et W/O compris) :
  calculée par le calculateur de coordonnées de GeoApp ;
- autre formule (`(A+B)*K`, `N*100+M`) : chaque majuscule est une variable,
  sauf dans un mot qui a des minuscules (« Station (A+B) » -> « Station 2 ») ;
  le calcul est fait par un évaluateur limité aux nombres, à + - * / % ^ et aux
  parenthèses (aucun code n'est exécuté).

## Sources

- Aide `about_PSGCGade` du module PowerShell PSGC (PowerShell Gallery) : règle
  et exemple MyCache.
- Cache GCAD9JR « Where the streets have no name » : méthode attribuée au
  cacheur danois Gade.
