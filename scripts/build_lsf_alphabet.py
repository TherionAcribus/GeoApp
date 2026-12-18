"""Construit l'alphabet de la langue des signes française (LSF) de GeoApp.

Source : les photos « LSF_LettreA.jpg » … « LSF_LettreZ.jpg » de Wikimedia Commons
(https://commons.wikimedia.org/wiki/Category:French_manual_alphabet), par Clairette, sous licence
CC BY-SA 2.0 France / CC BY-SA 3.0 / GFDL. Les images produites restent sous CC BY-SA 3.0.

Modification apportée (obligation de la licence : l'indiquer) : chaque photo porte sa lettre écrite
(« A a ») ; ce texte est effacé, sinon l'alphabet donnerait la réponse quand il affiche un texte
encodé. Seuls les pixels sombres du texte (et leur halo), pris dans la zone de l'étiquette, sont
reconstruits depuis le fond voisin : les mains et les flèches de mouvement (J, P, Z) restent intactes.
Pour M et N, le cartouche blanc derrière l'étiquette est effacé aussi. Sortie en PNG (pas de seconde
compression JPEG).

Usage : python scripts/build_lsf_alphabet.py dossier/contenant/a.jpg…z.jpg
"""

from __future__ import annotations

import json
import string
import sys
from pathlib import Path

from PIL import Image

TARGET = Path(__file__).resolve().parents[1] / "alphabets" / "langue_des_signes_lsf"

# Zone de l'étiquette « X x » (x0, y0, x1, y1), relevée sur chaque photo.
LABELS = {
    "a": (12, 3, 47, 20), "b": (6, 13, 32, 25), "c": (12, 19, 46, 36), "d": (5, 20, 41, 37),
    "e": (13, 17, 46, 34), "f": (15, 14, 43, 31), "g": (7, 18, 45, 40), "h": (18, 22, 54, 39),
    "i": (14, 17, 30, 34), "j": (9, 16, 29, 38), "k": (19, 19, 53, 36), "l": (22, 22, 44, 39),
    "m": (17, 14, 65, 31), "n": (19, 11, 55, 28), "o": (22, 16, 60, 33), "p": (75, 19, 108, 41),
    "q": (30, 26, 68, 48), "r": (9, 16, 41, 33), "s": (12, 14, 43, 31), "t": (3, 12, 33, 29),
    "u": (17, 19, 53, 36), "v": (13, 20, 50, 37), "w": (12, 20, 61, 37), "x": (8, 21, 44, 38),
    "y": (7, 17, 43, 39), "z": (23, 20, 57, 37),
}
WHITE_BOX = {"m", "n"}        # étiquette posée sur un cartouche blanc, en haut à gauche
MARGIN = 3                    # marge autour de la zone de l'étiquette
DARK = 150                    # seuil de luminance des pixels du texte
HALO = 2                      # dilatation du masque (anticrénelage et artefacts JPEG)


def label_mask(gray: Image.Image, letter: str) -> set:
    width, height = gray.size
    px = gray.load()
    x0, y0, x1, y1 = LABELS[letter]
    box = range(max(0, x0 - MARGIN), min(width, x1 + MARGIN + 1)), range(max(0, y0 - MARGIN), min(height, y1 + MARGIN + 1))
    mask = {(x, y) for x in box[0] for y in box[1] if px[x, y] < DARK}
    if letter in WHITE_BOX:
        # Cartouche : pixels presque blancs reliés au coin haut gauche (germe un peu à l'intérieur :
        # le pixel du coin lui-même est grisé par la compression JPEG), plus clairs que le fond gris.
        stack, seen = [(6, 6)], {(6, 6)}
        while stack:
            x, y = stack.pop()
            if px[x, y] < 225 and (x, y) not in mask:
                continue
            mask.add((x, y))
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= q[0] < width and 0 <= q[1] < height and q not in seen:
                    seen.add(q)
                    stack.append(q)
    for _ in range(HALO):
        mask |= {(x + dx, y + dy) for x, y in mask for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                 if 0 <= x + dx < width and 0 <= y + dy < height}
    return mask


def inpaint(image: Image.Image, mask: set) -> Image.Image:
    """Remplit le masque de proche en proche par la moyenne des voisins connus (pelure d'oignon)."""
    image = image.copy()
    px = image.load()
    width, height = image.size
    todo = set(mask)
    while todo:
        filled = {}
        for x, y in todo:
            known = [px[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                     if (dx or dy) and 0 <= x + dx < width and 0 <= y + dy < height and (x + dx, y + dy) not in todo]
            if len(known) >= 3:
                filled[(x, y)] = tuple(sum(c[i] for c in known) // len(known) for i in range(3))
        if not filled:
            raise ValueError("masque impossible à remplir")
        for point, colour in filled.items():
            px[point] = colour
        todo -= filled.keys()
    return image


def main(source_dir: str) -> None:
    (TARGET / "images").mkdir(parents=True, exist_ok=True)
    for letter in string.ascii_lowercase:
        with Image.open(Path(source_dir) / f"{letter}.jpg") as photo:
            photo = photo.convert("RGB")
        cleaned = inpaint(photo, label_mask(photo.convert("L"), letter))
        cleaned.save(TARGET / "images" / f"{letter}.png", optimize=True)
    config = {
        "name": "Langue des signes française (LSF)",
        "description": "Alphabet dactylologique de la langue des signes française, photographié côté "
                       "signeur ; J, P et Z se font en mouvement (flèches).",
        "type": "alphabet",
        "category": "alphabets",
        "version": "1.0.0",
        "tags": ["langue des signes", "LSF", "dactylologie", "alphabet manuel", "mains", "sourds",
                 "français", "visuel", "communication"],
        "sources": [
            {"type": "author", "label": "Photos : Clairette (Wikimedia Commons), CC BY-SA 3.0 — lettres écrites effacées par GeoApp",
             "url": "https://commons.wikimedia.org/wiki/Category:French_manual_alphabet"},
            {"type": "reference", "label": "Licence CC BY-SA 3.0",
             "url": "https://creativecommons.org/licenses/by-sa/3.0/deed.fr"},
        ],
        "alphabetConfig": {
            "type": "images",
            "imageFormat": "png",
            "imageDir": "images",
            "hasUpperCase": False,
            "characters": {"letters": "all", "numbers": [], "special": {}},
        },
        "families": ["communication", "visual"],
    }
    (TARGET / "alphabet.json").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    print("26 lettres écrites dans", TARGET)


if __name__ == "__main__":
    main(sys.argv[1])
