# steg_image_analyzer — stéganographie des images

Cherche ce qu'un propriétaire de cache a pu cacher **dans le fichier** d'une image de la galerie.

Le moteur est dans `backend/gc_backend/steganography/`, partagé avec les routes de l'atelier. Ce plugin se contente de lire les entrées, de charger les octets et de mettre en forme. Documentation technique : `documentation/steganographie-technique.md`. Spec et lots à venir : `documentation/steganographie-spec.md`.

## Ce qui est cherché (lot 1, mode Rapide)

| Résultat | Exemple |
|---|---|
| Données ajoutées après la fin de l'image | ZIP collé après un JPEG (`copy /b photo.jpg + secret.zip`), texte après le bloc IEND d'un PNG |
| Fichier caché dans un bloc | ZIP dans un bloc PNG privé, PNG dans un segment JPEG |
| Texte libre dans les métadonnées | PNG `tEXt`/`zTXt`/`iTXt`, commentaire JPEG, XMP, IPTC, commentaire GIF |
| Bloc inconnu | Bloc PNG privé, segment JPEG APPn ou extension GIF d'un logiciel inconnu |
| Bloc modifié | CRC d'un bloc PNG incorrect |

Les coordonnées trouvées dans un texte (ou dans le fichier texte d'un ZIP non chiffré) sont détectées et remontées en `primary_coordinates`.

L'EXIF reste le travail de `exif_reader`. L'extraction LSB et les plans de bits viennent aux lots 2 à 5.

## Entrées

| Champ | Rôle |
|---|---|
| `images` | Liste de `{"id": <id galerie>, "url": "..."}` ou d'URL. L'`id` est préféré : le backend choisit lui-même les bons octets. |
| `geocache_id` | À défaut d'`images` : toutes les images d'origine de la cache (dérivées exclues, 40 au plus). |
| `mode` | `rapide` (seul mode pour l'instant). |

## Choix des octets analysés

1. Image geocaching.com en version réduite (`/cache/large/`, suffixe S3 `_l`…) : la version la plus grande est téléchargée.
2. Sinon, le fichier stocké localement.
3. Sinon, l'URL d'origine.

geocaching.com **convertit en JPEG** toute image envoyée sur ses serveurs, y compris les `.png` et les `.gif`. Pour ces images, le plugin le dit : une stéganographie dans les pixels n'a pas pu y survivre.

## Sortie

En plus du format standard (`results`, `summary`, `plugin_info`) : `images[]`, avec pour chaque image le format, la taille, `origin`, `findings[]` (`kind`, `title`, `relevance` de 0 à 100, `detail`, `preview`, `offset`, `length`, `file_type`, `coordinates`, `data`), `warnings[]` et `notes[]`.

`relevance` est une indication de classement, pas une probabilité. Seuils : 40 pour l'affichage, 50 pour le badge `STEG` de la galerie.

## Tests

```
cd backend
.venv/Scripts/python.exe -m pytest tests/test_steganography_engine.py tests/test_steganography_routes.py ../plugins/official/steg_image_analyzer
```

Le corpus de référence (cas cachés et images propres) est généré à l'exécution par `backend/tests/steganography_corpus.py`.
