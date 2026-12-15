# Stéganographie des images — documentation technique

> État au 2026-12-15 : **lots 1 à 3 livrés** (structure du fichier et métadonnées ; atelier, socle ; couleurs et palettes). Spec et lots suivants : [steganographie-spec.md](steganographie-spec.md).

## 1. Vue d'ensemble

| Pièce | Fichier | Rôle |
|---|---|---|
| Moteur | `backend/gc_backend/steganography/` | Reçoit des octets et rend des résultats sérialisables. Ni Flask ni base, sauf `loader.py` et `workshop.py`. |
| Plugin | `plugins/official/steg_image_analyzer/` | Lit les entrées, charge les octets via `loader`, appelle le moteur, met en forme. `heavy_cpu` : exécuté dans le sous-processus worker. |
| Routes | `backend/gc_backend/blueprints/steganography.py` | `carve` (lot 1) ; `info`, `render`, `pixel`, `derive` (atelier, lot 2). |
| Galerie | `frontend/.../geocache-images-steg.tsx` + `geocache-images-panel.tsx` | Actions « Analyse stégano » et « Atelier stégano… », badge `STEG`, section de l'inspecteur, bouton Extraire. |
| Atelier | `frontend/.../geocache-steg-workshop-widget.tsx` + `geocache-steg-workshop-contribution.ts` | Onglet de la zone principale, un par image (§ 7). |

## 2. Le moteur

| Module | Contenu |
|---|---|
| `analysis.py` | `analyze_image_bytes(raw, mode, source_url, used_original) -> ImageAnalysis`, le point d'entrée. Assemble les résultats et les trie par pertinence. |
| `image_context.py` | `ImageContext` : octets, structure, format, taille, mode natif, profondeur (lue dans IHDR pour un PNG). `native(frame)` rend l'image **sans conversion**. Les frames d'un GIF animé sont décodées isolément (`gif_frame_bytes`, § 7.2). Limite de 50 Mpx. |
| `png16.py` | `decode_png16` : PNG à 16 bits par composante décodé en Python pur (zlib + annulation des 5 filtres), chaque canal en deux plans d'octets (fort, faible). Limite de 4 Mpx (~2,4 s pour 2 Mpx en filtre Paeth). `encode_png16` sert aux tests. |
| `transforms.py` | `WorkshopImage` (frames découpées en canaux R, G, B, A, L, I), `views()`, `render(ViewParams)`, `pixel(x, y)`, `info()`. |
| `workshop.py` | `open_workshop_image(id)` (avec cache), `render_png`, `render_etag`. Lit la version de l'image en base. |
| `cache.py` | `LruCache` ; `workshop_images` (3 images ouvertes), `rendered_pngs` (64 Mo de rendus). |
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
| `backend/tests/test_steganography_routes.py` | Routes `carve`, `info`, `render` (ETag, 304, cache), `pixel`, `derive`, `colors` (24 tests). |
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
