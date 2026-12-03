# Documentation GeoApp — organisation

Ce dossier sert de contexte aux développeurs **et aux agents IA**. Une
documentation qui ne reflète plus le code est pire qu'une absence de
documentation : elle induit en erreur. D'où deux règles simples.

## Règles de rangement

- **`docs/`** : documentation **à jour**, décrivant le code tel qu'il est
  (architecture, fonctionnement des sous-systèmes, références utilisateur,
  guides de développement). Toute modification importante du code d'un
  sous-système doit s'accompagner de la mise à jour — ou de la suppression —
  du fichier correspondant.
- **`docs/archive/`** : journal historique du développement (comptes-rendus
  de phases et de sessions, plans exécutés, journaux d'implémentation de
  features livrées). Conservé pour mémoire, **ne pas utiliser comme référence
  sur le comportement actuel du code** — ces fichiers décrivent le code tel
  qu'il était au moment de leur rédaction.

## Pour les agents IA

- Ne pas créer de nouveaux journaux de session ni de comptes-rendus
  d'implémentation à la racine de `docs/`. Si une note de conception est
  vraiment utile, la rédiger comme documentation pérenne (description de
  l'état actuel, sans « ce qui a été fait ») ou la placer dans
  `docs/archive/` si elle est essentiellement historique.
- Avant de se fier à un fichier de `docs/`, vérifier qu'il n'est pas
  contredit par le code — le code reste la source de vérité.
- Les fichiers de `docs/archive/` ne doivent pas être lus pour comprendre
  le comportement actuel, sauf recherche historique explicite.

## Tri de décembre 2026

Le dossier a été trié en décembre 2026 : les documents d'architecture ont
été conservés ici après vérification que leurs références au code existent
encore ; les journaux de développement ont été déplacés dans `archive/` ;
une douzaine de journaux de débogage de bugs corrigés et de documents
contredisant le code actuel ont été supprimés (récupérables dans
l'historique git si besoin).
