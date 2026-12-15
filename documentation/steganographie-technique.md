# Stéganographie des images — documentation technique

> État au 2026-12-15 : **lots 1 à 6 livrés** (structure du fichier et métadonnées ; atelier, socle ; couleurs et palettes ; extraction LSB ; analyse automatique ; comparaison de deux images). Spec et lots suivants : [steganographie-spec.md](steganographie-spec.md).

## 1. Vue d'ensemble

| Pièce | Fichier | Rôle |
|---|---|---|
| Moteur | `backend/gc_backend/steganography/` | Reçoit des octets et rend des résultats sérialisables. Ni Flask ni base, sauf `loader.py` et `workshop.py`. |
| Plugin | `plugins/official/steg_image_analyzer/` | Modes `rapide`, `approfondi` et `personnalise`. Lit les entrées, charge les octets via `loader`, appelle le moteur, met en forme. `heavy_cpu` : exécuté dans le sous-processus worker. |
| Routes | `backend/gc_backend/blueprints/steganography.py` | `carve` (lot 1) ; `info`, `render`, `pixel`, `derive` (atelier, lot 2) ; `colors` (lot 3) ; `extract` (lot 4) ; `compare` (lot 6). |
| Galerie | `frontend/.../geocache-images-steg.tsx` + `geocache-images-panel.tsx` | Actions « Analyse stégano » et « Atelier stégano… », badge `STEG`, section de l'inspecteur, bouton Extraire. |
| Atelier | `frontend/.../geocache-steg-workshop-widget.tsx` + `geocache-steg-workshop-contribution.ts` | Onglet de la zone principale, un par image (§ 7). |

## 2. Le moteur

| Module | Contenu |
|---|---|
| `analysis.py` | `analyze_image_bytes(raw, mode, source_url, used_original) -> ImageAnalysis`, le point d'entrée. Assemble les résultats et les trie par pertinence. |
| `image_context.py` | `ImageContext` : octets, structure, format, taille, mode natif, profondeur (lue dans IHDR pour un PNG). `native(frame)` rend l'image **sans conversion**. Les frames d'un GIF animé sont décodées isolément (`gif_frame_bytes`, § 7.2). Limite de 50 Mpx. |
| `png16.py` | `decode_png16` : PNG à 16 bits par composante décodé en Python pur (zlib + annulation des 5 filtres), chaque canal en deux plans d'octets (fort, faible). Limite de 4 Mpx (~2,4 s pour 2 Mpx en filtre Paeth). `encode_png16` sert aux tests. |
| `transforms.py` | `WorkshopImage` (frames découpées en canaux R, G, B, A, L, I), `views()`, `render(ViewParams)`, `pixel(x, y)`, `info()`. |
| `workshop.py` | `open_workshop_image(id)` (avec cache), `render_png`, `render_etag`, `render_view`, `view_label_for`, `comparison_stats_for`. Lit la version de l'image en base (et celle de l'image comparée). |
| `compare.py` | Comparaison de deux frames affichées (§ 10) : `render_comparison` (`xor`, `diff`, `overlay`), `compare_stats`, refus des tailles différentes. |
| `cache.py` | `LruCache` ; `workshop_images` (3 images ouvertes), `rendered_pngs` (64 Mo de rendus). |
| `search.py` | Analyse automatique (§ 9) : combinaisons LSB, plans de bits structurés et QR, couleurs sous la transparence, signature de Steganography Online. Rend des `SearchHit`, convertis en résultats par `analysis.py`. |
| `lsb.py` | Extraction LSB paramétrable (`LsbParams`, `parse_lsb_params`, `extract`), préréglages, décodeur à largeur variable de Steganography Online, `summarize` et `hex_dump` (§ 8). |
| `colors.py` | `color_report(frame, lossy=…)` : liste des couleurs, couleurs rares, couleurs presque identiques à une dominante (§ 7.5), palette et doublons, histogrammes. |
| `file_structure.py` | `parse_structure(raw)` : blocs PNG (avec CRC), segments JPEG (données compressées comprises, jusqu'à EOI), blocs GIF, taille déclarée pour BMP et WebP. Donne la **fin logique** et marque les segments de pixels (`pixel_data`). |
| `signatures.py` | `identify`, `scan` (signatures fortes partout ; signatures faibles seulement hors des pixels compressés), `describe_zip` (liste, chiffrement, aperçu du premier fichier texte), `decode_text`, aperçus. |
| `metadata.py` | Textes libres : PNG `tEXt`/`zTXt`/`iTXt`, JPEG COM, XMP (de PNG ou de JPEG), IPTC (APP13), commentaire et texte brut des GIF. Filtre ce que les logiciels écrivent d'eux-mêmes. Repère les APPn et les extensions GIF inconnus. |
| `relevance.py` | `text_relevance` : 95 si `detect_gps_coordinates` trouve des coordonnées, sinon une valeur entre deux bornes selon `score_text_fast`. Imports paresseux et tolérants. |
| `source.py` | Règles d'hébergement : `best_original_url`, `is_geocaching_hosted`, `hosting_warnings`. |
| `loader.py` | `load_gallery_image(id)`, `load_image(id=…, url=…)` : choisit les octets (§ 3). |
| `results.py` | `Finding` ; seuil `NOTABLE_RELEVANCE = 50`. |

### 2.1 Pertinences du lot 1

| Résultat | `kind` | Pertinence |
|---|---|---|
| Coordonnées détectées (n'importe où) | — | 95 |
| Fichier reconnu, en fin de fichier ou dans un bloc | `embedded_file` | 85 |
| Texte après la fin de l'image | `trailing_data` | 70 à 85 |
| Texte libre de métadonnées | `metadata_text` | 60 à 80 |
| Bloc PNG inconnu | `unknown_block` | 65 à 80 |
| Segment JPEG ou extension GIF inhabituels | `unknown_block` | 60 à 80 |
| Octets inconnus après la fin | `trailing_data` | 60 |
| CRC PNG incorrect | `structure_error` | 55 |
| Autre anomalie de structure | `structure_error` | 40 |

### 2.2 Ce qui n'est jamais signalé

- **Données de fin de fichier connues**, rangées dans `notes` : octets nuls de remplissage, image secondaire MPO (APP2 `MPF`), vidéo d'une photo animée (XMP `MotionPhoto`/`MicroVideo`), bloc Samsung `SEFH`/`SEFT`.
- **Signatures attendues** : vignette JPEG dans l'EXIF, Photoshop ou MPF ; XML ou HTML à l'intérieur des métadonnées déjà lues.
- **Métadonnées automatiques** : mots-clés PNG des logiciels (`Software`, `date:*`, `Raw profile type …`, `icc:*`…), valeurs du type « Created with GIMP », « CREATOR: gd-jpeg … », identifiants XMP (`xmp.did:`, `uuid:`, `adobe:docid:`), dates, petits nombres, espaces de noms XMP techniques (`xmpMM`, `stEvt`, `crs`, `exif`, `tiff` sauf leurs champs texte…).

Calibrage du 2026-12-14 : **aucun** résultat au-dessus de 40 sur les 1 923 images stockées localement (308 de galerie, 1 615 de logs), après correction de 3 faux positifs. L'analyse prend environ 2,5 ms par image.

## 3. Choix des octets (`loader.py`)

1. **Image geocaching.com en version réduite** : on télécharge `best_original_url` (retrait de `/large/`, `/display/`, `/thumb/`, `/small/`, `/medium/` après `/cache/`, `/cache/log/` ou `/track/`, et du suffixe S3 `_l`, `_sm`…).
2. **Fichier stocké** (`stored_path`).
3. **URL d'origine**.

Une image dérivée ou ajoutée à la main n'est lue que sur le disque. Les URL locales `/api/geocache-images/<id>/content|raw` sont ramenées à leur identifiant.

**Constat du 2026-12-14** : geocaching.com convertit en JPEG toute image envoyée sur `img.geocaching.com`, `imgcdn.geocaching.com` ou S3 `gs-geo-images`. Une URL `.png` ou `.gif` y sert un JPEG, et même la « grande version » est recompressée. Deux avertissements en découlent : le format réel ne correspond pas à l'extension, et l'image est hébergée par geocaching.com. Les images hébergées ailleurs (certitudes, Dropbox, sites perso…) gardent leurs octets.

## 4. Route d'extraction

`GET /api/geocache-images/<id>/steg/carve?offset=<n>[&length=<n>]` renvoie les octets du fichier (de la même source que l'analyse) en pièce jointe. Le nom de fichier prend l'extension reconnue par signature, `.bin` sinon. Erreurs : 400 pour des paramètres invalides ou un `offset` au-delà de la fin, 404 si l'image est introuvable. L'en-tête `Content-Disposition` est déjà exposé par la configuration CORS.

## 5. Galerie

- **Action** : « Analyse stégano (plugin) » dans le clic droit, « Analyse stégano » dans le menu `…` de l'aperçu. L'image n'a pas besoin d'être stockée.
- **Stockage du résultat** : `detected_features.steg_image_analyzer` (`StegFeature`, construit par `buildStegFeature`), en ne gardant que les résultats d'au moins 40, aperçus tronqués à 2 000 caractères.
- **Badge** `STEG` (violet) si `best_relevance` est d'au moins 50. L'image compte aussi dans le filtre « Analysées » (`isAnalyzedImage`).
- **Inspecteur** : `StegInspectorSection` affiche le résumé, le format, la source analysée, les avertissements, chaque résultat (niveau en mots, jamais en pourcentage ; coordonnées ; aperçu ; bouton **Extraire** pour `embedded_file` et `trailing_data`) et les notes.

## 6. Tests

| Fichier | Contenu |
|---|---|
| `backend/tests/steganography_corpus.py` | Corpus généré. Lot 1 : 14 cas cachés, 7 images propres (photo avec vignette EXIF et XMP, PNG GIMP, palette, GIF animé, profil ICC, MPO, remplissage). Lot 2 : masques cachés dans B0 et R1, texte sous alpha=0, PNG 16 bits (bit 0), indices de palette, frame 3 d'un GIF à palettes locales. Lot 3 : texte #FFFFFE sur blanc (net et anticrénelé), GIF à deux entrées blanches, zone décalée d'un niveau ; images propres (logo anticrénelé, dégradé, palette, GIF animé, photo). |
| `backend/tests/test_steganography_engine.py` | Corpus, structures, signatures, règles d'URL (42 tests). |
| `backend/tests/test_steganography_workshop.py` | Atelier : chaque masque caché ressort **au pixel près**, ordre des vues, 16 bits (5 filtres PNG), palettes, frames GIF, pixel, paramètres refusés (28 tests). |
| `backend/tests/test_steganography_colors.py` | Couleurs et palettes : isolement, palette aléatoire, indices, amplification, égalisation, alertes et absence d'alerte (27 tests). |
| `backend/tests/test_steganography_lsb.py` | Extraction LSB : corpus (8 combinaisons de paramètres), fichiers réels Steganography Online, largeur variable (12 textes typographiés + limites), paramètres, mode personnalisé (45 tests). |
| `backend/tests/test_steganography_search.py` | Analyse automatique : messages du corpus en tête dans le mode qui les couvre, aucune alerte sur les images propres (deux modes), dessins dans les plans, transparence, couleurs, QR (lecture simulée), signature et texte Steganography Online, filtres de texte (58 tests). |
| `backend/tests/test_steganography_routes.py` | Routes `carve`, `info`, `render` (ETag, 304, cache), `pixel`, `derive`, `colors`, `extract`, `compare` et vues de comparaison (35 tests). |
| `backend/tests/test_steganography_compare.py` | Comparaison : le mot caché ressort au pixel près (différence, XOR, statistiques, zone), superposition à 0 et 100 %, images identiques, écart de transparence seule, tailles refusées, frames de GIF rognées (13 tests). |
| `backend/tests/fixtures/steganography/real/` | 3 fichiers produits par Steganography Online (recadrés aux 4 premières lignes, pixels intacts) et `expected.json` (textes, empreinte des originaux). |
| `plugins/official/steg_image_analyzer/test_steg_image_analyzer.py` | Plugin : base en mémoire et faux réseau (8 tests). |

Le venv n'a pas de générateur de QR code : l'acceptation « QR caché dans R1 » est couverte par l'égalité exacte du plan rendu avec le masque caché, ce qui est plus strict.

## 7. Atelier (lot 2)

### 7.1 Routes

| Route | Rôle |
|---|---|
| `GET …/steg/info?frame=` | Format, taille, mode, profondeur, nombre de frames, canaux (`{id, label, bits}`), **suite des vues** (`{id, label, params}`) et avertissements. |
| `GET …/steg/render?t=&c=&bit=&frame=` | Image de la vue. `t` : `original`, `inverse`, `channel`, `bitplane`, `alpha_reveal`, `alpha_mask`. `ETag` + `Cache-Control: private, no-cache` (304 sur `If-None-Match`). « Original » d'une image fixe : le fichier lui-même (pas de réencodage). Plans de bits en PNG mode `1`. |
| `GET …/steg/pixel?x=&y=&frame=` | Valeurs natives : chaque canal en décimal et en binaire (16 chiffres en 16 bits), couleur hexadécimale, alpha. |
| `POST …/steg/derive` | Corps JSON des paramètres de `render` : enregistre la vue en image dérivée (`derivation_type` `steg`, `steg2`…, titre « <titre> — <vue> »). |

| `GET …/steg/colors?frame=` | Inventaire des couleurs (lot 3, § 7.5), calculé une fois par image ouverte. |

Vues du lot 3 pour `render` : `random_colormap` (`seed`), `palette_index` (`seed`, image à palette), `color_isolate` (`color` RRGGBB, `tol` 0 à 32), `index_isolate` (`index`), `equalize`, `amplify` (`c`, `bits` 1 à 4).

Erreurs : 400 pour une vue impossible (canal absent, bit hors plage, pas de transparence, pas de palette, couleur ou tolérance invalide), 404 pour une image introuvable.

### 7.2 Canaux et vues

- **RGB/RGBA** : R, G, B (A). **L/LA** : gris (et alpha). **P** : R, G, B des couleurs de la palette, A si la palette a de la transparence, et **I**, les indices bruts. **I;16** et PNG 16 bits : canaux de 16 bits. CMYK et autres : ramenés à RGB.
- Ordre des vues (celui de StegSolve) : Original, Couleurs inversées, plans de chaque canal du bit fort au bit 0, canaux complets, Transparence révélée, Palette aléatoire, Indices de palette (image à palette), Égalisation.
- **Palette aléatoire** : permutation aléatoire des 256 valeurs de chaque canal (comme StegSolve) ; deux couleurs à un niveau d'écart prennent des teintes sans rapport. Deux entrées de palette identiques restent identiques : c'est **Indices de palette** (une couleur franche par indice) qui les sépare.
- **Couleur isolée** : masque des pixels dont chaque composante est à au plus `tol` de la couleur ; **Indice isolé** : masque d'un indice de palette ; **Amplification** : les `bits` bits faibles d'un canal étirés sur 0-255 (octet faible en 16 bits) ; **Égalisation** : `ImageOps.equalize`. Les couleurs ignorent la transparence (l'alpha a ses propres plans).
- **Frames de GIF animé** : Pillow convertit en RGB toute frame après la première qui a sa propre palette, et superpose les frames. L'atelier reconstruit un GIF autonome par frame (en-tête, palette globale, contrôle graphique, bloc image) : chaque frame est vue **seule**, dans son mode palette, avec ses vrais indices.

### 7.3 Cache

`open_workshop_image` lit en base la version de l'image (`sha256`, `stored_path`, `source_url`) sans rien télécharger ; tant qu'elle ne change pas, l'image découpée est réutilisée (3 images au plus, ~120 Mo pour une image RGB de 20 Mpx). Les PNG rendus sont gardés dans 64 Mo. Mesures sur 12 Mpx : ouverture 0,15 s, plan de bits 30 ms, réencodage complet ~0,5 s (évité pour l'original).

### 7.4 Widget

- Ouvert par l'événement `open-geocache-steg-workshop` (`{backendBaseUrl, geocacheId, imageId, imageTitle}`), émis par « Atelier stégano… » dans le clic droit et le menu `…` de la galerie. Le `WidgetManager` réutilise l'onglet de la même image (id `geocache.steg.workshop.widget#<imageId>`). L'onglet mémorise son contexte (`StatefulWidget`) pour être restauré au redémarrage.
- Vue : zoom à la molette autour du curseur, glisser pour déplacer, rendu `pixelated` au-delà de 100 % et pour les plans, damier sous les zones transparentes. Les deux vues voisines sont préchargées.
- Clavier : ← → (ou ↑ ↓) vue précédente ou suivante, `0` ajuster, `1` 100 %, `I` inverser l'affichage (filtre CSS, à l'écran seulement), `R` nouveau tirage de couleurs.
- Panneau : informations, onglets **Plans** (grille, un bouton par canal et par bit ; raccourcis Original, Inversée, Transparence révélée) et **Couleurs** (§ 7.5), inspection du pixel cliqué avec « Isoler cette couleur ».
- **Vues hors de la suite** (couleur isolée, indice, amplification, nouveau tirage) : affichées sans changer la position dans la suite ; ← → y reviennent. L'en-tête indique « hors de la suite ». Ces vues sont rendues pixel par pixel (`pixelated`), comme les plans.
- Actions : **Dérivée** (route `derive`), **QR** et **OCR** (dérivée, puis `qr_code_detector` ou `easyocr_ocr` sur elle, résultat enregistré sur la dérivée). La galerie est prévenue par `geoapp-geocache-images-updated`.

### 7.5 Couleurs et palettes (lot 3)

**Inventaire** (`colors.py`) : jusqu'à 4 096 couleurs distinctes, toutes listées de la plus fréquente à la plus rare ; jusqu'à 262 144, les 64 plus rares et le nombre de pixels uniques ; au-delà (photo), pas de liste. Une couleur est « rare » sous 0,01 % des pixels. Histogramme de chaque canal (affiché en racine carrée).

**Couleur presque identique** à une dominante (écart ≤ 3 par composante, dominante ≥ 5 fois plus fréquente), signalée seulement si **toutes** ces conditions tiennent :

| Condition | Raison (mesures du 2026-12-15) |
|---|---|
| Image sans perte (pas un JPEG) | La compression JPEG fabrique des grappes de nuances autour du blanc et ne garde aucune couleur exacte. |
| Au moins 30 pixels | En dessous, un message serait illisible. |
| Dominante entourée d'au plus 3 couleurs proches | Photos et images redimensionnées : 4 à 8 variantes autour de la dominante ; message caché : 1 ou 2 (anticrénelage compris). |
| Cohésion ≥ 0,5 : part de ses pixels qui touchent un pixel de la même couleur | Nuances d'anticrénelage d'un logo : 0,0 (pixels isolés le long des bords) ; texte caché : 0,94 à 1,0. Calculée en une seule passe pour toutes les couleurs (0,5 s sur 12 Mpx). |

Calibrage : 31 alertes sur un logo anticrénelé avant ces règles, 0 après ; 8 images réelles sur 157 (galerie et logs) avant, 0 après ; les textes cachés du corpus (net, anticrénelé, écart d'un niveau) restent signalés.

**Palette** : pour chaque indice utilisé, couleur, opacité, nombre de pixels, indices de **même couleur** (doublons) et de couleur presque identique. Les doublons ne se voient pas à l'écran : un clic sur l'indice affiche son masque.

## 8. Extraction LSB (lot 4)

### 8.1 Paramètres et moteur

`LsbParams` (spec § 7) : `channels` (ordre de lecture, ex. `BGR`, `I` pour les indices de palette), `bits` (positions, 0 à 15 en 16 bits), `bit_order`, `scan` (`rows`/`columns`), `x_reverse`, `y_reverse`, `byte_order`, `offset` (pixels sautés), `length` (`none`, `nul`, `u32be`, `u32le`), `text` (`auto`, `utf8`, `latin1`, `utf16be`, `utf16le`, `stylesuxx`), `max_bytes` (1 Mo, 16 Mo en téléchargement), `frame`.

Une **source** est un couple (canal, position de bit). Chaque source est traduite en un coup (`bytes.translate` vers `0`/`1`) puis entrelacée par tranches (`out[i::k]`) : aucune boucle par pixel. Lecture par colonnes ou inversée : `transpose` de la bande avant lecture. Seuls les pixels nécessaires au plafond sont lus.

Un préréglage (`preset`) **impose** ses valeurs : les champs d'un formulaire (plugin) gardent leurs défauts et ne doivent pas l'écraser. `custom` = aucun préréglage.

### 8.2 Steganography Online (stylesuxx)

Format relevé dans `script.js` (branche gh-pages de `stylesuxx/steganography`) et confirmé sur 3 fichiers produits par l'utilisateur :

- R, G, B, bit 0, ligne par ligne ; l'alpha n'est jamais touché ;
- **le bit 0 de toute l'image est effacé** avant l'écriture (signature exploitable au lot 5) ;
- chaque unité UTF-16 du texte (`charCodeAt`) est écrite **sur 8 bits au moins, sans remplissage au-delà** : `é` sur 8 bits, `œ` sur 9, `€` sur 14, un emoji sur 2 × 16 ;
- aucun terminateur ni longueur : la fin n'est visible que par les zéros qui suivent ;
- le décodeur du site lit 8 bits par 8 bits : il rend `Ø<ß\x89` au lieu de 🎉 et perd tout ce qui suit un `œ` ou un `€`.

`decode_variable_width` retrouve les largeurs par **programmation dynamique** : parmi les découpages possibles (une unité de plus de 8 bits commence forcément par un 1), il garde celui qui maximise la vraisemblance du texte, pondérée par la largeur. Une paire de substitution valide (emoji) compte comme quatre caractères sûrs ; les sélecteurs de variante (`U+FE0F`) sont reconnus. Le modèle est calibré pour le français et l'anglais typographiés (`’ … « » – — œ € ≈ →`, symboles d'énigme `+ = * # @ & %`). Fin du message : 24 bits nuls d'affilée.

Résultat : les 3 fichiers réels et 12 textes typographiés reviennent à l'identique. **Limites** : écritures non latines (grec, chinois) et suites improbables de caractères larges (`œœœ`), trop ambiguës sans modèle de langue.

### 8.3 Route, plugin, atelier

- `POST …/steg/extract` (JSON des paramètres) : résumé (`params_label`, `capacity_bytes`, `length`, `stop`, `header_length`, `file_type`, `text` sur 4 Ko, `hex_dump` sur 512 octets, `coordinates`, `looks_encrypted`, `warnings`). `download: true` : le flux complet en pièce jointe (texte décodé pour stylesuxx). 400 si les paramètres sont invalides ou impossibles pour l'image (canal absent, bit trop haut).
- `looks_encrypted` : texte imprimable, au moins 6 caractères, sans coordonnées, `score_text_fast` < 0,2 ; l'atelier met alors en avant le bouton MetaSolver.
- Plugin, mode `personnalise` : champs `preset`, `channels`, `bits`, `scan`, `byte_order`, `length`, `text_encoding` (et non `text`, nom réservé à l'entrée texte des plugins). Résultat `lsb_text` (pertinence 40 à 85, 95 avec des coordonnées) ou fichier reconnu (85) ; une extraction illisible devient une note. Fonctionne aussi sur un JPEG (spec § 8.2).
- Atelier, onglet **Extraction** : préréglages (Standard, Steganography Online, Standard sur le bit 1, 2 ou 3), formulaire complet, aperçu, vidage hexadécimal, **Télécharger**, **Copier**, **MetaSolver** (ouvre le lanceur de plugins sur le MetaSolver avec le texte en `selectedText`, dans le contexte de la géocache, via `PluginExecutorContribution.openWithContext`).

## 9. Analyse automatique (lot 5)

`analyze_image_bytes(raw, mode='rapide'|'approfondi')` ajoute, pour toute image **sans perte** (le JPEG garde l'analyse du fichier seule), la recherche dans les pixels de `search.py`, frame par frame (1 en rapide, 8 au plus en approfondi).

### 9.1 Combinaisons LSB

| Mode | Combinaisons |
|---|---|
| Rapide | R, G, B, A, L seuls ; RGB, BGR, RGBA, LA ; bits `[0]` et `[0,1]` ; octets MSB et LSB d'abord ; lignes. Indices de palette, bit 0. ~30 essais. |
| Approfondi | Toutes les permutations de canaux ; bits 0 à 7 seuls, `[0,1]`, `[0,1,2]`, `[0,1,2,3]` dans les deux ordres ; lignes et colonnes, à l'endroit et à l'envers ; octets MSB et LSB d'abord ; indices de palette sur les bits 0 à 7. ~3 400 essais (RGB) à ~14 000 (RGBA). |

Le décalage de départ n'est pas cherché : il reste réservé à l'extraction manuelle.

Chaque essai lit 256 octets (`extract_bits` avec un cache des débuts de bandes : seules les lignes ou colonnes utiles sont recadrées, puis orientées) et reçoit une note rapide pour chacune de ses lectures possibles : fichier reconnu, texte jusqu'au premier nul, longueur en tête (u32 gros- ou petit-boutiste), UTF-16, format Steganography Online (seulement si sa signature est présente, § 9.3). Les 20 meilleures lectures sont relues sur 64 Ko.

**Filtres du texte** (mesurés le 2026-12-15) :

| Filtre | Raison |
|---|---|
| ≥ 8 caractères, ≥ 95 % imprimables, ≥ 5 caractères distincts, aucun à plus de 50 % | Bruit, aplats. |
| Pas de période ≤ 8, compression zlib > 30 % (≥ 48 caractères), répétitions immédiates ≤ 25 % | Motifs des bits forts (« DDDDDfffff ») et des dégradés. |
| ≥ 60 % de caractères ASCII courants, ≥ 85 % avec les lettres accentuées et la typographie française | Bruit Latin-1 imprimable (« ÷ÿÿoúï_Sýÿ7 »). |
| Score de langue ≥ 0,3 ou coordonnées ; sinon (texte chiffré) : combinaison simple (canaux courants, bit 0 ou bits 0-1, lignes à l'endroit), ≥ 12 caractères, ≥ 85 % de lettres, chiffres, espaces | Les milliers d'essais de l'approfondi font sortir par hasard de courtes suites imprimables : leur score de langue est 0,00, celui des vrais messages 0,84 à 1,0 (coordonnées 0,49). |

Doublons écartés : même texte, texte qui en prolonge un autre (lecture sans fin nette), texte qui est le **miroir** d'un résultat (lecture inversée bits faibles d'abord). À égalité, la combinaison la plus simple l'emporte. 5 résultats LSB au plus par frame.

### 9.2 Plans de bits, QR, transparence

- Pour chaque plan : part de pixels à 1 et part de pixels identiques à leur voisin de droite, calculées pour tous les bits d'un canal d'un seul **OU exclusif** entre la bande et elle-même décalée (entiers Python géants), puis un `translate` par bit (~0,26 s par canal sur 12 Mpx).
- **Plan anormal** (bits 0 à 2) : non constant, ≥ 75 % de voisins identiques (bruit : ~50 %), et au moins 15 points de plus que le plan juste au-dessus — dans une image naturelle, la régularité croît avec le poids du bit. Images à palette exclues (la quantification crée des plans réguliers).
- **QR** : pyzbar ne lit que les plans anormaux (et, en approfondi, les plans réguliers) : 1,2 s sur un plan de bruit de 12 Mpx, 0,08 s sur un aplat. Pas de générateur de QR dans le venv : la lecture est testée en simulant pyzbar ; le rendu exact des plans est testé au lot 2.
- **Transparence** : au moins 256 pixels d'alpha nul portant au moins deux couleurs, la deuxième sur ≥ 1 % d'entre eux.

### 9.3 Signature de Steganography Online

Bit 0 de R, G, B : au moins 8 bits à 1, et tous situés dans les 2 % du début du flux (64 bits au moins). Si un texte lu en RGB bit 0 existe, la signature est mentionnée dans son détail ; sinon, résultat `stylesuxx_signature` (65).

### 9.4 Pertinences

| Résultat | `kind` | Pertinence |
|---|---|---|
| Coordonnées (texte LSB, QR) | — | 95 |
| QR code dans un plan | `qr_code` | 90 |
| Fichier dans les bits faibles | `embedded_file` | 85 |
| Texte dans les bits faibles | `lsb_text` | 50 à 80 (≥ 16 car.) ; 40 à 70 sinon |
| Signature Steganography Online | `stylesuxx_signature` | 65 |
| Dessin possible dans un plan, couleurs sous la transparence | `structured_plane`, `hidden_under_alpha` | 60 |
| Couleurs suspectes (`colors.py`, image sans perte) | `color_anomaly` | 55 |

### 9.5 Calibrage et durées (2026-12-15)

- Corpus : chaque message LSB sort premier dans le mode qui couvre ses réglages ; dessins dans B0, R1, PNG 16 bits, texte sous la transparence, couleurs presque identiques, doublons de palette : tous signalés en tête. Images propres (13, les deux modes) : rien au-dessus de 40.
- **Images réelles d'énigmes** (listings de l'utilisateur hébergés hors de geocaching.com, analysées en mémoire) : 35 PNG en rapide, 41 PNG/GIF en approfondi : **aucune alerte** ; 0,15 s en moyenne, 0,8 s au plus.
- 12 Mpx (photo simulée) : rapide **1,6 s**, approfondi **14,5 s** (cibles de la spec : 2 s et 30 s).
- Correction du lot 1 trouvée en route : un lien mort qui renvoie une page HTML était signalé comme « page HTML cachée » (85). Un fichier qui n'est pas une image donne désormais un avertissement et aucun résultat.

### 9.6 Galerie et plugin

- Menus : « Analyse stégano rapide » et « Analyse stégano approfondie (≈15 s) ». Plugin sur toute une cache (`geocache_id`) : l'approfondi repasse en rapide (note dans le résumé).
- Inspecteur : chaque indice qui se vérifie dans l'atelier a un bouton **Voir dans l'atelier**, qui ouvre l'atelier sur le plan (`structured_plane`, `qr_code`), la transparence révélée, l'onglet Couleurs ou l'onglet Extraction réglé et lancé avec les paramètres trouvés (`data.lsb`). L'événement `open-geocache-steg-workshop` porte alors `target` et `requestId` (nouvelle ouverture de l'onglet) ; la cible n'est pas mémorisée pour la restauration des onglets.

## 10. Comparaison de deux images (lot 6)

### 10.1 Moteur et routes

- On compare les frames **telles qu'elles s'affichent** : `WorkshopImage.composited(frame)`, en RGBA 8 bits. Pour un GIF animé, c'est la frame recomposée par Pillow comme pendant l'animation. Un GIF enregistre souvent ses frames suivantes **rognées** sur la zone qui change (Pillow le fait toujours) : décodée seule (§ 7.2), la frame 2 aurait l'image de fond partout ailleurs, et la différence n'aurait aucun sens.
- Vues de `render` (avec `other=<image_id>` et `other_frame`) :
  - `xor` : OU exclusif octet par octet, brut comme StegSolve (entiers géants : Pillow ne fait le XOR que sur des images 1 bit) ;
  - `diff` : écart absolu par composante, multiplié par `gain` (1 à 255). Sans gain, l'écart maximal est étiré jusqu'à 255 : un écart de 1 niveau devient blanc ;
  - `overlay` : `Image.blend`, `opacity` de 0 à 100 (50 par défaut). 0 et 100 rendent chaque image seule : le clignotement alterne ces deux vues.
- Les couleurs ignorent la transparence (RVB des pixels transparents compris) ; les statistiques, elles, la comptent.
- `GET …/steg/compare?other=&frame=&other_frame=` : `same_size`, l'autre image (`format`, taille, `frame_count`, avertissements), puis `identical`, `differing_pixels`, `differing_ratio`, `alpha_only_pixels`, écarts par canal, `max_delta`, `bbox` (rectangle des écarts, bornes exclusives) et des notes (écarts de 1 à 2 niveaux, transparence seule, plus de la moitié des pixels, JPEG). Tailles différentes : réponse 200 avec `same_size: false` et `error` (le widget a besoin du nombre de frames de l'autre image) ; les vues, elles, répondent 400.
- La même image et la même frame des deux côtés : 400. Clé de cache et `ETag` d'une vue de comparaison : elles comprennent la **version de l'autre image**.
- `derive` accepte ces vues ; le titre nomme l'autre image : « Moulin — Différence avec « Moulin bis » (gain automatique) », « Anim — XOR avec la frame 2 — frame 1 ».
- Durées sur 12 Mpx : statistiques 0,3 s, XOR 0,15 s, différence 0,07 s (plus l'encodage PNG).

### 10.2 Onglet Comparer

- Vignettes des images de la cache (`GET /api/geocaches/<id>/images`). L'image ouverte n'est proposée que si elle a plusieurs frames, pour comparer ses frames entre elles.
- Une fois l'image choisie, la vue passe d'elle-même sur **Différence** (gain automatique), sauf si les images sont identiques. Si une vue de comparaison est déjà affichée, elle suit la nouvelle image ou la nouvelle frame.
- Statistiques, notes, bouton **Zoomer** sur la zone des écarts. Boutons **XOR**, **Différence** (gain automatique, × 1 à × 64, « tout écart en blanc »), curseur **Superposition** (appliqué 200 ms après le dernier mouvement).
- **Clignotement** : bouton (alternance toutes les 500 ms ; l'arrêt rend la vue en cours) ou barre d'espace (une image puis l'autre, à la main). `Échap`, les flèches ou le choix d'une vue l'arrêtent. Les deux images sont préchargées et ne sont pas estompées pendant le chargement.
- Un clic sur l'image affiche aussi le pixel de l'image comparée (route `pixel` de l'autre image ; pour un GIF, valeurs de la frame décodée seule).

### 10.3 Vérifications (2026-12-15)

- Corpus : photo et copie avec un mot à +1 niveau ; GIF de deux frames, mot écrit avec l'indice voisin (couleur à un niveau d'écart), frame 2 rognée par Pillow. Dans les deux cas, différence, XOR, nombre de pixels et rectangle des écarts correspondent **exactement** au masque du mot.
- Copie de la base de l'utilisateur : 58 paires d'images de même taille dans une même cache, 0,05 à 0,08 s par comparaison ; les photos différentes sont signalées « différentes partout » (notes JPEG et « plus de la moitié »), un doublon exact « identique ». Aucun GIF animé stocké localement : les frames ne sont vérifiées que sur le corpus.
