# Détails d'une géocache - Documentation technique

## Vue d'ensemble

La **page de détails d'une géocache** est l'onglet central de GeoApp pour consulter et manipuler une cache : statistiques, coordonnées (originales / corrigées), description (originale / modifiée / traduite), indices, images, waypoints, checkers, résumé des logs récents et statut d'archive. Elle sert aussi de point de lancement vers les outils d'analyse (Formula Solver, Plugin Executor, Metasolver, atelier de grilles) et vers les chats IA (chat dédié, chat libre, analyse d'images).

Tout est concentré dans l'extension Theia `zones` :

```text
frontend/theia-extensions/zones/src/browser/geocache-details-*
```

Le code est organisé selon une séparation stricte **rendu / état / métier / HTTP** : un widget Theia détient l'état et orchestre, une vue React purement présentationnelle affiche, des contrôleurs portent le métier (sans dépendance à l'UI Theia) et un service encapsule les appels HTTP.

Particularité notable : le widget est **multi-instances** (un onglet par géocache), géré par `GeocacheTabsManager`, alors que les contrôleurs et services sont des **singletons** partagés entre toutes les instances.

## Architecture

### Fichiers frontend

| Fichier | Rôle |
|---|---|
| `geocache-details-widget.tsx` | `ReactWidget` Theia (`StatefulWidget`). Détient tout l'état, orchestre les actions, écoute les événements (DOM + service inter-widgets), et délègue le rendu à `GeocacheDetailsView`. ~1300 lignes : c'est le chef d'orchestre. |
| `geocache-details-view.tsx` | Composant React **sans état** : assemble les sections dans l'ordre et applique l'overlay de rechargement. Contient les wrappers `React.memo` des composants feuilles coûteux. |
| `geocache-details-sections.tsx` | Composants présentationnels du header et des sections (overview, indices, checkers) + helpers de rendu (étoiles, attributs, badges d'archive et de découverte). |
| `geocache-section.tsx` | Carte commune des sections : `GeocacheSection` (cadre, ligne de titre, résumé, actions, repli) et `SectionTitle` (chevron + intitulé en un seul bouton). Styles `.geoapp-gcd-section*` dans `style/geocache-details-header.css`. |
| `geocache-details-types.ts` | DTO et types partagés (`GeocacheDto`, `GeocacheWaypoint`, `GeocacheChecker`, `DescriptionVariant`, `WaypointPrefillPayload`…). |
| `geocache-details-service.ts` | Client HTTP (via `BackendApiClient`) : description, coordonnées, waypoints, statut solved, contenu traduit, archive, workflow chat, résumé des logs. |
| `geocache-details-content-controller.ts` | Logique de contenu pure : choix description effective (original/modifié), décodage ROT13 des indices, extraction du contenu cherchable (recherche in-page). |
| `geocache-details-preferences-controller.ts` | Lecture/écriture typée des préférences `geoApp.*` (variante par défaut, ROT13, mode d'ouverture des liens/checkers, options galerie d'images & OCR…). |
| `geocache-details-archive-controller.ts` | Statut d'archive (`synced` / `needs_sync` / `none` / `loading`) et synchronisation. |
| `geocache-details-chat-controller.ts` | Construction des contextes de chat IA (dédié, libre, images) et résolution du profil/workflow effectif. |
| `geocache-details-translation-controller.ts` | Traduction IA (description seule ou tout le contenu) via `LanguageModelService`, puis persistance des overrides. |
| `geocache-details-navigation-controller.ts` | Navigation inter-widgets par événements DOM (ouverture logs / éditeur de log / notes) et (dé)activation de la carte associée. |
| `geocache-details-notes-controller.ts` | Comptage des notes + auto-sync de la note perso GC.com (selon préférence). |
| `geocache-details-header-actions.ts` | Registre d'actions de header extensibles via `ContributionProvider` (ex. action EarthCache). |
| `geocache-coordinates-editor.tsx` | Éditeur des coordonnées (composant autonome). Le statut de résolution se change depuis le badge du header. |
| `geocache-description-editor.tsx` | Éditeur de description (bascule variante, édition, traduction) ; rendu HTML **sanitizé**. |
| `geocache-waypoints-editor.tsx` | Éditeur de waypoints (création/édition, projection, antipode, actions). |
| `geocache-images-panel.tsx` | Galerie d'images (stockage local, OCR, sélection pour chat) — composant le plus lourd. |
| `geocache-logs-summary.tsx` | Résumé compact des derniers logs. |

Chaîne de responsabilités :

```text
View (rendu) → Widget (état + orchestration) → Controllers (métier) → Service (HTTP) → BackendApiClient
```

La vue et les contrôleurs ne se connaissent pas ; ils communiquent uniquement via le widget.

### Injection de dépendances

`zones-frontend-module.ts` :

- `bind(GeocacheDetailsWidget).toSelf();` → **transient** : chaque `getOrCreateWidget` produit une nouvelle instance (un onglet = un widget).
- La `WidgetFactory` (`id = 'geocache.details.widget'`) crée le widget et lui attribue un `id` suffixé `#<instanceId>` pour permettre plusieurs onglets simultanés.
- Tous les contrôleurs et services (`GeocacheDetailsService`, `*Controller`, `GeoAppWidgetEventsService`, `BackendApiClient`…) sont liés `inSingletonScope()`.
- `GeocacheDetailsHeaderActionContribution` est exposé via `bindRootContributionProvider` (point d'extension du header).

## Modèle de données

### `GeocacheDto` (frontend)

Miroir de la géocache renvoyée par le backend (`GET /api/geocaches/<id>`). Champs principaux :

| Groupe | Champs |
|---|---|
| Identité | `id`, `gc_code`, `name`, `url`, `type`, `size`, `owner`, `owner_guid`, `status` |
| Difficulté | `difficulty`, `terrain`, `favorites_count`, `logs_count`, `placed_at`, `attributes[]` |
| Coordonnées | `latitude`, `longitude`, `coordinates_raw`, `is_corrected`, `original_*` |
| Description | `description_html`, `description_raw`, `description_override_html`, `description_override_raw`, `description_override_updated_at` |
| Indices | `hints`, `hints_decoded`, `hints_decoded_override`, `hints_decoded_override_updated_at` |
| Résolution | `solved` (`not_solved` / `in_progress` / `solved`), `found`, `found_date` |
| Relations | `waypoints[]`, `checkers[]`, `images[]`, `zone_id` |

Notion clé de **variante de description** (`DescriptionVariant`) :

- `original` : `description_html` (sinon `description_raw` converti en HTML).
- `modified` : `description_override_html` (sinon `description_override_raw`).

La présence d'`override_*` indique qu'une version modifiée existe (édition manuelle **ou** traduction IA). Même logique pour les indices (`hints_decoded_override`) et les notes de waypoints (`note_override`).

## API backend consommée

Routes appelées par la page (via `GeocacheDetailsService` et `GeocachesService`, toutes en `credentials: 'include'`) :

| Méthode | Route | Usage |
|---|---|---|
| GET | `/api/geocaches/<id>` | Charge le `GeocacheDto` complet. |
| POST | `/api/geocaches/<id>/refresh` | Re-scrape la géocache depuis GC.com. |
| PUT | `/api/geocaches/<id>/coordinates` | Met à jour les coordonnées corrigées. |
| POST | `/api/geocaches/<id>/reset-coordinates` | Réinitialise les coordonnées. |
| POST | `/api/geocaches/<id>/push-corrected-coordinates` | Pousse les coordonnées corrigées vers GC.com. |
| POST | `/api/geocaches/pending-pushes/retry` | Retente les envois automatiques de coordonnées en échec — tous, ou ceux d'une cache via `{'geocache_id': N}`. |
| PUT | `/api/geocaches/<id>/solved-status` | Met à jour le statut de résolution. |
| PUT | `/api/geocaches/<id>/description` | Enregistre la description modifiée. |
| POST | `/api/geocaches/<id>/reset-description` | Réinitialise la description. |
| PUT | `/api/geocaches/<id>/translated-content` | Enregistre description + indices + notes traduits. |
| POST/PUT | `/api/geocaches/<id>/waypoints[/<wid>]` | Crée / met à jour un waypoint. |
| DELETE | `/api/geocaches/<id>/waypoints/<wid>` | Supprime un waypoint. |
| POST | `/api/geocaches/<id>/waypoints/<wid>/push-coordinates` | Pousse les coords d'un waypoint vers GC.com. |
| POST | `/api/geocaches/<id>/set-corrected-coords/<wid>` | Définit un waypoint comme coords corrigées. |
| GET | `/api/geocaches/<id>/logs/recent-summary?count=<n>` | Résumé des derniers logs. |
| GET | `/api/geocaches/<id>/owner-link[?refresh=1]` | Pseudo + GUID du propriétaire (rattrapage à la demande). |
| GET | `/api/geocaches/<id>/images` | Liste des images (pour le chat libre). |
| GET | `/api/archive/<gc>/status` | Statut d'archive. |
| POST | `/api/archive/<gc>/sync` | Synchronise l'archive. |
| POST | `/api/plugins/workflow/resolve` | Prévisualise le workflow/profil de chat IA. |

## Envoi automatique des coordonnées corrigées vers GC.com

Piloté par la préférence `geoApp.geocache.autoPushCorrectedCoordinates` (section « Geocaching.com », défaut `off`) :

- `off` : rien d'automatique, l'envoi reste manuel (bouton « Envoyer vers GC.com ») ;
- `on-correction` : envoi dès que les coordonnées corrigées sont définies ou modifiées — les deux chemins déclencheurs sont `PUT /coordinates` (édition manuelle), `set-corrected-coords/<wid>` (depuis un waypoint, y compris les coordonnées cliquables du carnet) ;
- `on-solved` : envoi au passage du statut à `solved` uniquement (`in_progress` ne déclenche rien).

**Mécanique** (`services/corrected_coordinates_push.py`) : l'endpoint de mutation tente l'envoi après commit et inclut un champ `auto_push` dans sa réponse (`attempted`/`ok`/`error`/`will_retry`) — les widgets le traduisent en notification via `describeAutoPushOutcome` (`auto-push-report.ts`, pur et testé).

**Échec mémorisé et retry** : tout échec (réseau, session expirée) est enregistré dans la table `pending_coordinate_push` — **une seule ligne par cache** : une nouvelle correction met à jour les coordonnées à envoyer au lieu d'empiler des demandes. Les retries :

- au **démarrage** : `PendingCoordinatePushStartupContribution` sweep toutes les demandes dès que le backend est joignable (transition de connectivité ou essai différé de 5 s — le client est optimiste, une cache joignable d'emblée ne produit pas de transition) ;
- à l'**ouverture d'une fiche** : retry de la demande de cette cache, fire-and-forget — les coordonnées locales sont déjà correctes, donc pas de rechargement ;
- un **succès** (push direct ou retry) efface la demande ; une cache **sans coordonnées corrigées** au moment du retry (reset ou suppression) voit sa demande abandonnée silencieusement (`dropped`) ;
- les coordonnées retentées sont celles **actuelles** de la cache, pas le snapshot de l'échec.

Un envoi réussi qui n'était pas automatique (bouton manuel) efface également la demande en attente le cas échéant.

## Cycle de vie & multi-instances

`GeocacheTabsManager.openGeocacheDetails()` :

1. cherche un onglet existant pour la géocache (ou recycle un onglet selon la logique « smart replace ») ;
2. à défaut, crée un widget via `widgetManager.getOrCreateWidget(GeocacheDetailsWidget.ID, { instanceId })` ;
3. appelle `widget.setGeocache({ geocacheId, name })` puis attache et active l'onglet.

`setGeocache()` réinitialise l'état spécifique à la cache (`notesCount`, `archiveStatus`, résumé des logs…), met à jour le titre de l'onglet, (ré)arme le timer d'interaction, puis lance `load()`.

**Persistance d'état** (`StatefulWidget`) : `storeState()` sérialise `{ geocacheId, lastAccessTimestamp }` ; `restoreState()` rappelle `setGeocache()` au redémarrage de l'application.

## État du widget & flux de chargement

### État principal

Données : `geocacheId`, `data: GeocacheDto`, `notesCount`, `logsSummaryEntries[]`, `logsSummaryTotalCount`, `archiveStatus`, `archiveUpdatedAt`.
Variante d'affichage : `descriptionVariant`, `descriptionVariantGeocacheId`.
Flags : `isLoading`, `isSavingWaypoint`, `isTranslatingDescription`, `isTranslatingAllContent`, `isSyncingArchive`, `isLogsSummaryLoading`, `isChatRoutingPreviewLoading`.
Chat : `chatWorkflowPreview`, `chatProfilePreview`, `chatProfileOverride`, `isChatProfileMenuOpen`, état du dialogue de chat libre.

`this.update()` (de `ReactWidget`) re-rend la vue après chaque mutation.

### `load()`

1. `isLoading = true` → `update()` (affiche l'overlay discret sur le contenu existant) ;
2. `await geocachesService.get()` → pose `data`, calcule la variante de description par défaut, met à jour le titre ;
3. `isLoading = false` → `update()` : l'overlay disparaît **dès** que les données principales sont là ;
4. lance **en parallèle** les chargements secondaires (notes, auto-sync GC.com, statut d'archive, preview de routage chat, résumé des logs). Leurs préfixes synchrones fusionnent en un seul rendu (conflation Lumino), puis chacun rafraîchit l'UI à son aboutissement (affichage progressif).

Les chargements secondaires portent une **garde anti-course** : si l'utilisateur change de géocache entre-temps (`this.geocacheId !== geocacheId` capturé), le résultat obsolète est ignoré.

## Sections de l'UI

L'ordre de rendu (`GeocacheDetailsView`) :

1. **Header** (`GeocacheDetailsHeader`) : titre, badges (**trouvée / non trouvée** — toujours affiché, vert avec la date de découverte si connue ; archivée / désactivée), **nom du propriétaire cliquable** (cf. « Menu du propriétaire »), barre d'actions :
   - menu déroulant **« Analyser »** (Formula Solver, Analyse page, Analyse code/Metasolver, Analyse plugins, Grilles, + actions contribuées) ;
   - **split-button Chat IA** affichant le profil effectif + menu de sélection de profil (`Auto`/`Fast`/`Strong`/`Web`/`Local`) ;
   - **Chat Libre** ;
   - groupe **Logs / Loguer / Notes** (avec compteur de notes) ;
   - menu **« ⋯ » Plus d'actions**, à droite de la barre collante : rafraîchir la géocache, ouvrir sur Geocaching.com, (re)synchroniser l'archive. Le bouton porte l'état « en cours » (icône animée) pendant un rafraîchissement ou une synchronisation.

   La **ligne d'info** sous la barre ne porte que deux raccourcis, sur l'info elle-même — le **code GC** ouvre la fiche Geocaching.com, la pastille **« Non archivée »** lance la synchronisation de l'archive : l'identité (code, type, D/T, propriétaire) puis les statuts (trouvée, résolution, archivée / désactivée, et « Non archivée » uniquement quand l'archive est à synchroniser).
2. **Overview** (`GeocacheOverviewSection`) : carte « Statistiques » (D/T en étoiles, taille, favoris, nombre de logs, date de pose, résumé des logs, attributs) + carte « Coordonnées » (`CoordinatesEditor`).
3. **Description** (`DescriptionEditor`) : bascule original/modifié, édition, traduction (FR / tout FR), rendu HTML **sanitizé**.
4. **Indices** (`GeocacheHintsSection`) : affichage codé/décodé (ROT13) avec bascule.
5. **Images** (`GeocacheImagesPanel`) : galerie, stockage local, OCR, sélection pour chat.
6. **Waypoints** (`WaypointsEditorWrapper`) : CRUD, projection/antipode, push GC.com, définir comme coords corrigées. Par ligne, deux actions visibles (éditer, définir comme coords corrigées) et un menu « ⋯ » (dupliquer, envoyer vers GC.com, puis supprimer, séparé). Le formulaire d'édition s'ouvre sous la ligne concernée ; celui d'un nouveau waypoint, au-dessus du tableau.
7. **Checkers** (`GeocacheCheckersSection`) : liens vers les checkers, menu contextuel d'ouverture (même groupe / nouveau groupe / fenêtre externe), avertissement spécifique GeoCheck (captcha).

### Habillage commun des sections

Toutes les sections de la fiche partagent la même carte, `GeocacheSection` (`geocache-section.tsx`) :

- **titre** : chevron et intitulé forment un seul bouton de repli quand `sectionId` et `onSectionCollapsedChange` sont fournis ; sinon simple intitulé (Statistiques, Coordonnées) ;
- **`meta`** : résumé ou contrôles accolés au titre, visibles même section repliée (bascule de version de la description) ;
- **`actions`** : alignées à droite, masquées quand la section est repliée ;
- **`keepMounted`** : le contenu reste monté (`display: none`) au repli, pour les sections à état interne (waypoints en cours d'édition) ;
- **`collapseDisabled`** : repli interdit (description en cours d'édition ou de traduction).

Deux sections gardent leur propre structure d'en-tête et ne reprennent que les classes : la galerie (`.geoapp-gcd-section` sur sa racine + `SectionTitle`) et les trackables. Ces derniers servent aussi dans l'éditeur de logs : la prop `card` choisit la carte commune, sinon le cadre compact `.geoapp-gc-trackables--compact`.

## Fonctionnalités transverses

### Menu du propriétaire

Le pseudo affiché dans l'en-tête (`Par <pseudo>`) ouvre un menu contextuel (clic
gauche, clic droit ou Entrée) avec deux entrées, toutes deux ouvertes **hors de
GeoApp**, dans un onglet du navigateur :

| Entrée | URL |
|---|---|
| Envoyer un message à propos de `<GC>` | `https://www.geocaching.com/account/messagecenter?recipientId=<guid>&gcCode=<GC>` |
| Ouvrir sa fiche | `https://www.geocaching.com/p/?guid=<guid>`, ou `…/p/?u=<pseudo>` à défaut de GUID |

Geocaching.com manipule deux identifiants : le **pseudo**, qui suffit pour la
fiche publique, et le **GUID**, seule clé acceptée par le centre de messages.
Le GUID est lu sur le listing au scrape — lien `#lnkMessageOwner`
(`recipientId`), sinon lien de profil du bloc `#ctl00_ContentBody_mcd1`
(`guid`) — et stocké dans `geocache.owner_guid`. On ne balaie pas le reste de
la page : les auteurs de logs y ont aussi des liens `/p/?guid=`.

**Rattrapage des géocaches importées avant cette colonne** : elles n'ont pas de
GUID en base. À l'ouverture du menu (et non au clic sur l'entrée), le widget
appelle `GET /api/geocaches/<id>/owner-link` ; le backend relit alors le seul
bloc propriétaire du listing, le mémorise, et le sert depuis la base aux appels
suivants. Résoudre **avant** le clic est indispensable : un `window.open` après
un `await` sort du geste utilisateur et serait bloqué par le navigateur. Pendant
la résolution, l'entrée « message » affiche `Recherche du profil...` et reste
désactivée ; si le listing ne porte aucun GUID (propriétaire n'acceptant pas les
messages), elle le reste avec la mention `Message indisponible`, l'ouverture de
la fiche restant possible via le pseudo.

Construction des URL centralisée dans `geocaching-owner-links.ts`
(`buildOwnerProfileUrl`, `buildOwnerMessageUrl`, `openExternalUrl`).

### Traduction IA

`GeocacheDetailsTranslationController` utilise `LanguageModelService` (agent `GeoAppTranslateDescriptionAgentId`) pour traduire :

- **la description seule** (`translateDescription`) : conserve le HTML, ne traduit que le texte ;
- **tout le contenu** (`translateAllContent`) : description + indices + notes de waypoints, renvoyé en JSON structuré.

Le résultat est nettoyé (`sanitizeTranslatedHtml` retire les blocs `<think>`/`<analysis>`) puis persisté en overrides ; la variante bascule sur `modified`. Si des overrides existent déjà, une `ConfirmDialog` demande confirmation avant écrasement.

La langue cible vient de la préférence `geoApp.translation.targetLanguage` (catégorie
*Intelligence artificielle*, section *Traduction*, défaut « Français »), déclarée dans
`shared/preferences/geo-preferences-schema.json` — elle est donc éditable dans la page
Préférences et connue d'`@Aide`. Elle n'a rien à voir avec la traduction des **logs**, qui a ses
propres réglages dans la catégorie *Logs* (voir `docs/LOGS_SYSTEM_TECHNICAL.md` § 13).

Les deux prompts (chunk de description, puis indices + notes de waypoints) reçoivent le **lexique
géocaching** : les termes du jargon repérés dans le texte brut du morceau à traduire, avec la
consigne qui s'applique à chacun. La détection est refaite pour chaque chunk, puisque c'est chunk
par chunk que le prompt part. Voir `documentation/lexique-geocaching-technique.md`.

### Chat IA

`GeocacheDetailsChatController` :

- `resolveRoutingPreview()` interroge `/api/plugins/workflow/resolve` pour prévisualiser le **workflow** et en déduire le **profil effectif** (selon les préférences `geoApp.chat.*`). L'utilisateur peut forcer un profil via le menu (`chatProfileOverride`).
- `openGeocacheChat` / `openFreeChat` / `openImagesChat` construisent le contexte et émettent une requête d'ouverture de chat (événement DOM consommé par l'extension chat).

### Statut d'archive

`GeocacheDetailsArchiveController` mappe la réponse backend en `synced` / `needs_sync` / `none`. L'entrée « Synchroniser l'archive » du menu « ⋯ » déclenche `forceSyncArchive()` ; seul l'état `needs_sync` reste affiché en permanence, par la pastille cliquable « Non archivée » de la ligne d'info, qui déclenche la même action.

### Navigation inter-widgets

`GeocacheDetailsNavigationController` émet des `CustomEvent` DOM (`open-geocache-logs`, `open-geocache-log-editor`, `open-geocache-notes`) et (ré)active/ferme la **carte associée** (`geoapp-map-geocache-<id>` dans la zone `bottom`) au gré de l'activation/fermeture de l'onglet.

### Événements écoutés / émis

| Sens | Événement | Effet |
|---|---|---|
| Écoute (DOM) | `geoapp-plugin-add-waypoint` | Pré-remplit ou auto-sauvegarde un waypoint issu d'un plugin. |
| Écoute (DOM) | `geoapp-geocache-coordinates-updated` | Recharge si la cache concernée. |
| Écoute (service) | `GeoAppWidgetEventsService.onDidChangeGeocache` | Recharge si `event.geocacheId === this.geocacheId`. |
| Émet (service) | `notifyGeocacheChanged({ reason, source: 'details' })` | Après création/suppression de waypoint, mise à jour des coords corrigées ou du statut. |
| Émet (DOM) | `geoapp-geocache-tab-interaction` | Signale clic / scroll / temps minimum d'ouverture (logique « smart replace » des onglets). |
| Émet (DOM) | `geoapp-geocache-images-updated` | Après rafraîchissement, pour réactualiser les galeries. |

## Performance (rendu React)

Le widget est un `ReactWidget` : chaque `update()` re-rend tout l'arbre. Plusieurs optimisations rendent ce coût négligeable hors changement réel de données :

- **Composants feuilles mémoïsés** (`React.memo` dans `geocache-details-view.tsx`) : `CoordinatesEditor`, `DescriptionEditor`, `GeocacheImagesPanel` (le plus lourd), `WaypointsEditorWrapper`. Comme les props sont passées en spread, `memo` compare chaque **valeur** individuellement (l'identité de l'objet de props n'a pas d'importance).
- **Références de callbacks stables** : le widget expose des champs-flèches `readonly` (`handleSaveCoordinates`, `handleSaveWaypoint`, `handleThumbnailSizeChange`…) au lieu de fermetures recréées à chaque `render()`. C'est la condition pour que `memo` court-circuite.
- **Cache de `hiddenDomains`** : le getter de préférence reconstruit un tableau à chaque appel (référence instable) ; `getStableHiddenDomains()` ne le recalcule que si le texte source change.
- **Rendu progressif sans démontage** : pendant un rechargement, le contenu existant reste monté (préservation du scroll), atténué et coiffé d'un badge « Mise à jour… » ; seul le **tout premier** chargement affiche un « Chargement… » plein écran.
- **Batching des `update()`** : `load()` masque l'overlay dès l'arrivée des données principales puis lance les chargements secondaires en parallèle ; leurs rendus initiaux fusionnent (conflation Lumino). Un `load()` passe d'une dizaine de rendus à ~2 + les rendus progressifs nécessaires.
- **Sanitisation mémoïsée** : `DOMPurify.sanitize` de la description est encapsulé dans un `useMemo` (clé : le HTML effectif).

## Sécurité

- **Sanitisation XSS de la description** : le HTML provient de geocaching.com (contenu tiers non maîtrisé) et est injecté via `dangerouslySetInnerHTML`. Il est systématiquement nettoyé par `DOMPurify` (`@theia/core/shared/dompurify`) avant injection — scripts, handlers `on*` et URLs `javascript:` neutralisés ; images, liens et mise en forme conservés.
- **Liens externes** : la description intercepte les clics sur les `<a>` pour les ouvrir selon la préférence (`new-tab` / `new-window`), et les checkers offrent un choix explicite (même groupe / nouveau groupe / fenêtre externe). Les liens du propriétaire sortent toujours vers le navigateur (`noopener,noreferrer`) : le centre de messages de Geocaching.com ne fonctionne pas dans le mini-navigateur intégré.

## UX & accessibilité

- **Indicateur de rechargement discret** : pas de flash ni de perte de scroll lors des rechargements déclenchés par une action.
- **Barre d'outils en panneau étroit** : la barre collante est un conteneur CSS (`.geoapp-gcd-toolbar-sticky`). Sous 780 px de large, Chat libre / Logs / Loguer / Notes passent en icône seule ; sous 560 px, Analyser et Chat IA aussi (badge de profil masqué). Les libellés restent lus par les lecteurs d'écran et chaque bouton garde son infobulle.
- **Menus cohérents** : « Analyser », « profil de chat », « statut de résolution » et « ⋯ » se ferment au clic extérieur **et** à la touche **Échap**, via le hook commun `useMenuDismiss` (`geocache-details-sections.tsx`).
- **Accessibilité des menus** : déclencheurs avec `aria-haspopup='menu'` + `aria-expanded` ; conteneurs `role='menu'` ; items `role='menuitem'` / `role='menuitemradio'` (`aria-checked`) focusables (`tabIndex`), activables au clavier (Enter/Espace), `aria-disabled` si désactivés.
- **Boutons icône-seule** (`⋯`, chevrons, actions des waypoints) : `aria-label` explicite ; icônes décoratives marquées `aria-hidden='true'`.
- **Un seul jeu d'icônes** : la fiche utilise les **codicons** partout (ni emoji ni caractère Unicode en guise d'icône). Deux exceptions assumées en Font Awesome : la barre de mise en forme de l'éditeur de description (les codicons n'ont ni souligné, ni alignements, ni retrait de lien) et les composants partagés avec d'autres widgets (`LogsRecentSummary` et ses icônes de type de log, `EmptyState`). Les notes D/T sont des étoiles codicon (`star-full` / `star-half` / `star-empty`) suivies de la valeur chiffrée.
- **Confirmations** : suppression de waypoint, push vers GC.com, écrasement d'overrides par traduction et stockage local des images passent par une `ConfirmDialog`.
- **Couleurs thémisées** : usage des variables `var(--theia-*)` pour rester lisible en thème clair comme sombre.

## Points d'attention

- Le widget est **transient** (par onglet) ; ne pas y stocker d'état devant survivre à la fermeture autrement que via `storeState()/restoreState()`.
- Les gardes anti-course sont nécessaires car les contrôleurs sont des **singletons** partagés : capturer `geocacheId` localement avant tout `await` dont le résultat mute l'instance.
- Les overrides (`description_override_*`, `hints_decoded_override`, `note_override`) reflètent une modification manuelle **ou** une traduction IA : ils ne sont pas distinguables côté DTO.
- La sanitisation préserve les images en `data:`/URL : elle ne filtre pas le contenu visuel, seulement le HTML dangereux.
- Le rendu mémoïsé suppose que `this.data` est **réassigné** (nouvelle référence) lors d'un changement ; les mutations en place sans `update()` ou sans nouvelle référence ne déclencheront pas de re-rendu des composants mémoïsés.
- La preview de routage chat et le résumé des logs sont « best-effort » : leurs échecs sont seulement journalisés (pas de toast d'erreur).

## Références code

- Widget & vue
  - `frontend/theia-extensions/zones/src/browser/geocache-details-widget.tsx`
  - `frontend/theia-extensions/zones/src/browser/geocache-details-view.tsx`
  - `frontend/theia-extensions/zones/src/browser/geocache-details-sections.tsx`
  - `frontend/theia-extensions/zones/src/browser/geocache-details-types.ts`
- Contrôleurs
  - `geocache-details-content-controller.ts`, `geocache-details-preferences-controller.ts`
  - `geocache-details-archive-controller.ts`, `geocache-details-chat-controller.ts`
  - `geocache-details-translation-controller.ts`, `geocache-details-navigation-controller.ts`
  - `geocache-details-notes-controller.ts`, `geocache-details-header-actions.ts`
- Service & HTTP
  - `geocache-details-service.ts`, `geocaches-service.ts`, `backend-api-client.ts`
  - `geocaching-owner-links.ts` (URL profil / centre de messages du propriétaire)
- Éditeurs & panneaux
  - `geocache-coordinates-editor.tsx`, `geocache-description-editor.tsx`
  - `geocache-waypoints-editor.tsx`, `geocache-images-panel.tsx`, `geocache-logs-summary.tsx`
- Intégration
  - `geocache-tabs-manager.ts` (multi-instances), `geoapp-widget-events-service.ts` (événements inter-widgets)
  - `zones-frontend-module.ts` (bindings DI & WidgetFactory)
