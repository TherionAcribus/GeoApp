# Stéganographie des images — spécification

> Spec du 2026-12-14. Elle découle d'un tour d'horizon fait par un autre assistant, relu et corrigé contre le code de GeoApp. Les points marqués **vérifié** ont été testés dans le venv du backend (Pillow 12.2, Python 3.12).
> À implémenter lot par lot. Chaque lot doit être utilisable et testé avant de passer au suivant.
>
> **Avancement** : lot 1 livré le 2026-12-14, lots 2 à 6 le 2026-12-15 (voir [steganographie-technique.md](steganographie-technique.md)). Les 6 lots de la spec sont livrés ; restent les pistes « Plus tard ».
>
> **Écarts au lot 5** : ajouts non prévus, chacun calibré sur images réelles — plans de bits « structurés » (dessin possible, QR lu seulement là), couleurs sous la transparence, signature de Steganography Online (le décodage à largeur variable n'est tenté qu'en sa présence), filtre de langue pour les combinaisons exotiques, bouton « Voir dans l'atelier ». Le décalage de départ n'est pas cherché automatiquement. Le JPEG reste à l'analyse du fichier seule dans les deux modes automatiques.
>
> **Écarts au lot 4** : le format réel de Steganography Online diffère de l'hypothèse du tour d'horizon — pas de terminateur (le bit 0 de toute l'image est effacé), caractères écrits sur 8 bits **au moins** (au-delà de 255, 9 à 16 bits sans remplissage). Le préréglage le décode par programmation dynamique, mieux que le site lui-même. Champ du plugin `text_encoding` au lieu de `text` (nom réservé).
>
> **Écarts au lot 3** : l'inventaire des couleurs a sa propre route (`steg/colors`) au lieu d'alourdir `info`. Les « couleurs presque identiques » ne sont signalées qu'avec des garde-fous mesurés sur les images réelles (pas de JPEG, ≥ 30 pixels, dominante peu entourée, traits pleins) : sans eux, un logo anticrénelé déclenchait 31 alertes. Vue supplémentaire `index_isolate` (masque d'un indice de palette).

---

## 1. Objectif

Repérer ce qu'un propriétaire de cache a pu cacher **dans les images** de la galerie : bits de poids faible, plans de bits, couleurs presque identiques, palette trafiquée, pixels transparents, métadonnées, fichier collé à la fin de l'image.

On veut deux outils complémentaires, qui partagent un même moteur :

| Outil | Rôle | Équivalent connu |
|---|---|---|
| **Atelier stégano** | Exploration visuelle, à la main : plans de bits, palettes, couleurs, transparence, inspection d'un pixel | StegSolve |
| **Plugin `steg_image_analyzer`** | Analyse automatique : structure du fichier, extraction LSB par essai des combinaisons, classement des résultats, détection de coordonnées | zsteg |

L'atelier passe **avant** l'analyse automatique. On s'en sert aussi pour comprendre et vérifier ce que l'analyse trouve.

**Hors périmètre de cette spec** : audio, vidéo, coefficients DCT des JPEG, F5/OutGuess. OpenStego, Steghide et la stéganographie dans les textes sont des lots ultérieurs (§ 11).

---

## 2. Constats techniques (vérifiés)

1. **NumPy n'est pas installé** dans `backend/.venv`, et on n'en a pas besoin. Mesures sur une image RGB de 20 Mpx :
   | Opération | Temps |
   |---|---|
   | `Image.tobytes()` | 33 ms |
   | Plan de bits rendu en image (`split` + `point`) | 24 ms |
   | LSB, 4 Ko en tête de flux | 0,13 ms |
   | LSB, flux complet (7,5 Mo) | 160 ms |
   | LSB, un seul canal (`raw[offset::3]`) | 60 ms |
   | Lecture par colonnes (`transpose`) | 66 ms |

   Technique : `bytes.translate` avec une table qui renvoie `b'0'`/`b'1'` selon le bit voulu, puis `int(s, 2).to_bytes(...)`. Pour plusieurs bits par composante, on construit un `bytearray` de taille `n × len`, on remplit `out[k::n]` avec la traduction du bit k, puis on regroupe. Ne pas utiliser `getdata()`, déprécié dans Pillow 12 et voué à disparaître dans Pillow 14.

2. **Les octets d'origine sont conservés.** `write_image_file` ([image_storage.py](../backend/gc_backend/geocaches/image_storage.py)) écrit la réponse HTTP telle quelle. `GET /api/geocache-images/<id>/raw` sert le fichier stocké, ou télécharge l'original côté serveur. Limite : 15 Mo par image (`MAX_IMAGE_DOWNLOAD_BYTES`).

3. **Un PNG à 16 bits par canal est tronqué par Pillow.** Un PNG RGB 48 bits s'ouvre en mode `RGB` 8 bits : `0x1234` est lu comme `0x12`, sans avertissement. Les bits faibles sont perdus. Un décodeur dédié est nécessaire (§ 4.2).

4. **Le RVB sous les pixels transparents survit dans Pillow** : un pixel `(10, 20, 30, 0)` est relu à l'identique. En revanche, un `<canvas>` du navigateur stocke l'alpha prémultiplié et met ce RVB à zéro. Il peut aussi appliquer le gamma ou le profil couleur du fichier. **Toute transformation est donc calculée par le backend** ; le navigateur n'affiche que des images déjà calculées.

5. **Une recompression détruit tout LSB, et geocaching.com recompresse tout.** Vérifié au lot 1 sur la base locale : 340 des 1 090 images de galerie pointent vers `img.geocaching.com/cache/large/` (version réduite), et les photos des logs vers `/cache/log/large/`. Retirer `large/` (ou le suffixe S3 `_l`) donne une version plus grande, mais **toute image hébergée par geocaching.com est convertie en JPEG** : une URL `.png` ou `.gif` sert un JPEG, et un GIF animé y devient une image fixe. Les énigmes stéganographiques utilisent donc des images hébergées ailleurs. Le lot 1 télécharge la plus grande version et prévient l'utilisateur (`source.py`).

6. **Analyser les bits faibles d'un JPEG n'a pas de sens** : la compression les a déjà brouillés. Pour un JPEG, l'analyse automatique se limite à la structure, aux métadonnées et aux données ajoutées après la fin du fichier, sauf en mode Personnalisé. L'atelier affiche quand même les plans de bits : un dessin caché dans les bits **forts** survit à la compression.

7. **Pillow perd les indices des frames d'un GIF animé** (constaté au lot 2) : toute frame après la première qui a sa propre palette est convertie en RGB et superposée aux précédentes. L'atelier décode chaque frame isolément à partir des blocs GIF (`ImageContext.gif_frame_bytes`).

---

## 3. Architecture

```
backend/gc_backend/steganography/        ← moteur partagé (pas de Flask, pas de DB)
    __init__.py
    image_context.py      chargement unique, représentations natives (§ 4)
    png16.py              décodeur des PNG à 16 bits par canal (§ 4.2)
    file_structure.py     segments JPEG / blocs PNG / GIF, données de fin de fichier
    signatures.py         signatures de fichiers (ZIP, PNG, JPEG, GIF, PDF, 7z, RAR, gzip, BMP, WAV, MP3, texte UTF-16…)
    metadata.py           tEXt/zTXt/iTXt, COM, XMP, IPTC, commentaire GIF (en plus de l'EXIF)
    transforms.py         rendus de l'atelier (plans, canaux, palette, couleurs…)
    colors.py             comptage des couleurs, couleurs rares, doublons de palette
    lsb.py                extraction LSB paramétrable (§ 7)
    search.py             analyse automatique : combinaisons, filtres, classement (§ 8)
    analysis.py           point d'entrée analyze_image_bytes (lot 1), appellera search.py
    relevance.py          pertinence des textes (coordonnées, langue)
    source.py             règles d'hébergement (version la plus grande, avertissements)
    loader.py             choix des octets d'une image de la galerie (seul module avec base et réseau)
    results.py            types de résultats (dataclasses sérialisables)
    cache.py              cache LRU des contextes et des rendus (§ 5.3)

backend/gc_backend/blueprints/steganography.py   ← routes de l'atelier
plugins/official/steg_image_analyzer/            ← plugin fin : lit les entrées, appelle le moteur, met en forme
    plugin.json, main.py, README.md, test_steg_image_analyzer.py
frontend/theia-extensions/zones/src/browser/
    geocache-steg-workshop-widget.tsx            ← atelier (widget de la zone principale)
```

**Pourquoi le moteur n'est pas dans le dossier du plugin** : l'atelier passe par une route du backend, pas par l'exécution d'un plugin. La route et le plugin doivent importer le même code. On suit donc le modèle de `gc_backend/plugins/code_solving` : un module du backend, que le plugin importe avec le repli `sys.path` habituel (cf. `plugins/official/enigma/main.py`). Le moteur ne dépend ni de Flask ni de la base : il reçoit des octets et rend des objets, ce qui le rend testable seul.

**Plugin** : `heavy_cpu: true`, pour qu'un mode Approfondi trop long puisse vraiment être tué au délai. Conséquence (cf. `subprocess_runner.py`) : pas de `plugin_manager` dans le sous-processus. Le plugin ne peut pas appeler d'autres plugins ; il importe directement `pyzbar`, en option, et `detect_gps_coordinates`, comme le fait déjà `qr_code_detector`.

---

## 4. `ImageContext`

Chargé **une fois** par analyse ou par session d'atelier, à partir des octets d'origine.

### 4.1 Représentations

| Attribut | Contenu | Calculé |
|---|---|---|
| `raw: bytes` | Octets du fichier | à la création |
| `format`, `size`, `frame_count` | Ce que dit Pillow | à la création |
| `native_mode`, `bit_depth` | Mode Pillow (`P`, `L`, `LA`, `RGB`, `RGBA`, `I;16`…) et profondeur réelle, lue dans l'en-tête IHDR pour un PNG | à la création |
| `native(frame)` | Image dans son mode natif, **jamais convertie** | à la demande |
| `palette(frame)` | Liste des entrées RGB(A) d'une image `P`, plus la transparence (`info['transparency']`) | à la demande |
| `indices(frame)` | Octets des indices de palette | à la demande |
| `rgba(frame)` | Version RGBA pour les analyses qui en ont besoin | à la demande, mise en cache |
| `channel_bytes(frame, order)` | Composantes entrelacées selon l'ordre demandé (`RGB`, `BGR`, `RGBA`…), en lignes ou en colonnes | à la demande, mise en cache |
| `sample_bits` | 8 ou 16 | à la création |

Règles :
- Ne **jamais** passer en RGBA par défaut. Une image `P` est analysée sur ses indices **et** sur ses couleurs : ce sont deux sources d'information distinctes.
- `L`/`LA` : un seul canal de couleur (gris), plus l'alpha éventuel.
- GIF animé et APNG : chaque frame est accessible par `frame=n` (0 par défaut).
- Plafond : 50 Mpx. Au-delà, erreur explicite plutôt que de saturer la mémoire.

### 4.2 PNG à 16 bits par canal

Si l'en-tête IHDR indique 16 bits par canal en mode couleur (types 2 et 6), `png16.py` décode les données lui-même : concaténation des blocs IDAT, `zlib`, puis annulation des filtres PNG (None, Sub, Up, Average, Paeth). Les composantes sont rendues sur 16 bits, plans 0 à 15. Python pur suffit jusqu'à environ 5 Mpx. Au-delà, avertir et proposer seulement les 8 bits forts. Ces images sont rares en géocaching ; l'essentiel est de ne pas perdre les bits faibles **sans le dire**. Le niveau de gris 16 bits (`I;16`) est géré nativement par Pillow : il faut le vérifier par un test.

---

## 5. Routes de l'atelier

Blueprint `steganography.py`. Toutes les routes prennent `?frame=n` (0 par défaut). Les octets sont lus comme dans `split_animated_gif` : fichier stocké d'abord, téléchargement de l'original sinon.

### 5.1 Routes

| Méthode | Route | Rend |
|---|---|---|
| GET | `/api/geocache-images/<id>/steg/info` | Format, taille, mode natif, profondeur, nombre de frames, canaux disponibles, palette (entrées, nombre de pixels par entrée, doublons de couleur signalés), nombre de couleurs distinctes, liste des couleurs (§ 9.2), avertissements (version recompressée, JPEG, PNG 16 bits) |
| GET | `/api/geocache-images/<id>/steg/render?t=<transformation>&…` | Un PNG (`image/png`) |
| GET | `/api/geocache-images/<id>/steg/pixel?x=&y=` | Valeurs natives du pixel : indice de palette, R G B A, hexadécimal, binaire de chaque composante |
| POST | `/api/geocache-images/<id>/steg/derive` | Crée une image dérivée à partir des mêmes paramètres que `render` (§ 5.4) |

### 5.2 Transformations de `render`

Lot 2 : `original`, `inverse`, `channel` (`c`=R/G/B/A/L/I), `bitplane` (`c`, `bit`), `alpha_reveal` (RVB avec alpha forcé à 255), `alpha_mask`.
Lot 3 : `random_colormap` (`seed`), `palette_index` (`seed`), `color_isolate` (`color`, `tol`), `equalize`, `amplify` (`c`, `bits` = nombre de bits faibles gardés, étirés sur 0-255).
Lot 6 : `xor`, `diff`, `overlay` (avec `other=<image_id>`).

Les plans de bits et les masques sont rendus en mode `1` : encodage rapide et fichier PNG très léger.

### 5.3 Cache

- `cache.py` : un LRU **par processus**, protégé par un verrou, qui garde au plus 4 `ImageContext`, clé `(image_id, sha256 ou stored_path + mtime, frame)`. Le SHA-256 est déjà calculé au stockage.
- Un second LRU garde les PNG déjà rendus, dans la limite de 64 Mo, clé `(clé du contexte, paramètres normalisés)`.
- Les réponses de `render` portent un `ETag` dérivé de cette clé et `Cache-Control: private, max-age=3600`. Le navigateur réutilise donc un rendu quand on revient avec les flèches.

### 5.4 Image dérivée

Même mécanisme que `split_animated_gif` : `write_image_file` + `GeocacheImage(parent_image_id=racine, derivation_type=_next_derivation_type(…, 'steg'))`. Le titre décrit la transformation (« Plan bleu 0 », « Couleur #FFFFFE ± 0 »…). L'image obtenue profite de tout ce que la galerie sait déjà faire : OCR, QR, chat IA, éditeur.

---

## 6. Lots

### Lot 1 — Fondations et structure du fichier

**Moteur** : `image_context.py` sans `png16`, `file_structure.py`, `signatures.py`, `metadata.py`, `results.py`.
- Découpe de la structure : segments JPEG jusqu'à EOI, blocs PNG jusqu'à IEND, blocs GIF jusqu'au trailer `0x3B`.
- **Données en fin de fichier** : tout ce qui suit la fin logique. On donne la taille, le type reconnu par signature et un aperçu en texte ou en hexadécimal.
- **Fichiers imbriqués** : signatures recherchées dans tout le fichier, et pas seulement à la fin, en écartant les faux positifs évidents (le marqueur JPEG qui ouvre le fichier lui-même).
- **Métadonnées** que `exif_reader` ne lit pas : blocs texte des PNG (`tEXt`/`zTXt`/`iTXt`), blocs PNG inconnus ou privés, commentaire JPEG (COM), XMP, IPTC, segments APPn inattendus, extensions de commentaire des GIF.

**Plugin** `steg_image_analyzer` : entrées `geocache_id` et `images` (même convention que `exif_reader`), plus `mode` (`rapide` seulement à ce stade). Sortie au format standardisé (`results`, `summary`, `plugin_info`) et `findings: [{kind, title, detail, preview, relevance, data}]`. Les coordonnées trouvées dans un texte passent par `detect_gps_coordinates`.

**Galerie** : une entrée « Analyse stégano » dans le menu `…` et dans le clic droit. Le résultat est rangé dans `detected_features.steg_image_analyzer` et affiché dans la section Analyse de l'inspecteur. Badge `STEG` (violet) quand au moins un résultat atteint une pertinence de 50 ou plus. Avertissement visible si l'image n'est pas stockée et que son URL désigne une version recompressée.

**Extraction** (ajoutée en cours de lot) : route `GET /api/geocache-images/<id>/steg/carve?offset=&length=` et bouton « Extraire » sur les fichiers trouvés. Sans elle, une archive repérée resterait inaccessible.

**Corpus** (§ 10) : mise en place du générateur et des premiers cas.

**Acceptation** : un JPEG suivi d'un ZIP est signalé (type, taille, décalage) ; un PNG avec `tEXt` « N 48° 51.123 E 002° 17.456 » sort des coordonnées détectées ; les images propres du corpus ne déclenchent aucun résultat au-dessus de 50.

### Lot 2 — Atelier : socle

**Backend** : `transforms.py` (transformations du lot 2), `cache.py`, blueprint (`info`, `render`, `pixel`, `derive`), `png16.py`.

**Widget** `GeocacheStegWorkshopWidget` (zone principale), ouvert par un événement `open-geocache-steg-workshop`, sur le modèle de `open-geocache-image-editor` ([geocache-image-editor-frontend-contribution.ts](../frontend/theia-extensions/zones/src/browser/geocache-image-editor-frontend-contribution.ts)). Entrée « Atelier stégano » dans le menu `…` et dans le clic droit de la galerie.
- **Vue** : zoom à la molette, déplacement, `image-rendering: pixelated` au-delà de 100 %. Sélecteur de frame pour les GIF et APNG.
- **Navigation à la StegSolve** : ← → parcourent la suite Original → Inversée → R7…R0 → G7…G0 → B7…B0 → A7…A0 (selon les canaux présents) → canaux R, G, B, A complets → Transparence révélée. L'intitulé de la vue en cours est affiché en grand.
- **Grille des plans** : un bouton par plan (canal × bit) pour sauter directement à l'un d'eux.
- **Inspection** : un clic sur l'image affiche x, y et les valeurs natives (route `pixel`).
- **Actions sur la vue en cours** : « Enregistrer comme dérivée », « QR », « OCR ». Les deux dernières créent d'abord la dérivée, puis lancent le plugin existant sur elle.
- Avertissements de `info` affichés en bandeau (JPEG, version recompressée, PNG 16 bits réduit à 8).

**Acceptation** : un PNG du corpus qui cache un texte noir et blanc dans B0 le montre lisiblement sur le plan bleu 0 ; une image RGBA qui cache du texte sous alpha=0 le montre en « Transparence révélée » ; un QR caché dans R1 est décodé par le bouton QR ; les allers-retours avec les flèches sur une image de 12 Mpx déjà vue répondent sans nouveau décodage (cache).

### Lot 3 — Atelier : couleurs et palettes

**Backend** : `colors.py`, transformations du lot 3.
- **Liste des couleurs** : si l'image compte au plus 4 096 couleurs distinctes (`getcolors`), on les liste toutes avec leur nombre de pixels, triées par fréquence. Au-delà, on liste les 64 couleurs les plus rares et les couleurs isolées (comptées une seule fois).
- **Doublons de palette** : deux indices qui portent la même couleur, ou des couleurs à moins de 3 niveaux d'écart par composante, sont signalés. C'est un piège classique.
- `random_colormap` : chaque couleur distinct (ou chaque indice, pour une image `P`) reçoit une couleur aléatoire bien contrastée ; la graine change à chaque clic sur « Autre tirage ».
- `palette_index` : affiche les indices et non les couleurs. Deux indices de même couleur deviennent visibles.
- `color_isolate` : masque noir et blanc des pixels dont la couleur est à moins de `tol` (distance max par composante, curseur de 0 à 32) de la couleur choisie.
- `equalize` (`ImageOps.equalize`) et `amplify` : font ressortir des écarts de 1 à 3 niveaux.

**Widget** : panneau des couleurs (pastille, hexadécimal, nombre de pixels, marque « rare » ou « doublon »). Un clic sur une couleur affiche son masque, avec le curseur de tolérance. Un clic sur un pixel de l'image sélectionne sa couleur. Histogramme par canal (lot 3, en option si le temps manque).

**Acceptation** : texte en #FFFFFE sur fond #FFFFFF → visible en un clic sur la couleur #FFFFFE, et aussi par `random_colormap` ; GIF du corpus dont la palette porte deux entrées blanches → doublon signalé, message visible en `palette_index`.

### Lot 4 — Extraction LSB à la main et préréglages

`lsb.py` (paramètres au § 7), section « Extraction » dans l'atelier : paramètres, aperçu texte et hexadécimal des 4 premiers Ko, type de fichier reconnu, téléchargement du flux complet, « Envoyer au MetaSolver » quand le texte paraît chiffré. Même mode « personnalisé » dans le plugin.

**Préréglages** :
- **Standard** : RGB, bit 0, lignes, octets en MSB d'abord, arrêt au premier octet nul.
- **Steganography Online (stylesuxx)** : *ne pas coder de mémoire.* Produire 3 fichiers avec l'outil réel (texte ASCII, accents, emoji), les ranger dans le corpus avec le texte attendu, et régler le préréglage jusqu'à les relire tous les trois. D'après la lecture du code de l'outil faite pendant le tour d'horizon : 1 bit, ordre RGB, alpha ignoré, lecture en lignes, caractères par groupes de 8 bits. À confirmer par ces fichiers.
- **Bit n** : comme Standard, sur un autre bit. La cache GC6ADWA cache son message dans un autre bit que le dernier.

**Acceptation** : chaque cas LSB du corpus est relu exactement avec ses paramètres connus ; les 3 fichiers stylesuxx sont relus par leur préréglage.

### Lot 5 — Analyse automatique

`search.py` et les modes `rapide`, `approfondi` et `personnalise` du plugin (§ 8). L'option du mode est proposée au lancement depuis la galerie, Rapide par défaut. L'analyse en lot de toutes les images d'une cache n'est proposée qu'en Rapide.

**Acceptation** : sur le corpus, tous les messages cachés sortent premiers ou deuxièmes de leur image ; aucun faux positif au-dessus de 50 sur les images propres ; le mode Rapide prend moins de 2 s sur une image de 12 Mpx, et le mode Approfondi moins de 30 s.

### Lot 6 — Comparaison de deux images

Transformations `xor`, `diff` (valeur absolue, amplifiée), `overlay` (transparence réglable). Clignotement entre les deux images dans le widget (bascule toutes les 500 ms, ou à la main avec la barre d'espace). La seconde image se choisit parmi celles de la cache, frames de GIF comprises. Si les tailles diffèrent, on refuse avec un message ; pas de redimensionnement.

> **Écarts du lot 6** :
> - les frames sont comparées **telles qu'elles s'affichent** (recomposées), et non décodées seules comme dans le reste de l'atelier : un GIF enregistre souvent ses frames suivantes rognées sur la zone qui change ;
> - ajouts : route `compare` (nombre de pixels qui diffèrent, zone, écart maximal, notes), bouton « Zoomer » sur la zone, pixel de l'image comparée à l'inspection, `Échap` pour arrêter le clignotement ;
> - le clignotement alterne deux vues `overlay` (opacité 0 et 100) plutôt que les « Original » : elles ont la même taille et la même composition des frames que les autres vues de comparaison.

---

## 7. Paramètres LSB

| Paramètre | Valeurs | Défaut |
|---|---|---|
| `channels` | Séquence ordonnée parmi R, G, B, A (ou L, ou I pour les indices de palette) : `RGB`, `BGR`, `R`, `RGBA`, `ABGR`… | `RGB` |
| `bits` | Ensemble de positions, 0 à 7 (0 à 15 en 16 bits) : `[0]`, `[1]`, `[0,1]`, `[0,1,2]`… | `[0]` |
| `bit_order_in_component` | Bits d'une composante pris du fort au faible, ou l'inverse | fort → faible |
| `scan` | `rows` (lignes) ou `columns` (colonnes) | `rows` |
| `x_reverse`, `y_reverse` | Lecture de droite à gauche, de bas en haut | non |
| `byte_order` | Octets assemblés MSB d'abord ou LSB d'abord | MSB |
| `offset_pixels` | Pixel de départ | 0 |
| `length` | `none`, `nul` (arrêt au premier 0), `u32be` / `u32le` (longueur en tête, en octets ou en bits ; plausible seulement si elle tient dans la capacité) | `nul` |
| `max_bytes` | Plafond de sortie | 1 Mo |

Le flux est rendu en octets bruts, puis décodé comme du texte UTF-8, de l'UTF-16 (si c'est vraisemblable) ou du Latin-1, et passé à la détection de signatures.

---

## 8. Analyse automatique

### 8.1 Stratégie

Comme zsteg : **on teste les débuts de flux, et on n'extrait en entier que ce qui promet.**
1. Pour chaque combinaison, on extrait les 256 premiers octets (environ 0,1 ms, cf. § 2).
2. Note rapide : part de caractères imprimables, signature de fichier au début, longueur en tête plausible, texte UTF-16 vraisemblable.
3. On extrait jusqu'à 64 Ko seulement pour les 20 meilleures combinaisons, puis on les note pour de bon (§ 8.3).
4. Les représentations (`channel_bytes` en lignes et en colonnes, à l'endroit et à l'envers) sont calculées **une fois** et partagées entre toutes les combinaisons.

### 8.2 Modes

| Mode | Contenu |
|---|---|
| **Rapide** | Structure et métadonnées (lot 1). LSB sur `R`, `G`, `B`, `A`, `RGB`, `BGR`, `RGBA` × bits `[0]`, `[0,1]` × MSB/LSB × lignes. Indices de palette, bit 0. QR sur le plan 0 de chaque canal. Une seule frame. JPEG : structure seule. |
| **Approfondi** | En plus : bits 0 à 7 un par un, `[0,1,2]`, `[0,1,2,3]`, toutes les combinaisons de canaux sans répétition, colonnes, lecture inversée, ordre des bits dans la composante, frames d'un GIF ou d'un APNG (8 au plus). QR sur tous les plans. |
| **Personnalisé** | Les paramètres du § 7, choisis à la main. Peut forcer le LSB sur un JPEG. |

### 8.3 Pertinence (0 à 100)

C'est une **indication de classement, pas une probabilité** : l'interface ne doit pas l'afficher en pourcentage.

| Résultat | Pertinence |
|---|---|
| Coordonnées détectées (`detect_gps_coordinates`) | 95 |
| QR décodé sur un plan | 90 |
| Fichier reconnu par signature (dans le flux LSB ou en fin de fichier) | 85 |
| Métadonnée inhabituelle (texte en tEXt/COM/XMP en dehors des logiciels courants) | 60 à 80 selon le contenu |
| Texte lisible : `score_text_fast` et part d'imprimables, sur au moins 12 caractères | 40 à 80 |
| Doublon de palette ou couleur presque identique à une autre (repéré par `colors.py`) | 55 — invite à ouvrir l'atelier |
| Reste | pas affiché |

Dédoublonnage : si deux combinaisons donnent le même texte, on garde la plus simple (moins de canaux, bit le plus faible).

### 8.4 Faux positifs connus à neutraliser

Les métadonnées banales ne doivent jamais sortir comme résultat : `Software` (Photoshop, GIMP…), profils ICC, XMP d'Adobe sans texte libre, blocs `pHYs`/`gAMA`/`cHRM`/`sRGB`/`iCCP`, et les vignettes EXIF (un JPEG dans le JPEG, à ne pas signaler comme fichier imbriqué).

---

## 9. Atelier : détails d'interface

### 9.1 Mise en page

Vue de l'image à gauche, panneau à onglets à droite : **Plans**, **Couleurs** (lot 3), **Extraction** (lot 4), **Comparer** (lot 6). Barre du bas : nom de la vue, zoom, pixel inspecté, boutons Dérivée, QR et OCR.

### 9.2 Raccourcis

← → vue précédente ou suivante, `I` inversion, `R` nouveau tirage de palette aléatoire, `0` zoom ajusté, `1` zoom 100 %, espace pour le clignotement (lot 6).

---

## 10. Corpus de référence

C'est le point qui garantit la fiabilité : **chaque lot est validé sur ce corpus.**

- **Cas synthétiques** générés à l'exécution des tests (pas de binaires dans git) par `backend/tests/steganography_corpus.py` : graines fixes, petites tailles (≤ 400 × 300). Chaque cas renvoie `(octets, attendu)`.

| Cas | Lot |
|---|---|
| JPEG + ZIP concaténé ; PNG + données après IEND ; PNG avec `tEXt` de coordonnées ; JPEG avec COM | 1 |
| Texte en noir et blanc dans B0 ; QR dans R1 ; texte sous alpha=0 ; PNG RGB 16 bits avec un message dans le bit 0 | 2 |
| #FFFFFE sur #FFFFFF ; GIF avec deux entrées blanches dans la palette ; écart de 1 niveau sur une zone | 3 |
| Coordonnées en LSB, RGB, bit 0 ; message dans le bit 1 (cas GC6ADWA) ; message en BGR, par colonnes ; longueur en tête u32be ; ZIP en LSB | 4 et 5 |
| Deux images identiques à un mot près | 6 |

- **Fichiers réels**, dans `backend/tests/fixtures/steganography/real/` avec un `expected.json` : les 3 fichiers Steganography Online (lot 4), puis tout cas réel rencontré en cache.
- **Images propres** pour mesurer les faux positifs : une photo JPEG avec EXIF et vignette, un PNG en dégradé exporté par GIMP, un PNG à palette, un GIF animé, un PNG avec profil ICC. Elles sont générées quand c'est possible ; sinon on prend de petits fichiers libres de droits.

Tests :
- `backend/tests/test_steganography_engine.py` : moteur, sur le corpus.
- `backend/tests/test_steganography_routes.py` : routes, cache, dérivée.
- `plugins/official/steg_image_analyzer/test_steg_image_analyzer.py` : contrat du plugin.

---

## 11. Plus tard

- **OpenStego** : son mode RandomLSB tire les positions de lecture au hasard, avec un générateur initialisé par le mot de passe avant même la lecture de l'en-tête (`RandomLSBInputStream.java`). Chercher la signature `OPENSTEGO` dans un flux séquentiel ne suffit donc pas. À étudier : si le générateur est `java.util.Random` (un générateur congruentiel sur 48 bits), il se réécrit en Python et un décodeur natif est possible. Sinon, il faut lancer le programme officiel (Java).
- **Steghide** : mot de passe et chiffrement, donc un programme externe à lancer ; cela suppose qu'un binaire Windows soit installé. À isoler comme un plugin binaire.
- **Texte** : caractères de largeur nulle, sélecteurs de variante Unicode, espaces et tabulations (SNOW), homoglyphes. Les acrostiches, la casse et la mise en forme sont déjà couverts par `letter_extraction`. Prérequis : un test qui suit ces caractères de l'import jusqu'au plugin. `html_cleaner` garde a priori les caractères de largeur nulle, mais les espaces de fin de ligne et les tabulations peuvent disparaître plus tôt dans le traitement du HTML.
- **Audio** (spectrogramme, LSB des WAV) : les fichiers audio ne sont pas dans la galerie. C'est un chantier à part.

---

## 12. Documentation à mettre à jour

À chaque lot livré :
- `documentation/steganographie-technique.md` (nouveau) : moteur, routes, cache, résultats d'analyse ;
- `documentation/geocache-images-galerie.md` : nouvelles entrées de menu, badge `STEG`, atelier ;
- `documentation/geocache-images-panel-technique.md` : routes consommées ;
- `documentation/plugins-technique.md` § 7.3 : renvoi vers le moteur `gc_backend.steganography`.
