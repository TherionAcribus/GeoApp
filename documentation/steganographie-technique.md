# Stéganographie des images — documentation technique

> État au 2026-12-14 : **lot 1 livré** (structure du fichier et métadonnées). Spec et lots suivants : [steganographie-spec.md](steganographie-spec.md).

## 1. Vue d'ensemble

| Pièce | Fichier | Rôle |
|---|---|---|
| Moteur | `backend/gc_backend/steganography/` | Reçoit des octets et rend des résultats sérialisables. Ni Flask ni base, sauf `loader.py`. |
| Plugin | `plugins/official/steg_image_analyzer/` | Lit les entrées, charge les octets via `loader`, appelle le moteur, met en forme. `heavy_cpu` : exécuté dans le sous-processus worker. |
| Routes | `backend/gc_backend/blueprints/steganography.py` | Lot 1 : `GET /api/geocache-images/<id>/steg/carve`. |
| Galerie | `frontend/.../geocache-images-steg.tsx` + `geocache-images-panel.tsx` | Action « Analyse stégano », badge `STEG`, section de l'inspecteur, bouton Extraire. |

## 2. Le moteur

| Module | Contenu |
|---|---|
| `analysis.py` | `analyze_image_bytes(raw, mode, source_url, used_original) -> ImageAnalysis`, le point d'entrée. Assemble les résultats et les trie par pertinence. |
| `image_context.py` | `ImageContext` : octets, structure, format, taille, mode natif, profondeur (lue dans IHDR pour un PNG). `native(frame)` rend l'image **sans conversion**. Limite de 50 Mpx. |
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
| `backend/tests/steganography_corpus.py` | Corpus généré : 14 cas cachés, 7 images propres (photo avec vignette EXIF et XMP, PNG GIMP, palette, GIF animé, profil ICC, MPO, remplissage). |
| `backend/tests/test_steganography_engine.py` | Corpus, structures, signatures, règles d'URL (42 tests). |
| `backend/tests/test_steganography_routes.py` | Route `carve` (8 tests). |
| `plugins/official/steg_image_analyzer/test_steg_image_analyzer.py` | Plugin : base en mémoire et faux réseau (8 tests). |
