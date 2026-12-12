# geoapp-ui

Composants et styles partagés de l'interface GeoApp : boutons, champs, badges,
barres d'outils, menus contextuels, dialogues et vues d'état (vide, chargement,
erreur) cohérents avec le thème Theia actif.

## Utilisation

```tsx
import { Button, IconButton, SearchInput, Badge, Toolbar,
         EmptyState, LoadingState, ErrorState } from 'geoapp-ui';
```

Les extensions déclarent la dépendance `"geoapp-ui": "1.76.200"` dans leur
`package.json` et une référence `{ "path": "../geoapp-ui" }` dans leur
`tsconfig.json` quand elles se construisent avec `tsc -b`.

## Styles

La feuille `src/browser/style/ui.css` est importée **une seule fois**, au début
du module frontend du produit
(`theia-extensions/product/src/browser/theia-ide-frontend-module.ts`), avant la
CSS propre au produit. Elle n'est volontairement pas importée depuis
`index.ts` afin que le module reste chargeable dans un test Node.

## Conventions de thème

Les tokens `--geoapp-*` sont posés sur `body` (comme les variables Theia, que
les thèmes peuvent y surcharger). Ne pas coder de couleur en dur : passer par
`--geoapp-*` ou les variables `--theia-*` correspondantes. Préfixer les classes
`geo-ui-` (composants partagés) et `geoapp-` (spécifique à une vue) ; éviter
tout restyle global.

## Build

```
yarn workspace geoapp-ui build   # tsc -b → lib/
```

Le script `prepare` le reconstruit automatiquement lors d'un `yarn install`.
