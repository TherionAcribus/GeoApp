# Notes - Documentation technique

## Vue d'ensemble

Le systeme de Notes permet d'attacher du texte libre (au format **Markdown**, cf. section dediee) a une geocache. Il distingue **deux familles** de notes :

1. **Notes applicatives** (locales, stockees en base GeoApp) : notes saisies par l'utilisateur ou ajoutees par des plugins/agents (ex. EarthCoach). Chaque note a un `source` (`user` ou `earthcoach`) et un `note_type` — simple `user`/`system` a l'origine, elles forment depuis le **carnet de resolution** (`clue`, `calculation`, `result`, `hypothesis*`, cf. section dediee).
2. **Note personnelle Geocaching.com** : la "personal cache note" d'une geocache sur GC.com. Elle est unique par cache, importable (scraping de la page) et reenvoyable (API GC.com). Elle est mise en cache cote GeoApp sur la geocache elle-meme.

La fonctionnalite couvre le CRUD des notes applicatives, l'import de la note GC.com, et le push d'une note applicative vers la note GC.com (avec gestion de conflit).

Cote frontend, l'extension concernee est `zones` :

```text
frontend/theia-extensions/zones/src/browser/geocache-notes-*
```

Cote backend (Flask) :

```text
backend/gc_backend/blueprints/notes.py
backend/gc_backend/services/geocaching_personal_notes.py
```

## Architecture

### Fichiers frontend

| Fichier | Role |
|---|---|
| `geocache-notes-widget.tsx` | `ReactWidget` Theia. Detient tout l'etat (notes, note GC.com, flags de chargement, edition en cours), orchestre les actions et appelle le controller. Rend une `GeocacheNotesView` purement presentationnelle. |
| `geocache-notes-view.tsx` | Composant React **sans etat** (props in / callbacks out). Contient le sous-composant memoise `NoteItem` et tous les styles. |
| `geocache-notes-controller.ts` | Couche metier sans dependance Theia UI. Expose le CRUD, l'import GC.com, et la logique de push avec resolution de conflit (`append` / `replace` / `cancel`). Lit la preference d'auto-sync. |
| `geocache-notes-service.ts` | Client HTTP (via `BackendApiClient`). Mappe chaque action sur un endpoint backend. |
| `geocache-notes-types.ts` | DTO et types partages (`GeocacheNoteDto`, reponses d'API, inputs). |
| `geocache-notes-markdown-editor.tsx` | `NotesMarkdownEditor` : zone de saisie Markdown autonome (barre d'outils + textarea + apercu). Utilisee par les trois surfaces d'edition (nouvelle note, edition de note, note GC.com). |
| `resolution-notes.ts` | Vocabulaire du carnet : types et labels (`noteKind`), categories de filtrage (`categoryOf`, `CATEGORIES`), types saisissables (`USER_CREATABLE_TYPES`), statuts d'hypothese (`isHypothesisType`, `statusLabel`), recherche accent-insensible (`noteMatchesQuery`). Pur, sans dependance UI. |
| `geocache-note-preview.tsx` | Apercu depliable des notes sous le header de la fiche : compteur issu des extras (`notes_count`/`has_personal_note`), contenu fetche paresseusement au premier depliage. Le Markdown est rendu (`renderLogMarkdown`, comme le panneau) avec l'icone propre a chaque type ; l'extrait est coupe en hauteur (`max-height`), line-clamp ne bornant pas les blocs imbriques du rendu. |
| `geocache-details-notes-controller.ts` | Pendant cote fiche : chargement du compteur de notes et auto-sync GC.com quand la preference est `onDetailsOpen`. |
| `note-coordinates.ts` | Detection et formatage de coordonnees GPS dans le texte des notes (DDM/DMS cardinaux), pur et teste. Voir « Coordonnees cliquables ». |
| `note-coordinate-menu.tsx` | Menu contextuel des coordonnees cliquables, partage entre le carnet et le carnet global. |
| `note-image-picker.tsx` | Selecteur modal d image pour les notes (galerie en vignettes + upload). |
| `note-image-url.ts` | Resolution des chemins relatifs d images vers l origine du backend (registre module-level). |
| `note-image-url-contribution.ts` | Enregistre la resolution au demarrage, adossee a `BackendApiClient`. |
| `geocache-global-notes-view.tsx` | Vue du carnet global (onglet « Toutes les caches ») : filtres, liste, navigation. |
| `global-notes-filter.ts` | Filtrage et tri du carnet global, pur et teste (`tests/global-notes-filter.test.ts`). |

Separation des responsabilites : **View** (rendu) -> **Widget** (etat + orchestration) -> **Controller** (metier) -> **Service** (HTTP). Le controller et la view ne dependent pas l'un de l'autre.

### Fichiers backend

| Fichier | Role |
|---|---|
| `blueprints/notes.py` | Blueprint Flask. CRUD des notes applicatives + endpoints de sync GC.com (import / push). |
| `services/geocaching_personal_notes.py` | `GeocachingPersonalNotesClient` : lecture de la note perso (scraping HTML de la page cache) et ecriture (`SetUserCacheNote`). |
| `geocaches/models.py` | Modeles `Note`, `GeocacheNote` (table de liaison) et champs `gc_personal_note*` sur `Geocache`. |

## Modele de donnees

### Backend

`Note` (table `note`) :

| Colonne | Type | Notes |
|---|---|---|
| `id` | Integer (PK) | |
| `content` | Text (not null) | |
| `note_type` | String(50) (not null) | `user`, `system`, `clue`, `calculation`, `result`, `hypothesis`, `hypothesis_validated`, `hypothesis_rejected` (liste blanche `_ALLOWED_NOTE_TYPES`) |
| `source` | String(50) (not null, def. `user`) | `user` ou `earthcoach` uniquement (`_ALLOWED_NOTE_SOURCES`) |
| `source_plugin` | String(100) (nullable) | plugin emetteur eventuel |
| `created_at` / `updated_at` | DateTime UTC | `updated_at` auto via `onupdate` |

`GeocacheNote` (table `geocache_note`) : liaison **N-N** entre `geocache` et `note` (`geocache_id` + `note_id` en cle primaire composite, `added_at`). Une note peut donc etre liee a plusieurs geocaches. Porte aussi `pinned_at` (DateTime nullable) : l epinglage est une propriete **de la liaison**, pas de la note — une note liee a deux caches est epinglee independamment sur chacune. NULL = non epinglee ; la date sert d ordre parmi les epinglees.

`Geocache` (champs lies a la note GC.com) :

| Colonne | Sens |
|---|---|
| `gc_personal_note` | Dernier texte connu de la note perso GC.com (cache local). |
| `gc_personal_note_synced_at` | Date du dernier **import** depuis GC.com. |
| `gc_personal_note_last_pushed_at` | Date du dernier **envoi** vers GC.com. |

### Frontend (DTO)

`GeocacheNoteDto` : `{ id, content, note_type, source, source_plugin?, created_at, updated_at, pinned? }` (miroir de `Note.to_dict()` + drapeau d epinglage de la liaison — absent des reponses de creation/mise a jour, qui n ont pas le contexte de la liaison).

`GeocacheNotesApiResponse` (reponse du GET liste) : `{ geocache_id, gc_code, name, gc_personal_note, gc_personal_note_synced_at, gc_personal_note_last_pushed_at, notes: GeocacheNoteDto[] }`.

## API backend

Toutes les routes renvoient du JSON. Les erreurs serveur sont `500 { error }`.

| Methode | Route | Role |
|---|---|---|
| GET | `/api/notes` | Carnet global : toutes les notes avec le contexte de leur geocache (code, nom, zone, statut de resolution), plus recentes d'abord. |
| GET | `/api/geocaches/<geocache_id>/notes` | Liste les notes applicatives (**epinglees en tete**, puis `created_at DESC`) + etat de la note GC.com. |
| POST | `/api/geocaches/<geocache_id>/notes` | Cree une note applicative et la lie a la cache. |
| PUT | `/api/notes/<note_id>` | Modifie une note (contenu / type). **Notes `source == user` uniquement.** |
| DELETE | `/api/notes/<note_id>` | Supprime la note et ses liaisons. |
| PUT | `/api/geocaches/<geocache_id>/notes/<note_id>/pin` | Epingle/desepingle la note pour cette cache (`{"pinned": bool}`). Metadonnee d organisation : pas de snapshot de revision ni de sync archive. |
| POST | `/api/geocaches/<geocache_id>/notes/sync-from-geocaching` | Importe la note perso GC.com (scraping) et met a jour le cache local. |
| GET | `/api/geocaches/<geocache_id>/notes/export` | Export JSON du carnet de la cache (piece jointe `carnet-<GC_CODE>-<date>.json`). |
| GET | `/api/notes/export` | Export JSON global : toutes les caches ayant des notes ou une note perso GC.com. |
| POST | `/api/notes/import` | Import par lot au format `geoapp-carnet-export` — additif, jamais destructeur. Renvoie le rapport d'import. |
| POST | `/api/notes/<note_id>/sync-to-geocaching?geocacheId=<id>` | Pousse une note `user` vers la note perso GC.com. |
| POST | `/api/geocaches/<geocache_id>/notes/sync-to-geocaching` | Pousse un contenu arbitraire vers la note perso GC.com, sans passer par une note applicative (edition directe, y compris vide pour effacer). |
| GET | `/api/geocaches/<geocache_id>/notes/history` | Liste les versions restaurables (note GC.com + notes du carnet), triees de la plus recente a la plus ancienne. |
| POST | `/api/notes/revisions/<revision_id>/restore` | Restaure un snapshot de note du carnet : met a jour la note si elle existe, la recree si elle a ete supprimee. |
| POST | `/api/geocaches/<geocache_id>/gc-note-history/<revision_id>/restore` | Renvoie une version archivee de la note GC.com vers Geocaching.com. |

### Details notables

- **Creation** (`POST .../notes`) : `content` requis (sinon `400`). `note_type` defaut `user`, `source` defaut `user` — `note_type` et `source` sont valides contre les listes blanches (`400` sinon). Apres commit, `ArchiveService.sync_from_geocache(geocache)` met a jour le snapshot d'archive. Reponse `201 { note, geocache_id }`.
- **Edition** (`PUT /api/notes/<id>`) : refusee si `note.source != 'user'` (`400 Only user notes can be edited`). Accepte un **PUT note_type seul** (transition de statut d'hypothese : le contenu n'est pas renvoye ni modifie). Un `note_type` invalide est rejete **avant** toute mutation : pas de modification partielle du contenu. Resynchronise l'archive de **toutes** les geocaches liees a la note.
- **Suppression** : retire d'abord les lignes `GeocacheNote` (liaisons) puis la `Note`. Reponse `{ deleted: true }`.
- **Import GC.com** : requiert `gc_code` (sinon `400`). Ecrit `gc_personal_note` + `gc_personal_note_synced_at`, puis resynchronise l'archive. **Echec de lecture GC.com -> `502` sans toucher a la base** (voir plus bas) : une page inaccessible n'est pas une note vide. **Cache de 5 minutes** : sans `?force=true`, un import effectue moins de 5 minutes plus tot renvoie la valeur en base (`cached: true`) sans requete HTTP vers GC.com. La comparaison normalise le fuseau horaire : SQLite rend une date naive (sans fuseau) qu'il faut traiter comme de l'UTC avant toute soustraction avec une date consciente.
- **Push GC.com** : `source == user` requis. `geocacheId` lu dans la query string ; a defaut, la premiere liaison de la note est utilisee. Le corps peut fournir un `content` final (cas `append`/`replace` resolu cote front) ; sinon le contenu de la note est envoye tel quel. Echec GC.com -> `502`. Succes -> ecrit `gc_personal_note` + `gc_personal_note_last_pushed_at`, puis resynchronise l'archive.

### Codes d'erreur courants

- `400` : `content` manquant / vide, note non editable (source != user), absence de `gc_code`.
- `404` : geocache ou note inconnue.
- `502` : echec de lecture ou d'ecriture sur Geocaching.com.

## Integration Geocaching.com

`GeocachingPersonalNotesClient` reutilise la session authentifiee centrale (`get_auth_service().get_session()`).

- **Lecture (`get_personal_note`)** : GET de la page publique `https://www.geocaching.com/geocache/<GC_CODE>`, puis extraction de la note par plusieurs strategies successives (tolerance aux evolutions du HTML) :
  1. nouveau design : `div#srOnlyCacheNote` / `button#viewCacheNote` ;
  2. ancien design : `<textarea ... cacheNote ...>` ;
  3. patterns JSON integres (`"cacheNote"`, `"UserCacheNote"`, `"PersonalCacheNote"`).
  Le texte est nettoye (suppression des balises, decodage des entites via `html.unescape` — toutes les entites en une passe, `&nbsp;` normalise en espace —, normalisation des espaces). Le repli JSON decode les echappements avec `json.loads` (qui preserve les accents, contrairement a `unicode_escape`). `None` signifie uniquement « page lue, pas de note dessus » ; tout echec de lecture (erreur reseau, HTTP non-200, `404`) leve `PersonalNoteFetchError` — jamais `None` — pour qu'un import rate ne soit pas confondu avec une note absente et n'efface pas le cache local.
- **Ecriture (`update_personal_note`)** : recupere un `userToken` (via `GeocachingLogsClient`), puis POST `https://www.geocaching.com/seek/cache_details.aspx/SetUserCacheNote` avec `{ dto: { et: <note>, ut: <token> } }`. Renvoie `{'ok': bool, 'error': str|None}` (convention de `GeocachingPushCoordinatesClient`). **Un HTTP 200 ne suffit pas** : une session expiree fait rediriger vers la page de connexion, ce qui se presente comme un 200 HTML trompeur alors que rien n'a ete enregistre. D'ou : redirections non suivies (`allow_redirects=False`), tout 3xx rejete, et toute reponse HTML (content-type ou corps commencant par `<`) consideree comme un echec — un page method ASP.NET repond du JSON en cas de succes. Le detail de l'erreur est remonte dans le 502 de l'API.

**Limite de 2500 caracteres** : la note personnelle GC.com est limitee a 2500 caracteres (`GC_PERSONAL_NOTE_MAX_CHARS`, cote backend dans `geocaching_personal_notes.py` et cote frontend dans `geocache-notes-types.ts`). Les deux endpoints de push **refusent** (`400`) tout contenu plus long, sans appel reseau — tronquer serait une perte silencieuse. Cote UI : compteur et bouton desactive dans l'editeur direct, et avertissement rouge dans le dialogue de conflit quand « Ajouter » ou « Remplacer » depasserait la limite. Les notes applicatives locales ne sont, elles, pas limitees.

Point d'attention : la lecture depend du **scraping** de la page ; un changement de structure GC.com peut casser l'extraction (d'ou les multiples fallbacks et le logging de diagnostic quand `cacheNote` est present mais non parse).

## Frontend : etat et flux

### Etat du widget

Le widget (`geocache-notes-widget.tsx`) detient notamment :

- contexte : `geocacheId`, `geocacheCode`, `geocacheName` ;
- donnees : `notes: GeocacheNoteDto[]`, `gcPersonalNote`, `gcPersonalNoteSyncedAt`, `gcPersonalNoteLastPushedAt` ;
- flags : `isLoading`, `isCreating`, `isSyncingFromGc`, `syncingNoteId` ;
- saisie : `newNoteContent`, `newNoteType` ;
- edition : `editingNoteId`, `editingContent`, `editingType` ;
- `loadRequestToken` : jeton d'annulation des chargements concurrents.

`this.update()` (de `ReactWidget`) re-rend la `View` apres chaque mutation d'etat.

### Selection d'une geocache

`setGeocache({ geocacheId, gcCode, name })` :
1. pose le contexte, `resetWidgetState()`, met a jour le titre de l'onglet ;
2. `loadNotes()` (asynchrone) ;
3. si la preference `geoApp.notes.gcPersonalNote.autoSyncMode === 'onNotesOpen'`, declenche un import GC.com **silencieux**.

`loadRequestToken` : `loadNotes()` incremente le jeton a chaque appel ; au retour, si le jeton ou le `geocacheId` ont change, le resultat est ignore. Cela evite qu'un chargement lent d'une cache precedente n'ecrase l'affichage de la cache courante.

### Preference d'auto-sync

`geoApp.notes.gcPersonalNote.autoSyncMode` (type `GcPersonalNoteAutoSyncMode`) :

| Valeur | Effet |
|---|---|
| `manual` (defaut) | Import GC.com uniquement via le bouton "Importer note GC.com". |
| `onNotesOpen` | Import automatique a l'ouverture du panneau Notes. |
| `onDetailsOpen` | Import declenche a l'ouverture de la fiche (cote details). |

### Push d'une note vers GC.com (resolution de conflit)

`GeocacheNotesController.syncUserNoteToGeocaching` :
1. note `user` requise ;
2. **import force** (`force=true`, donc sans le cache 5 minutes) de la note GC.com, **meme si une note est connue localement** : le cache local peut etre perime (note modifiee sur GC.com ou depuis l'appli mobile) et « Ajouter » y concatenerait le texte en ecrasant les changements recents. Un echec d'import **interrompt l'envoi** — mieux vaut ne rien pousser qu'ecraser a l'aveugle ;
3. si une note GC.com existe (d'apres l'import frais), l'utilisateur choisit via un dialogue (`ConfirmSaveDialog`) :
   - **Remplacer** (`replace`) : envoie le texte de la note ;
   - **Ajouter** (`append`) : concatene `note GC existante` + `\n\n` + `nouveau texte` ;
   - **Annuler** (`cancel`) : aucune ecriture.
4. le contenu final est envoye via `POST /api/notes/<id>/sync-to-geocaching`.

**Conversion Markdown -> texte brut** : GC.com n'interprete pas le Markdown (ni le site ni l'app officielle). Tout contenu envoye est donc aplati au prealable par `markdownToPlainText` (`log-markdown.ts`) — emphases et code sans leurs delimiteurs, liens en « label (url) », titres en simples lignes, puces conservees, citations prefixees de « > », blocs separes par une ligne vide. La conversion s'applique au **nouveau texte uniquement, avant le dialogue de conflit** (ce qui est affiche est exactement ce qui partira) : la note GC.com existante n'est jamais reconvertie, ses asterisques litteraux (multiplications, coordonnees) sont preserves verbatim lors d'un « Ajouter ». Meme conversion pour l'edition directe (`syncPersonalNoteToGeocaching`) et pour l'outil du chat IA. Un texte sans Markdown ressort a l'identique, la conversion est sans risque pour les contenus deja plats.

Le meme principe s'applique a l'outil du chat IA `aide_push_note_to_geocaching` : avec `append=true`, un import force precede la concatenation.

### Edition directe de la note GC.com

Le bouton « Editer » de la section note GC.com n'ouvre pas l'editeur immediatement : il **force d'abord un import frais** (meme raisonnement que le push — editer, c'est reecrire la note en entier a la sauvegarde, donc partir du cache local risquerait d'ecraser des changements faits sur GC.com ou l'appli mobile). Si la lecture echoue, l'edition est **annulee** avec un message d'erreur : la note en cache n'est pas une base sure d'edition.

## Carnet de resolution

Le panneau s'appelle « Carnet de resolution » : au-dela de la simple note libre, les notes applicatives portent un `note_type` metier qui structure le travail de resolution d'une cache.

### Types de notes

| `note_type` | Label UI | Usage |
|---|---|---|
| `user` | Note libre | Texte libre par defaut. |
| `clue` | Indice | Extrait de description, element de l'enonce. Un extrait ajoute au brouillon (`setGeocache(..., excerpt)`) bascule automatiquement le type a `clue` — mais jamais sur un brouillon deja entame ou un type deja choisi. |
| `calculation` | Calcul | Etape de calcul (formule, substitution). |
| `result` | Resultat | Resultat abouti (coordonnees candidates, reponse). |
| `hypothesis` | Hypothese « En cours » | Piste en cours d'evaluation. |
| `hypothesis_validated` | Hypothese « Validee » | Transition depuis `hypothesis`. |
| `hypothesis_rejected` | Hypothese « Ecartee » | Transition depuis `hypothesis`. |
| `system` | Systeme | Notes techniques/generees (EarthCoach incluse : `source == 'earthcoach'` est affichee et filtree avec les notes systeme, avec le label « EarthCoach »). |

Regles de saisie (`USER_CREATABLE_TYPES`) : l'utilisateur cree `user`, `clue`, `hypothesis`, `calculation`, `result` — jamais `system`, et jamais directement un statut d'hypothese. Edition et push restent reserves aux notes `source == 'user'`.

### Transitions de statut d'hypothese

Les boutons « Valider » / « Ecarter » d'une hypothese en cours — et « Rouvrir » sur une hypothese validee ou ecartee, les transitions sont reversibles — declenchent un `PUT` **note_type seul** (le contenu Markdown n'est pas renvoye). Deux garde-fous cote UI : la transition est verrouillee par note (`pendingHypothesisNoteId`) et interdite pendant que la note est en cours d'edition — l'edition d'une hypothese qui reste classee « Hypothese » preserve son statut (`saveEdit` renvoie le type original, pas `hypothesis` generique).

### Filtres et recherche

La vue propose : un selecteur de **categorie** (toutes/notes libres/indices/hypotheses/calculs/resultats/systeme, avec compteurs — « Systeme » n'apparait que s'il existe de telles notes), un sous-filtre d'**etat** quand la categorie Hypotheses est active (en cours/validees/ecartees), et une **recherche** plein texte insensible a la casse et aux accents (`noteMatchesQuery`) sur le contenu et le label. Une note en cours d'edition reste montee quel que soit le filtre : filtrer ne doit jamais faire perdre une saisie.

### Carnet global (toutes les caches)

Le widget Carnet a deux onglets : « Geocache » (la cache courante) et « Toutes les caches ». L'onglet global est en **consultation et navigation** — pas d'edition inline : cliquer le nom d'une cache ouvre sa fiche (`GeocacheTabsManager.openGeocacheDetails`), et c'est la que la note s'edite.

- **Backend** : `GET /api/notes` — toutes les notes jointes a leur geocache et leur zone, triees par `updated_at` decroissant. Pas de pagination : les volumes de notes personnelles restent modestes et le filtrage riche est cote client.
- **Chargement** : a chaque activation de l'onglet (les notes ont pu changer pendant qu'il etait invisible — chat IA, autre cache), plus recharge en direct si une mutation de notes est signalee (`geoapp-geocache-notes-updated`) pendant qu'il est visible. Bouton de rechargement manuel dans la barre de filtres. Un token invalide les chargements en vol, meme logique que `loadNotes`.
- **Filtres** (`global-notes-filter.ts`, pur et teste) : categorie, sous-etat d'hypothese, zone (peuplee des zones presentes dans les notes), statut de resolution de la cache, recherche accent-insensible sur le contenu + nom de cache + code GC + nom de zone, tri (plus recentes / plus anciennes / par cache).
- **Accessible sans cache selectionnee** : le bandeau d'onglets est toujours rendu ; l'etat vide « Selectionnez une geocache » ne concerne que l'onglet Geocache.
- Chaque note affiche son icone de type, sa cache cliquable (code + nom), sa zone, le statut de resolution, la date relative, et le contenu Markdown rendu — **coordonnees cliquables incluses**, les actions (waypoint, correction) s'appliquant a la cache de la note et non a la cache courante.

### Coordonnees cliquables

Les coordonnees GPS ecrites dans les notes (contenu des notes du carnet **et** note GC.com) sont detectees au rendu et deviennent cliquables (soulignement pointille). Un clic ouvre un menu contextuel positionne au point de clic : **Copier**, **Creer un waypoint**, **Definir comme coordonnees corrigees**. Cette derniere action peut declencher l envoi automatique vers GC.com selon la preference — voir la section Envoi automatique des coordonnees corrigees dans geocache-details-technique.md.

- **Detection** : `note-coordinates.ts` (`findNoteCoordinates`), module pur teste (`tests/note-coordinates.test.ts`). Volontairement limitee aux formats a signature explicite — DDM et DMS **avec directions cardinales** (`N 48° 51.123 E 2° 20.456`, `N 48° 51' 23" E 2° 20' 15"`, variantes `:`/`=`/`º`/virgule decimale). Les formats numeriques purs sont exclus : dans un carnet plein de calculs, ils produiraient des faux positifs partout. Validation des bornes (minutes et secondes < 60, latitude <= 90, longitude <= 180). La detection est synchrone et cote frontend — pas d'aller-retour reseau par note pour le rendu.
- **Integration au rendu** : `renderLogMarkdown` accepte un troisieme parametre optionnel `{ onCoordinateClick }` ; sans lui le rendu est inchange (les logs ne sont pas affectes). Les tokens `text`/`bold`/`italic` sont decoupes autour des coordonnees ; le `code` inline reste verbatim.
- **Normalisation canonique** : les actions n'envoient pas le texte brut detecte mais `formatDdmCoordinate(lat, lon)` — le backend ne parse les waypoints qu'en DDM strict (`re.fullmatch` dans `_parse_waypoint_position`) ou decimal, donc une forme DMS produirait un waypoint sans lat/lon. La forme ecrite d'origine est conservee dans la note du waypoint quand elle differe.
- **Creer un waypoint** : direct, sans confirmation (ecriture locale legere), nomme « Point (note) ». **Definir comme coordonnees corrigees** : confirmation, puis creation du waypoint + `set-corrected-coords` — l'endpoint de correction exige un waypoint, qui reste visible et garde la trace. Un seul evenement `corrected-coordinates-updated` est emis (la creation est implicite).

## Epinglage des notes

Une note peut etre **epinglee en tete du carnet** (bouton epingle sur chaque note, bascule sans confirmation). Choix de design :

- **Propriete de la liaison, pas de la note** : `pinned_at` vit sur `geocache_note` — une meme note liee a deux caches est epinglee independamment sur chacune.
- **Tri backend** : epinglees en tete (la plus recemment epinglee d abord), puis chronologique — reproduire ce tri cote client serait une duplication, le widget recharge donc la liste apres bascule (action rare, requete legere).
- **Metadonnee d organisation** : pas de snapshot de revision (rien de perdu a desepingler), pas de synchronisation d archive.
- **Surfaces** : carnet (lisere jaune + icone `pinned`) et apercu de la fiche (marqueur epingle dans le libelle de type ; le tri backend les place naturellement en tete). Le carnet global transporte le drapeau dans son payload mais ne l exploite pas.

**Correctif au passage** : l apercu de la fiche ne s invalidait que sur changement de **nombre** de notes — une edition de contenu (ou un epinglage) le laissait obsolete. Il ecoute maintenant l evenement `geoapp-geocache-notes-updated` : deplie, il se recharge en place sans replier ; replie, invalidation paresseuse.

## Persistance du brouillon

Le brouillon du carnet (nouvelle note en cours de saisie, edition d'une note existante, edition de la note GC.com) est **persiste en continu dans localStorage**, cle `geoapp.carnet.draft.<geocacheId>`. Point d'accrochage unique : `update()` du widget est override (`persistDraft()` puis `super.update()`) — toute mutation d'etat passe par la, aucun chemin de saisie ne peut etre oublie.

- **Restauration** : dans `setGeocache`, juste apres `resetWidgetState()` et avant tout `update()` — sinon un rendu intermediaire a l'etat vide persisterait cet etat vide par-dessus le brouillon sauvegarde.
- **Expiration** : un brouillon de plus de 7 jours est ignore et supprime a la lecture.
- **Nettoyage automatique** : quand il n'y a plus rien a sauvegarder (note creee, edition enregistree ou annulee), la cle est retiree — le succes d'une sauvegarde vide naturellement le brouillon correspondant.
- **Changement de cache** : plus de confirmation « Abandonner le brouillon ? » — le brouillon persiste par cache et est restaure au retour, changer de cache ne fait plus rien perdre.
- Le brouillon est un confort, jamais une erreur : quota depasse ou JSON corrompu sont ignores silencieusement.

## Filet de securite : historique des versions

GC.com ne conserve **aucun historique** de la note personnelle, et la suppression/modification d'une note du carnet etait definitive. Le backend archive donc automatiquement toute version avant destruction :

### Ce qui est archive

| Table | Declencheur | Contenu |
|---|---|---|
| `note_revision` | `PUT` avec changement de contenu (`kind='edit'`), `DELETE` (`kind='delete'`) | Snapshot de la note : contenu, type, source, `note_id` brut et `geocache_id` au moment du snapshot (pas de FK — la revision survit a la suppression de la note). |
| `geocache_personal_note_revision` | Tout push GC.com reussi dont le contenu differe de l'existant non vide — y compris **vider la note** | Contenu de la version ecrasee. Rien n'est archive si la note etait vide, inchangee, ou si le push echoue. |

Plafond de 20 revisions par note/geocache (les plus anciennes sont purgees a l'insertion). Les transitions de type seul (hypotheses) ne sont pas snapshottees : reversibles depuis l'UI.

### Restauration

- **Note vivante** (`note_edit`) : le contenu du snapshot remplace le contenu actuel — lequel est **archive a son tour** par le meme mecanisme : la restauration est elle-meme reversible. Le type actuel de la note est conserve (une hypothese validee ne redevient pas « en cours »).
- **Note supprimee** : recreee avec contenu, type et source du snapshot, liee a la geocache du snapshot.
- **Version GC.com** : renvoyee vers GC.com par le meme chemin qu'un push classique (`_push_content_to_geocaching`) — la version en ligne est donc archivee a son tour, et la limite des 2500 caracteres s'applique.

### Surfaces

- **UI** : section « Historique des versions » repliable en bas du carnet, chargee paresseusement au premier depliage et rafraichie apres chaque mutation (`loadNotes` relance `loadHistory` si deplie). La restauration d'une version GC.com demande confirmation (ecriture reseau vers GC.com) ; les restaurations de carnet sont directes.
- **Chat IA** : `aide_list_note_history` (avec extraits de 500 caracteres) et `aide_restore_note_version` (dispatche selon `kind`).

## Export du carnet (JSON)

Export de sauvegarde du carnet, pense pour la reimportation future : un seul format uniforme quelle que soit la portee, avec un tableau `geocaches` a la racine (l'export d'une cache seule est simplement un tableau d'un element — l'import n'aura qu'un cas a gerer).

### Format

```
{
  "format": "geoapp-carnet-export",
  "version": 1,
  "exported_at": "<ISO UTC>",
  "geocaches": [
    {
      "gc_code": "GC...",
      "name": "...",
      "gc_personal_note": "... ou null",
      "notes": [
        {
          "content": "...",
          "note_type": "user|system|clue|calculation|result|hypothesis|hypothesis_validated|hypothesis_rejected",
          "source": "user|mystery_ai|...",
          "source_plugin": "... ou null",
          "created_at": "<ISO UTC>",
          "updated_at": "<ISO UTC>",
          "pinned": true|false
        }
      ]
    }
  ]
}
```

Choix du format :

- **Tout ce qu'il faut pour recreer une note** : type, source, dates, epinglage — rien d'autre. L'`id` interne est exclu volontairement : propre a la base d'origine, il n'a aucun sens a la reimportation dans une autre instance.
- **`gc_personal_note` inclus** : elle fait partie du carnet au sens large.
- **Pas d'images embarquees** : les notes referencent les images par chemin `/api/geocache-images/<id>/...` ; l'export JSON porte le texte tel quel (les images vivent dans la galerie, sauvegardee par d'autres moyens).

### Portees

- **Par cache** : bouton export (icone) a droite du titre « Carnet de resolution », visible sur l'onglet Geocache quand une cache est selectionnee.
- **Global** : bouton export dans le carnet global a cote du rafraichissement. Regroupe toutes les notes par cache ; les caches **sans note GeoApp mais avec une note perso GC.com figurent aussi** (du contenu a sauvegarder quand meme) ; les caches sans rien a exporter sont exclues. Les notes de chaque cache sont dans l'ordre canonique d'affichage (epinglees en tete), les caches triees par code GC.

### Telechargement

Le frontend suit le pattern de l'export GPX : `Response.blob()`, nom de fichier extrait du `Content-Disposition`, URL d'objet temporaire, lien clique puis revoque. Notification de succes avec le nom du fichier.

## Import par lot

`POST /api/notes/import` consomme le format `geoapp-carnet-export` (export d'une cache ou global — meme format). Strictement **additif** : rien n'est jamais ecrase ni supprime, donc pas de dialogue de confirmation cote frontend.

### Semantique

- **Doublons exacts ignores** : une note de meme contenu deja presente sur la meme cache n'est pas recreee — l'import est **rejouable** sans duplication. La dedup est par cache : deux caches differentes peuvent legitimement porter la meme note.
- **Note perso GC.com jamais ecrasee** : elle ne remplit que les caches dont la note locale est vide ou absente (le fichier peut etre plus ancien que l'etat local).
- **Caches inconnues ignorees + rapportees** : elles ne bloquent pas l'import du reste. Elles ne peuvent pas etre creees proprement — une cache doit appartenir a une zone.
- **Correspondance par `gc_code`** : le code n'etant unique que par zone, une cache dupliquee dans plusieurs zones est importee sur la premiere correspondance (cas rare, accepte).
- **Fidelite** : `created_at`/`updated_at` restaurees (conversion UTC avant suppression du fuseau — les dates sont naives en base), epinglage restaure (`pinned_at` = date d'import, l'ordre relatif entre epinglees n'a pas de sens a preserver).
- **Notes invalides** (`note_type` hors liste blanche, contenu vide, entree mal formee) : ignorees et comptees dans `errors`, sans bloquer les autres.
- `version` inconnue ou `format` incorrect -> `400` — un fichier d'une version future ne doit pas etre importe a moitie.

### Rapport

```
{
  "imported_notes": 12,
  "skipped_duplicates": 3,
  "personal_notes_imported": 2,
  "personal_notes_skipped": 1,
  "unknown_caches": ["GCXXXXX"],
  "errors": ["GCYYYYY : note_type 'type-inexistant' invalide, note ignorée"]
}
```

Le frontend resume en notification : `info` si l'import est propre, `warn` si caches inconnues ou erreurs, avec le detail. Apres import, la cache courante **et** le carnet global sont recharges — des notes ont pu arriver sur n'importe quelle cache.

### UI

Bouton import (icone cloud-upload) dans le carnet global a cote de l'export : selecteur de fichier `.json`, lecture + `JSON.parse` cote client (erreur explicite si le fichier n'est pas du JSON), puis envoi du contenu au backend. L'import est volontairement **dans le carnet global uniquement** : un fichier peut concerner n'importe quelles caches, l'onglet d'une cache seule n'aurait pas de sens comme porte d'entree.

## Markdown

Depuis aout 2026, les notes sont saisies et affichees en **Markdown** (auparavant : texte brut).

### Syntaxe et moteur

Le moteur est celui **deja utilise par l'editeur de logs**, reutilise tel quel :

| Module | Role |
|---|---|
| `log-markdown.ts` | Parsing pur (sans React, donc teste : `tests/log-markdown.test.ts`). Blocs (titres `#`/`##`/`###`, listes `-`, citations `>`, blocs de code ```` ``` ````) et inline (`**gras**`, `*italique*`, `` `code` ``, `[lien](url)`, `![image](url)`). |
| `log-markdown-renderer.tsx` | Rendu React des blocs et des tokens inline. |
| `log-editor/markdown-toolbar.tsx` | `MarkdownToolbar` : boutons B / I / code / lien / H1 / H2 / liste / citation. |
| `log-editor/markdown-preview.tsx` | `MarkdownPreview` : bloc `<details>` « Apercu Markdown (texte final) » + avertissement sur les asterisques non interpretees. |
| `log-editor/markdown-editor-helpers.ts` | Calculs purs : appliquer/retirer un format, appliquer un prefixe de ligne, detecter le format sous le curseur, borner une selection. |

C'est **la syntaxe de Geocaching.com** (voir <https://www.geocaching.com/guide/markdown.aspx>) : une emphase n'est reconnue que si les delimiteurs sont **colles** au texte (`**gras**` oui, `**gras **` non). Ce choix est volontaire : une note applicative peut etre poussee vers la note personnelle GC.com, et l'apercu doit donc correspondre a ce que GC.com affichera.

Effet de bord utile pour le geocaching : `A * B` (formule avec espaces) reste **litteral**, seul `A*B*C` serait interprete comme une emphase.

### Ou le Markdown s'applique

| Surface | Saisie | Affichage |
|---|---|---|
| Nouvelle note applicative | `NotesMarkdownEditor` | — |
| Edition d'une note applicative (`source == 'user'`) | `NotesMarkdownEditor` | `renderLogMarkdown` |
| Notes en lecture (toutes sources, y compris `system` / `earthcoach`) | — | `renderLogMarkdown` |
| Note personnelle GC.com | `NotesMarkdownEditor` | `renderLogMarkdown` |

### Pas de migration de donnees

Aucun changement de schema : le Markdown **est** du texte, `Note.content` reste un `Text` et l'API est inchangee. Les notes creees avant ce changement sont simplement rendues avec le meme moteur ; les regles conservatrices ci-dessus rendent le risque de reinterpretation quasi nul.

### `NotesMarkdownEditor` : conception

L'editeur de logs a **une seule** barre d'outils, qui pilote la zone de texte actuellement active (le widget detient `activeEditor` et `activeCaretFormat`). Le panneau Notes a fait le choix inverse : **chaque zone de saisie embarque sa propre barre**, et tout l'etat d'edition Markdown (position du curseur, format sous le curseur, apercu deplie) est **local au composant**.

Consequence : `geocache-notes-widget.tsx` n'a **pas** ete modifie — il ne connait rien du Markdown, il continue de detenir uniquement le texte.

Points techniques :

- **Valeur controlee + selection differee** : la valeur du textarea appartient au widget. Apres l'application d'un format, la nouvelle selection est stockee dans un `ref` et appliquee dans un `useLayoutEffect` **sans tableau de dependances** (le rendu suivant peut venir du widget pour une autre raison ; la selection en attente doit etre consommee des le premier rendu qui suit).
- **`footer`** : les controles propres a chaque surface (compteur de caracteres, boutons Ajouter / Sauvegarder / Envoyer) sont passes en prop et rendus **entre** le textarea et l'apercu, pour que deplier l'apercu ne repousse pas les boutons hors de vue.
- **Apercu paresseux** : `MarkdownPreview` ne construit l'arbre React du rendu que lorsque le `<details>` est ouvert.
- **Focus** : cliquer un bouton de la barre fait perdre le focus au textarea, mais `selectionStart` / `selectionEnd` sont conserves par le navigateur ; le `useLayoutEffect` redonne ensuite le focus et repositionne le curseur.

### Images dans les notes

Les notes du carnet acceptent des images en Markdown `![alt](/api/geocache-images/<id>/raw)`, rendues inline (taille contrainte, clic pour agrandir en plein ecran, Echap ou clic pour fermer). Choix de design :

- **Images locales uniquement** : le tokenizer ne produit un token image que pour les chemins `/api/geocache-images/<id>/(raw|content)` — une URL externe reste litterale. Pas de pixel espion ni d image pourrie, et les logs d autrui (meme moteur de rendu) ne peuvent charger de contenu distant arbitraire.
- **`/raw` plutot que `/content`** dans le Markdown insere : le proxy sert les images stockees comme les distantes, l image reste visible meme non telechargee. Limite connue : une distante non stockee est re-telechargee cote backend a chaque affichage.
- **Chemins relatifs dans le texte, resolution au rendu** : le frontend et le backend ne partagent pas la meme origine — `resolveNoteImageUrl` (`note-image-url.ts`) prefixe de la base URL du backend au moment du rendu, enregistre au demarrage par `NoteImageUrlContribution`. Le texte reste portable.
- **Insertion** : bouton image de l editeur (selecteur modal `note-image-picker.tsx` : galerie de la cache en vignettes + envoi de fichier), ou **collage direct** d une capture dans la zone de saisie (Ctrl+V — upload automatique). Les upload atterrissent dans la galerie de la cache avec le titre « Image du carnet » — pas de silo separe. L alt insere est le titre de l image, assaini (les crochets casseraient la syntaxe) par `noteImageMarkdown`.
- **Pas dans la note GC.com** : l editeur de la note personnelle GC.com n a pas le support image — elle est vouee a partir vers un service sans images. Si une note du carnet contenant des images est poussee vers GC.com, la conversion texte brut la remplace par un marqueur explicite `[Image : alt]`.
- **Suppression** : supprimer une image de la galerie casse son rendu dans les notes qui la referencement — pas de garde-fou actuellement.
- Toutes les surfaces de rendu en beneficient sans travail supplementaire : carnet, carnet global, apercu de la fiche — le token est rendu partout ou le Markdown l est.

### Recherche

`getSearchableContent()` continue d'exposer le **texte source** (Markdown brut), pas le texte rendu : la recherche porte donc sur ce que l'utilisateur a tape.

## Performance (rendu React)

Le panneau peut afficher de nombreuses notes ; le rendu a ete optimise pour que la saisie reste fluide :

- **`NoteItem` memoise (`React.memo`)** : chaque carte de note est isolee. Taper dans la zone "nouvelle note" re-rend la `View` mais les `NoteItem` existants **court-circuitent** leur rendu.
- **Callbacks stables** : le widget expose des handlers en champs-fleches `readonly` (references figees) au lieu d'arrow functions recreees a chaque `render()`. C'est la condition pour que `React.memo` soit efficace.
- **Props d'edition neutralisees hors edition** : `editingContent` / `editingType` ne sont passes a leur valeur courante que pour la note reellement editee (`isEditing ? ... : ''`). Taper en edition ne re-rend **que** la note concernee.
- **Cache de formatage des dates** : `formatDateTime` memoise ses resultats dans une `Map` indexee par la chaine ISO brute (locale figee `fr-FR`, donc deterministe). Evite des `new Date().toLocaleString()` repetes.
- **Styles statiques hisses au niveau module** : ~25 objets `React.CSSProperties` constants alloues une seule fois ; seules les parties dynamiques (`cursor`, `opacity`, couleur du badge) restent inline.

Effet net : le cout d'une frappe est quasi independant du nombre de notes affichees.

## UX et accessibilite

- **Boutons desactives sur contenu vide** : "Ajouter" et "Sauvegarder" sont `disabled` (curseur `not-allowed` + `opacity`) tant que le contenu (apres `trim()`) est vide, en plus du blocage pendant les operations en cours.
- **Raccourcis clavier** :
  - zone "nouvelle note" : `Ctrl/Cmd+Enter` ajoute la note (si non vide) ;
  - zone d'edition : `Ctrl/Cmd+Enter` sauvegarde, `Escape` annule.
- **Autofocus** : le textarea d'edition prend le focus a l'entree en mode edition.
- **Barre d'outils Markdown** : presente au-dessus de chaque zone de saisie (nouvelle note, edition, note GC.com), avec le bouton du format sous le curseur allume (`aria-pressed`). Desactivee pendant une operation en cours (creation, envoi vers GC.com).
- **Apercu repliable** : « Apercu Markdown (texte final) » sous chaque zone de saisie, ferme par defaut ; son etat ouvert/ferme est conserve tant que la zone reste montee.
- **Couleurs themisees** : le badge de type utilise les variables de theme (`var(--theia-charts-green|lines|blue, <fallback>)`) en chip *outline* (texte + bordure colores), pour un contraste correct en theme clair comme sombre.
- **ARIA** : les boutons icone-seule (envoyer / editer / supprimer) portent un `aria-label` ; les `<i class="fa ...">` decoratives portent `aria-hidden="true"`.

## Points d'attention

- L'edition et le push sont reserves aux notes `source == 'user'` (cote backend ET cote UI). Les notes `system` / `earthcoach` sont en lecture seule dans le panneau.
- La note GC.com est **unique par cache** : pousser une note applicative ecrase ou complete cette note unique, d'ou la resolution de conflit.
- La lecture de la note GC.com repose sur du scraping HTML : prevoir une maintenance si GC.com change sa page.
- `gc_personal_note` cote GeoApp est un **cache** : il reflete le dernier import/push, pas forcement l'etat temps reel sur GC.com.
- **Archive** : `personal_note` dans `SolvedGeocacheArchive` est un snapshot, rafraichi apres chaque mutation des notes applicatives ET apres chaque import/push reussi de la note GC.com. En revanche une note GC.com seule ne justifie pas une archive (`_should_archive` ne la compte pas) : elle vit sur GC.com et un reimport la retrouve — l'archive ne sert que lorsqu'un vrai travail local existe deja.
- **Serialisation des dates** : toujours via `gc_backend/utils/dates.py::isoformat_utc`. SQLite rend des dates naives (sans fuseau) ; un `isoformat()` brut produirait une chaine sans suffixe que JavaScript parse en **heure locale** (affichage decale du fuseau de l'utilisateur). Le helper suffixe systematiquement `+00:00`, que la date soit naive (relu de la base) ou consciente (encore en session).

## References code

- Frontend
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-widget.tsx`
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-view.tsx`
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-controller.ts`
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-service.ts`
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-types.ts`
  - `frontend/theia-extensions/zones/src/browser/geocache-notes-markdown-editor.tsx`
  - Markdown partage avec l'editeur de logs : `log-markdown.ts`, `log-markdown-renderer.tsx`, `log-editor/markdown-toolbar.tsx`, `log-editor/markdown-preview.tsx`, `log-editor/markdown-editor-helpers.ts`
- Backend
  - `backend/gc_backend/blueprints/notes.py`
  - `backend/gc_backend/services/geocaching_personal_notes.py`
  - `backend/gc_backend/geocaches/models.py` (`Note`, `GeocacheNote`, champs `gc_personal_note*`)
