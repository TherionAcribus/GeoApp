# steg_audio_analyzer — stéganographie des fichiers audio

Cherche ce qu'un auteur de géocache a pu cacher **dans le fichier** audio
lui-même, sans écouter le son. Le spectrogramme, le Morse, le DTMF et les bits
faibles des échantillons relèvent de plugins à venir.

## Entrées

| Champ | Rôle |
|---|---|
| `audio_file` | Fichier déposé (50 Mo au plus) ; son nom dans `audio_filename`. |
| `audio_url` | Adresse d'un fichier. Les liens de partage Dropbox (`?dl=0`) et Google Drive (`/file/d/…/view`) sont convertis en téléchargement direct. |
| `geocache_id` | Les liens audio de la description (corrigée si elle l'a été) sont téléchargés, 5 au plus. |
| `text` | HTML de la page, quand la géocache n'est pas enregistrée. |

Les liens vers des sites d'écoute (YouTube, SoundCloud, Vocaroo…) ne se
téléchargent pas : ils sont listés pour être récupérés à la main.

## Formats

MP3 (et MP1/MP2), AAC ADTS, WAV (RIFF, RF64), AIFF / AIFF-C, FLAC, Ogg (Vorbis,
Opus, FLAC, Speex), MP4 / M4A. Un WMA est seulement fouillé à la recherche de
fichiers cachés ; un MIDI est une partition et n'est pas analysé.

## Ce qui est cherché

- **Données ajoutées** après la fin du son (`copy /b son.mp3 + secret.zip`), avant
  la première trame, ou **entre deux trames** MP3 / AAC / pages Ogg : les lecteurs
  les sautent sans rien jouer.
- **Fichiers cachés** repérés par leur signature, dans le flux ou les métadonnées.
  Au milieu des échantillons, seules les signatures longues comptent : « FF D8 FF »
  (JPEG) y apparaît au hasard tous les quelques milliers d'octets.
- **Balises** : ID3v1 (y compris les octets après le zéro de fin d'un champ), ID3v2.2
  à 2.4 (désynchronisation, trames compressées, chapitres), APEv2, Lyrics3 v1/v2,
  RIFF INFO, repères et notes (`adtl`), `bext`, iXML, XMP, AIFF (NAME, ANNO, COMT,
  MARK), commentaires Vorbis, iTunes (`ilst`, `----`). Les valeurs posées par les
  logiciels (encodeur, dates, numéros de piste, normalisation iTunes, MusicBrainz)
  sont listées sans être signalées, sauf si elles contiennent des coordonnées.
- **Pochettes** : analysées comme des images (structure, LSB, QR code lisible).
- **Fichiers joints** (GEOB, binaires APE), **données privées** (PRIV inconnues),
  **blocs inconnus**, **remplissage non vide** (JUNK, PADDING FLAC, fin de balise ID3).
- **Bit privé, copyright ou original** des en-têtes MP3 qui change d'une trame à
  l'autre : un bit par trame peut porter un message. Un seul changement (fichier
  fait de deux morceaux) n'est pas signalé.
- **Texte en clair au milieu des échantillons** : phrases ou coordonnées seulement.

## Sortie

`results` : un résultat par indice (pertinence de 0 à 1 dans `confidence`, 0,95
avec des coordonnées), puis une « fiche du fichier » (format, durée, débit,
balises lisibles) et les liens vers des sites d'écoute. `audio_files` détaille
chaque fichier (balises, images jointes, résultats, notes) ; `links` liste les
liens trouvés dans la description.

## Calibrage (2026-12-21)

266 fichiers audio réels (sons Windows, musique, enregistreurs) : aucune fausse
alerte en dehors des textes de balises, 25 s au total, moins d'une seconde pour
un MP3 de 27 Mo.
