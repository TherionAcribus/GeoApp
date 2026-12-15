---
title: "Galerie d'images d'une géocache"
description: "Parcourir, analyser et gérer les images d'une géocache — stockage local, OCR, QR, EXIF, sélection pour le chat IA."
chapter: zones
order: 20
tags: [images, galerie, ocr, qr, exif, stockage, chat, gif, analyse, vignettes]
---

# Galerie d'images d'une géocache

La **Galerie** se trouve en bas de chaque fiche de géocache. Elle regroupe toutes les images associées à la cache : illustrations du listing, photos du propriétaire, spoilers éventuels, et les photos que vous avez uploadées. Elle permet aussi d'analyser les images (OCR, QR, EXIF) et d'en sélectionner pour les envoyer au chat IA.

---

## La grille de vignettes

À gauche de la galerie, les images s'affichent sous forme de vignettes. Vous pouvez ajuster leur taille avec les boutons **S / M / L** dans la barre d'outils.

### Cliquer sur une vignette

Un clic sur une vignette **sélectionne** l'image : la colonne centrale affiche un aperçu en grand, et la colonne de droite ouvre l'inspecteur avec les métadonnées.

### Naviguer au clavier

Une fois la galerie active, vous pouvez naviguer sans souris :

| Touche | Effet |
|--------|-------|
| `←` | Image précédente |
| `→` | Image suivante |
| `↑` | Ligne du dessus |
| `↓` | Ligne du dessous |

> 💡 La galerie scrolle automatiquement pour garder l'image sélectionnée visible — y compris après un upload ou une sélection via le clavier.

### Menu contextuel (clic droit)

Un clic droit sur une vignette ouvre un menu avec toutes les actions disponibles pour cette image : éditer, dupliquer, télécharger, Google Lens, OCR, QR, EXIF, stockage…

### Badges sur les vignettes

Chaque vignette peut afficher des badges indiquant l'état ou le contenu de l'image :

| Badge | Signification |
|-------|---------------|
| `LOCAL` *(vert)* | Image stockée localement sur votre machine |
| `MANQUANT` *(rouge)* | Fichier local introuvable (image dérivée ou uploadée dont le fichier a été supprimé) |
| `SPOILER` *(rouge)* | Image marquée comme spoiler par le propriétaire |
| `PROPRIO` *(bleu)* | Image ajoutée par le propriétaire (hors listing officiel) |
| `NOTE` *(bleu)* | Une note personnelle est attachée à cette image |
| `QR` *(violet)* | Un QR code a été détecté et son contenu est enregistré |
| `OCR` *(orange)* | Du texte a été extrait par reconnaissance optique |
| `EXIF` *(bleu)* | Des données EXIF utiles ont été lues (GPS, appareil photo…) |
| `STEG` *(violet)* | L'analyse stéganographique a trouvé un indice dans le fichier |
| `DÉRIVÉE` *(gris)* | Image créée par duplication ou découpe d'une image parente |
| `CHAT` *(violet)* | Image sélectionnée pour le prochain envoi au chat IA |

> 💡 Le badge `CHAT` est cliquable directement sur la vignette : cliquez dessus pour ajouter ou retirer l'image de la sélection chat, sans ouvrir l'aperçu.

---

## L'aperçu et la barre d'actions

Cliquer sur une vignette affiche l'image en grand dans la colonne centrale, avec une barre d'actions en dessous.

### Actions principales

| Bouton | Action |
|--------|--------|
| **Éditer** | Ouvre l'image dans l'éditeur graphique intégré (recadrage, annotations…) |
| **OCR** | Lance la reconnaissance de texte sur l'image |
| **QR** | Tente de décoder un QR code dans l'image |
| **Exif** | Lit les métadonnées EXIF (date, GPS, appareil…) |
| **Lens** | Recherche l'image sur Google Lens pour une recherche inversée |
| **Chat** | Ajoute ou retire l'image de la sélection pour le chat IA |

### Menu `…` — Actions secondaires

Le bouton **`…`** en fin de barre ouvre un menu avec les actions moins fréquentes :

| Action | Quand |
|--------|-------|
| **Dupliquer** | Crée une copie de l'image (pour l'éditer sans modifier l'original) |
| **Télécharger** | Télécharge le fichier local sur votre poste |
| **Analyse stégano** | Cherche ce qui est caché dans le fichier de l'image (voir plus bas) |
| **Atelier stégano…** | Ouvre l'image dans l'atelier : plans de bits, canaux, transparence (voir plus bas) |
| **Découper GIF** | *(GIF animé uniquement)* Extrait chaque frame en image dérivée |
| **Frames GIF** | *(GIF animé uniquement)* Ouvre le visualiseur frame par frame |

> ℹ️ **Télécharger** n'est disponible que si l'image est stockée localement (badge `LOCAL` présent). Si l'image est distante, stockez-la d'abord via l'inspecteur.

---

## L'inspecteur (colonne droite)

L'inspecteur affiche les métadonnées de l'image sélectionnée, réparties en trois sections.

### Informations

- **Titre** : nom affiché sous la vignette. Modifiable.
- **Note** : note personnelle libre attachée à l'image. Modifiable.
- **Source** : URL d'origine de l'image.
- **Type** : nature de l'image (listing, propriétaire, spoiler, upload…).
- **Taille** : poids du fichier.

### Analyse

- **QR payload** : résultat du décodage QR (ou saisie manuelle). Un bouton **Copier QR** apparaît si un contenu est présent.
- **OCR** : texte extrait par reconnaissance optique (ou transcription manuelle).
- **Exif** : données EXIF lisibles (affiché en lecture seule si des données ont été lues).

- **Stégano** : résultat de l'analyse stéganographique, si elle a été lancée (voir ci-dessous).

Cliquez sur **Sauvegarder** pour enregistrer les modifications de titre, note, QR et OCR.

### Analyse stéganographique

L'action **Analyse stégano** (menu `…` ou clic droit) existe en deux versions :

- **rapide** (1 à 2 secondes) : les réglages les plus courants ;
- **approfondie** (jusqu'à une quinzaine de secondes sur une grande image) : des milliers de combinaisons, à lancer quand la rapide n'a rien donné.

Elle cherche ce qu'un propriétaire a pu cacher dans le **fichier** de l'image, sans que cela se voie à l'écran :

- une archive, une image ou du texte **ajouté après la fin** de l'image ;
- un fichier glissé à l'intérieur ;
- du texte écrit dans les **métadonnées** (commentaire, description, mots-clés…) ;
- des blocs de données qu'aucun logiciel connu n'écrit.
- un texte, des coordonnées ou un fichier dans les **bits faibles** des pixels, y compris au format de Steganography Online ;
- un **dessin ou un QR code** dans un plan de bits, des couleurs **sous les pixels transparents**, des **couleurs presque identiques** ou des doublons de palette.

Chaque résultat est classé (**très fort**, **fort**, **à voir**), avec un aperçu du contenu. Le bouton **Voir dans l'atelier** ouvre l'atelier directement sur le plan, la vue ou l'extraction qui montre l'indice. Des coordonnées trouvées sont affichées en vert. Le bouton **Extraire** enregistre le fichier caché sur votre poste, par exemple un ZIP à ouvrir.

> ⚠️ geocaching.com convertit en JPEG toutes les images envoyées sur ses serveurs. Pour ces images, l'analyse vous le signale : ce qui était caché dans les pixels n'a pas survécu. Les énigmes de ce type utilisent des images hébergées ailleurs.

L'image n'a pas besoin d'être stockée localement. Pour une image geocaching.com, l'analyse prend d'elle-même la plus grande version disponible.

### Atelier stégano

**Atelier stégano…** (menu `…` ou clic droit) ouvre l'image dans un onglet dédié pour l'explorer à la main, comme avec le logiciel StegSolve.

- **Parcourir les vues** avec les flèches `←` `→` : l'original, les couleurs inversées, puis chaque **plan de bits** de chaque canal (rouge, vert, bleu, alpha…), du bit 7 au bit 0, et chaque canal complet. Un message caché dans les bits faibles apparaît souvent d'un coup en noir et blanc sur l'un de ces plans.
- **Transparence révélée** : affiche les couleurs des pixels transparents, où l'on cache parfois un texte.
- **Grille des plans**, à droite : un clic va directement au plan voulu.
- **Image à palette (GIF, certains PNG)** : le canal **I** montre les indices de couleur eux-mêmes. Deux couleurs identiques à l'écran peuvent avoir des indices différents.
- **GIF animé** : choisissez la frame ; chacune est montrée seule, avec ses propres données.
- **Molette** pour zoomer, **glisser** pour se déplacer, `0` pour ajuster, `1` pour la taille réelle, `I` pour inverser le noir et le blanc à l'écran.
- **Clic sur l'image** : valeurs du pixel, en décimal et en binaire, et bouton **Isoler cette couleur**.

L'onglet **Couleurs** du panneau de droite traque les couleurs truquées :

- **Alertes** : une couleur presque identique à une couleur dominante et qui forme des traits (un texte en `#FFFFFE` sur fond `#FFFFFF`), ou deux entrées de palette de même couleur. Les nuances normales d'un logo ou d'une photo ne sont pas signalées, ni rien sur un JPEG.
- **Liste des couleurs** avec leur nombre de pixels : un clic affiche en blanc les pixels de cette couleur. Le curseur **Tolérance** regroupe les couleurs voisines.
- **Palette** (GIF, PNG à palette) : un clic sur un indice affiche ses pixels, même si sa couleur est identique à celle d'un autre indice.
- **Palette aléatoire** : recolore l'image au hasard ; deux couleurs à un niveau d'écart deviennent très différentes. **Autre tirage** (touche `R`) change les couleurs.
- **Indices de palette** : une couleur franche par indice.
- **Égalisation** et **Amplifier** (les 1 à 4 bits faibles d'un canal) : font ressortir des écarts de quelques niveaux.
- **Histogrammes** de chaque canal.

L'onglet **Extraction** lit un message caché dans les bits faibles des pixels :

- **Préréglage** : *Standard* (rouge, vert, bleu, bit 0), *Steganography Online* (le site stylesuxx.github.io, souvent cité dans les listings ; GeoApp relit aussi les emoji et les caractères comme « œ » ou « € » que le site lui-même ne sait pas relire), ou *Standard sur le bit 1, 2 ou 3* (certaines caches cachent leur message dans un autre bit que le dernier).
- **Paramètres** pour les cas particuliers : canaux et leur ordre (ex. `BGR`), bits lus, lecture par colonnes ou à l'envers, premier pixel, fin du message (octet nul ou longueur en tête), décodage du texte.
- **Extraire** affiche le texte trouvé (et les coordonnées éventuelles en vert), ou le type de fichier reconnu (archive ZIP…). **Télécharger** enregistre le flux, **Copier** copie le texte, **MetaSolver** ouvre le MetaSolver sur ce texte s'il est encore chiffré.

L'onglet **Comparer** confronte l'image à une autre image de la cache, ou deux frames d'un GIF animé :

- Choisissez une **vignette** : l'atelier affiche aussitôt la **différence** entre les deux images, avec le nombre de pixels qui changent et la zone concernée (bouton **Zoomer**). Un mot écrit à un seul niveau d'écart, invisible à l'œil, apparaît en blanc.
- **XOR**, **Différence** (avec son amplification) et **Superposition** (curseur d'opacité) : trois façons de voir les écarts.
- **Clignoter** alterne les deux images toutes les demi-secondes ; la **barre d'espace** passe de l'une à l'autre à la main, `Échap` arrête.
- Les deux images doivent avoir **la même taille** : l'atelier refuse de comparer sinon, car redimensionner déplacerait les pixels.
- Un clic sur l'image montre aussi le pixel correspondant de l'image comparée.

En bas, trois boutons agissent sur la vue affichée :

| Bouton | Action |
|---|---|
| **Dérivée** | Enregistre la vue dans la galerie comme image dérivée |
| **QR** | Cherche un QR code dans la vue (résultat enregistré sur la dérivée créée) |
| **OCR** | Lit le texte de la vue (résultat enregistré sur la dérivée créée) |

> ℹ️ Sur un JPEG, et donc sur toute image hébergée par geocaching.com, les bits faibles sont brouillés par la compression : seuls les plans 7 à 4 peuvent encore montrer un motif.

### Stockage

| Bouton | Action |
|--------|--------|
| **Stocker localement** | Télécharge l'image depuis son URL distante et la stocke sur votre machine |
| **Retirer local** | Supprime la copie locale (l'image reste accessible via son URL distante) |
| **Supprimer** | Supprime définitivement l'image (disponible uniquement pour les uploads et les dérivées) |

---

## Barre d'outils de la galerie

La barre en haut de la section galerie contient :

| Contrôle | Rôle |
|----------|------|
| **S / M / L** | Taille des vignettes (Petite / Moyenne / Grande) |
| **Ajouter** | Upload d'une ou plusieurs images depuis votre ordinateur (PNG, JPEG, WebP) |
| **Chat (n)** | Envoie les *n* images sélectionnées au chat IA |
| **Vider** | Retire toutes les images de la sélection chat *(visible si au moins une image est sélectionnée)* |
| **Stocker visibles** | Télécharge et stocke localement toutes les images visibles qui ne le sont pas encore |

### Statistiques

Sous le titre « Galerie », un résumé indique le nombre total d'images, le nombre de dérivées, le nombre analysées (OCR/QR/EXIF), et le nombre masquées le cas échéant.

---

## Sélection d'images pour le chat IA

La galerie permet de choisir les images à envoyer au chat IA lors d'une analyse.

### Sélectionner / désélectionner

Deux façons de modifier la sélection :
- **Cliquer le badge `CHAT`** directement sur une vignette.
- **Bouton Chat** dans la barre d'actions de l'aperçu.

Le badge est **violet** quand l'image est sélectionnée, **gris** quand elle ne l'est pas.

### Envoyer au chat

Cliquez sur **Chat (n)** dans la barre d'outils pour ouvrir le chat IA avec les images sélectionnées pré-chargées. Les images distantes sont automatiquement stockées en local si nécessaire avant envoi.

> ⚠️ Envoyer plus de 5 images alourdit significativement le prompt et peut ralentir la réponse de l'IA. Un avertissement s'affiche au-delà de ce seuil (configurable dans les préférences).

### Sélection persistée

La sélection est **mémorisée par géocache** : si vous fermez et rouvrez la fiche, les images précédemment sélectionnées sont restaurées automatiquement.

---

## OCR — Reconnaissance de texte

L'OCR extrait le texte visible dans une image (coordonnées cachées dans une photo, texte sur un panneau, etc.).

### Lancer l'OCR

- Via le bouton **OCR** dans la barre d'actions de l'aperçu.
- Via le menu contextuel (clic droit) sur une vignette.

Une animation de chargement apparaît sur la vignette pendant le traitement. Vous pouvez **annuler** en cliquant le bouton `×` qui s'affiche sur la vignette.

### Résultat

Le texte extrait est placé dans le champ **OCR** de l'inspecteur. Vous pouvez le modifier manuellement avant de sauvegarder.

### Moteurs disponibles

Le moteur par défaut est configurable dans les préférences :

| Moteur | Description |
|--------|-------------|
| **EasyOCR** | Moteur local, fonctionne hors ligne, supporte de nombreuses langues |
| **Vision IA** | Moteur IA (LMStudio ou OpenRouter), meilleur sur les textes complexes ou peu lisibles |

---

## QR — Décodage de QR codes

Le bouton **QR** tente de détecter et décoder automatiquement un QR code dans l'image.

Le résultat (URL, coordonnées, texte encodé…) est stocké dans le champ **QR payload** de l'inspecteur. Si un contenu est présent, un bouton **Copier QR** permet de le copier en un clic.

> 💡 Vous pouvez aussi saisir manuellement le contenu du QR dans l'inspecteur si le décodage automatique échoue.

---

## EXIF — Métadonnées de l'image

Le bouton **Exif** lit les données techniques embarquées dans le fichier image :

- **Date et heure** de la prise de vue
- **Coordonnées GPS** (si enregistrées par l'appareil)
- **Modèle d'appareil photo** / smartphone

Ces informations s'affichent dans l'inspecteur en lecture seule. Elles peuvent contenir des indications précieuses pour les Mystery caches ou les Earth Caches avec observations photo.

---

## Google Lens

Le bouton **Lens** ouvre Google Lens avec l'image pour une **recherche inversée** : identifier un monument, une plante, un objet, retrouver l'origine d'une image…

> ℹ️ Lens utilise l'URL de l'image. Si l'image est stockée localement, l'URL locale est utilisée — elle peut ne pas être accessible depuis Google. Dans ce cas, utilisez la version distante (retirez le stockage local si nécessaire).

---

## Visualiseur GIF animé

Pour les GIF animés, deux options supplémentaires sont disponibles dans le menu `…` :

### Frames GIF

Ouvre un visualiseur modal qui affiche le GIF **frame par frame**, avec des boutons Précédent / Suivant. Utile pour lire un message caché dans les frames d'un GIF.

### Découper GIF

Extrait automatiquement chaque frame en une **image dérivée** distincte, stockée dans la galerie. Ces dérivées peuvent ensuite être analysées individuellement (OCR, QR…).

---

## Images masquées par domaine

Certains domaines peuvent être configurés pour masquer automatiquement leurs images (ex : geocheck.org, certitudes.org). Les images concernées ne s'affichent plus dans la grille.

Si des images sont masquées, un **bandeau d'avertissement** apparaît avec le nombre d'images cachées et un bouton **Afficher** pour les révéler temporairement.

La liste des domaines masqués est configurable dans un menu déroulant **Domaines masqués** visible sous la barre d'outils.

---

## Upload d'images

Le bouton **Ajouter** dans la barre d'outils permet d'uploader vos propres images (PNG, JPEG ou WebP).

Ces images apparaissent dans la galerie avec le badge `LOCAL` et l'origine **Photo utilisateur locale**. Elles peuvent être sélectionnées pour le chat IA et sont distinctes des images du listing.

> ℹ️ Les images uploadées ne peuvent pas être « dé-stockées » (elles n'ont pas d'URL distante). Pour les supprimer, utilisez **Supprimer** dans l'inspecteur.

---

## Dupliquer une image

La duplication crée une **copie dérivée** de l'image sélectionnée, indépendante de l'original. Elle apparaît dans la galerie avec le badge `DÉRIVÉE`.

Usage typique : dupliquer une image avant de l'éditer pour conserver l'original intact.

Les images dérivées peuvent être supprimées librement via l'inspecteur.

---

## Avec l'assistant @Aide

L'agent **@Aide** peut vous guider dans l'utilisation de la galerie. Exemples de questions utiles :

- « Comment lancer l'OCR sur une image ? »
- « Quelle est la différence entre EasyOCR et Vision IA ? »
- « Comment envoyer des images au chat IA ? »
- « Comment stocker une image localement ? »
- « À quoi sert le badge EXIF ? »
- « Comment naviguer dans la galerie au clavier ? »
- « Comment voir les frames d'un GIF animé ? »
- « Comment masquer les images d'un domaine particulier ? »

> ℹ️ @Aide ne peut pas déclencher directement l'OCR, le stockage ou l'upload d'images — ces actions restent sous votre contrôle dans la galerie. Il peut en revanche vous expliquer le fonctionnement et répondre à vos questions.
