# Stéganographie audio — documentation technique

> **Avancement** : lot 1 (structure du fichier et métadonnées) livré le 2026-12-21.
> Les lots suivants (§ 7) ne sont pas commencés.

## 1. Vue d'ensemble

Les sons des géocaches ne sont jamais hébergés par geocaching.com : ils sont en
lien dans la description (Dropbox, Google Drive, sites personnels) ou intégrés
depuis un site d'écoute (YouTube, SoundCloud, Vocaroo), dont on ne peut pas les
télécharger simplement.

| Élément | Rôle |
|---|---|
| `backend/gc_backend/audio/` | Moteur en Python pur, sans décodeur audio : il lit les octets, pas le son. |
| `plugins/official/steg_audio_analyzer` | Plugin : choix des sons, chargement, résultats au format standard. |

Aucune dépendance n'a été ajoutée. Les bibliothèques de balises connues ne
conviennent pas : `mutagen` est sous GPL, comme le décodeur SSTV Python de
référence. Les lecteurs sont écrits d'après les spécifications publiques
(id3.org, wiki Hydrogenaudio pour APEv2, xiph.org pour Vorbis, Ogg et FLAC,
EBU 3285 pour `bext`, ISO 11172-3 / 13818-3 / 13818-7 pour les en-têtes MPEG et ADTS).

## 2. Le moteur

| Module | Contenu |
|---|---|
| `model.py` | `AudioStructure` (format, propriétés, zones audio, zones de métadonnées, balises, objets, blocs inconnus, remplissage, trous entre trames, bits d'en-tête), `AudioTag`, `AudioObject`. |
| `tags.py` | ID3v1 et TAG+, ID3v2.2 à 2.4, APEv2, Lyrics3 v1/v2, commentaires Vorbis, blocs image FLAC, balises de fin (`split_tail_tags`). |
| `mpeg.py` | Parcours des trames MP1/2/3 et AAC ADTS : flux confirmé par 3 trames, trous entre trames, balise ID3v2 au milieu (fichiers mis bout à bout), trame Xing / Info / VBRI, bits privé / copyright / original. |
| `containers.py` | WAV (RIFF, RF64 avec `ds64`), AIFF / AIFF-C, FLAC, Ogg, MP4 / M4A. |
| `structure.py` | Aiguillage : balises ID3v2 de tête, format, conteneur, balises de fin. |
| `analysis.py` | `analyze_audio_bytes(octets)` → `AudioAnalysis` (propriétés, balises, images jointes, résultats `Finding`, avertissements, notes). |
| `sources.py` | Fichier déposé, liens de partage, liens d'une description, téléchargement. |

Les résultats réutilisent `Finding`, `text_relevance`, les signatures et
`_file_finding` du moteur des images (`gc_backend.steganography`).

### 2.1 Fin logique du son

- **Formats à taille déclarée** (WAV, AIFF, MP4) : fin du conteneur, puis balises
  collées après lui.
- **Flux** (MP3, AAC, FLAC, Ogg) : balises de fin lues d'abord (ID3v1, TAG+,
  Lyrics3, APEv2, pied ID3v2.4 « 3DI »), pour borner le parcours.
- **FLAC** : les trames n'annoncent pas leur longueur. On part du dernier en-tête
  de trame valide (CRC-8), puis on cherche la première position où le CRC-16
  calculé depuis cet en-tête correspond aux deux octets suivants. Parmi plusieurs
  positions possibles, on préfère celle après laquelle les données sont
  reconnaissables (signature ou texte).
- **MP4** : dès qu'une « boîte » n'a plus un nom imprimable, c'est une donnée
  ajoutée ; ce n'est pas une erreur de structure.
- Une balise ID3v1 ou ID3v2 suivie d'autre chose (`copy /b son.mp3 + secret.zip`)
  est lue comme une balise ; seule la suite est une donnée ajoutée.

### 2.2 Pertinences

| Résultat | Pertinence |
|---|---|
| Coordonnées trouvées (n'importe où) | 95 |
| QR code lisible sur une pochette | 90 |
| Fichier reconnu (ajouté, caché, joint, dans un remplissage) | 85 |
| Message dans les bits d'en-tête des trames | 70 à 90 selon la langue |
| Texte ajouté après la fin, avant le son, entre deux trames | 70 à 85 |
| Remplissage non vide (texte) | 65 à 85 |
| Bloc inconnu, données privées | 60 à 80 |
| Données opaques ajoutées ou entre deux trames | 60 |
| Bit d'en-tête qui change sans former de texte | 55 |
| Texte libre des balises (commentaire, paroles, description) | 50 à 80 |
| Autres textes des balises (titre, artiste, album) | 30 à 55 |
| Texte en clair au milieu des échantillons | gardé s'il atteint 50 (échelle 30 à 75) |
| Moins de 8 octets entre deux trames | 45 |
| Structure anormale | 40 |

Les textes en double (même titre en ID3v1 et ID3v2) sont fusionnés en un seul
résultat qui cite toutes les balises.

### 2.3 Ce qui n'est jamais signalé

- Valeurs techniques : encodeur (`TSSE`, `ENCODER`, `ISFT`, `©too`, vendeur Vorbis),
  dates, numéros de piste et de disque, genre numérique, normalisation et
  identifiants iTunes (`iTunNORM`, `iTunSMPB`…), ReplayGain, MusicBrainz, AcoustID,
  DiscID, réglages d'enregistreur (iXML hors notes, origine `bext`). Elles sont
  listées dans `tags` avec `technical: true`, et signalées seulement si elles
  contiennent des coordonnées.
- PRIV de logiciels connus (Windows Media, Amazon, Apple, Google…), GEOB de
  logiciels de DJ (Serato, Traktor, rekordbox…), descriptions de pochette écrites
  d'office (« Cover (front) », « Album cover »…).
- Blocs WAV, AIFF et FLAC des logiciels courants (liste dans `containers.py`) ;
  remplissages faits de zéros ; zéros après la fin du son.
- Bit d'en-tête qui ne change qu'une ou deux fois (morceaux encodés différemment).
- Au milieu des échantillons : les signatures courtes (JPEG sans JFIF ni Exif,
  gzip, BMP…) et les suites de caractères qui ne ressemblent pas à une phrase
  (au moins 20 caractères, une espace tous les 15, 70 % de lettres et chiffres,
  15 % de ponctuation et 15 % de caractères accentués au plus, aucune signature
  d'encodeur « LAME », « Lavf »).

## 3. Sources (`sources.py`)

- **Fichier déposé** : base64, éventuellement en adresse `data:`.
- **Liens de partage** : Dropbox (`dl=0` → `dl=1`), Google Drive (`/file/d/<id>/…`
  et `open?id=` → `uc?export=download&id=`).
- **Description** : balises `a`, `audio`, `source`, `embed`, `iframe`, `object`,
  `param`, plus les adresses en clair ou cachées dans les paramètres d'un ancien
  lecteur Flash (`player.swf?file=…mp3`). Un lien est un fichier si son chemin
  finit par une extension audio ; un partage Drive est téléchargé puis vérifié ;
  les sites d'écoute sont listés à part.
- **Téléchargement** : `download_image` (refus des adresses locales et privées),
  60 Mo au plus. Une page web à la place du son est refusée avec un message
  (« Google Drive demande une confirmation… »).

## 4. Plugin

Voir `plugins/official/steg_audio_analyzer/README.md`. `heavy_cpu: false` : la
lecture est rapide et le plugin a besoin de la base pour lire la description.

## 5. Tests

- `backend/tests/test_audio_engine.py` : formats sur des fichiers produits par
  ffmpeg (`backend/tests/fixtures/audio/`, commandes dans son README), ID3v2 dans
  toutes ses variantes, balises de fin, chaque cachette fabriquée, WAV et AIFF
  construits en Python, fausses alertes (2 Mo de bruit, fichiers propres).
- `backend/tests/test_audio_sources.py` : liens, partages, téléchargement simulé.
- `plugins/official/steg_audio_analyzer/test_steg_audio_analyzer.py` : sources du
  plugin, géocache en base, mise en forme.

## 6. Calibrage (2026-12-21)

266 fichiers audio réels du poste de développement (164 WAV, 81 MP3, 10 Ogg,
5 M4A, 3 FLAC : sons Windows, musique du commerce, enregistreurs Zoom, REAPER) :

- première passe : la signature JPEG « FF D8 FF » surgissait dans tous les sons
  Windows en PCM 16 bits, et les blocs `CDif` et `xtra` n'étaient pas connus ;
- accepter l'UTF-8 dans le texte des échantillons a fait apparaître 3 fausses
  alertes (ponctuation au hasard, signature LAME) et doublé la durée ; d'où les
  germes ASCII de 12 caractères étendus ensuite, et le filtre de phrase ;
- état final : aucune alerte en dehors des textes de balises ; 25 s pour les
  266 fichiers, moins d'une seconde pour un MP3 de 27 Mo.

## 7. Lots suivants (proposés le 2026-12-21, non commencés)

0. **Socle de décodage** : lire les échantillons (WAV et AIFF en Python ; MP3,
   Ogg, FLAC, M4A par une bibliothèque sous licence permissive, `soundfile` ou
   `miniaudio`, ou par ffmpeg s'il est présent) ; ajout de numpy, absent du venv.
1. **Spectrogramme et atelier audio** : image rendue côté backend (échelles
   linéaire et logarithmique, plage de fréquences, canal), OCR et QR dessus ;
   écoute assistée (à l'envers, vitesse, gauche moins droite, filtres) ;
   téléchargement des fichiers trouvés par ce lot 1 (pochette, archive).
2. **Morse et DTMF sonores** : Goertzel, mesure des durées, puis `code_solving/morse.py`
   et `dtmf_code`.
3. **LSB des échantillons WAV**, d'après `steganography/lsb.py`.
4. **SSTV** (Martin, Scottie, Robot, PD), écrit d'après les spécifications publiques.
5. Plus tard : RTTY / AFSK (`baudot_code`), mélodies vers les alphabets de notes,
   voix dictée, DeepSound (format à relever sur des fichiers d'exemple).
