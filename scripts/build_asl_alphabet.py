"""Construit l'alphabet de la langue des signes américaine (ASL) de GeoApp.

Source : la série « Sign language A.svg » … « Sign language Z.svg » de Wikimedia Commons
(https://commons.wikimedia.org/wiki/Category:ASL_letters), dessins de WPClipart placés dans le domaine
public (https://www.wpclipart.com/sign_language/American_ABCs/). Le script ne garde que les tracés (ni
métadonnées Inkscape, ni rien d'actif), les pose sur un fond blanc (sinon ils disparaissent en thème
sombre) et les centre dans un même carré, pour que toutes les mains s'affichent à la même échelle.

Usage : python scripts/build_asl_alphabet.py dossier/contenant/a.svg…z.svg
"""

from __future__ import annotations

import json
import re
import string
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "{http://www.w3.org/2000/svg}"
TARGET = Path(__file__).resolve().parents[1] / "alphabets" / "langue_des_signes_asl"
SIDE = 600           # côté du carré commun (les dessins font au plus 562 unités)
ALLOWED_STYLE = re.compile(r"^(fill|fill-opacity|stroke|stroke-width|stroke-linecap|stroke-linejoin|"
                           r"stroke-miterlimit|stroke-opacity|stroke-dasharray):[#\w.\-]+$")


def clean_style(style: str) -> str:
    kept = [part.strip() for part in style.split(";") if part.strip()]
    for part in kept:
        if not ALLOWED_STYLE.match(part.replace(" ", "")):
            raise ValueError(f"style inattendu : {part}")
    return ";".join(kept)


def normalize(source: Path) -> str:
    root = ET.parse(source).getroot()
    x0, y0, width, height = (float(v) for v in root.get("viewBox").split())
    paths = []
    for element in root.iter():
        tag = element.tag.replace(SVG_NS, "")
        if tag in ("svg", "defs", "metadata", "title") or not element.tag.startswith(SVG_NS):
            continue
        if tag != "path" or element.get("transform"):
            raise ValueError(f"{source.name} : élément inattendu <{tag}>")
        paths.append(f'<path style="{clean_style(element.get("style", "fill:#000000"))}" d="{element.get("d")}"/>')
    dx, dy = (SIDE - width) / 2 - x0, (SIDE - height) / 2 - y0
    body = "\n    ".join(paths)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIDE} {SIDE}" width="{SIDE}" height="{SIDE}">\n'
            f'  <rect width="{SIDE}" height="{SIDE}" fill="#ffffff"/>\n'
            f'  <g transform="translate({dx:.3f} {dy:.3f})">\n    {body}\n  </g>\n</svg>\n')


def main(source_dir: str) -> None:
    (TARGET / "images").mkdir(parents=True, exist_ok=True)
    for letter in string.ascii_lowercase:
        svg = normalize(Path(source_dir) / f"{letter}.svg")
        (TARGET / "images" / f"{letter}.svg").write_text(svg, encoding="utf-8", newline="\n")
    config = {
        "name": "Langue des signes américaine (ASL)",
        "description": "Alphabet manuel de la langue des signes américaine (dactylologie), vu par la personne "
                       "en face ; J et Z se tracent en mouvement (flèches).",
        "type": "alphabet",
        "category": "alphabets",
        "version": "1.0.0",
        "tags": ["langue des signes", "ASL", "dactylologie", "alphabet manuel", "mains", "sourds",
                 "fingerspelling", "visuel", "communication"],
        "sources": [
            {"type": "author", "label": "Dessins : WPClipart (Paul Sherman), domaine public",
             "url": "https://www.wpclipart.com/sign_language/American_ABCs/"},
            {"type": "reference", "label": "Wikimedia Commons, catégorie ASL letters",
             "url": "https://commons.wikimedia.org/wiki/Category:ASL_letters"},
        ],
        "alphabetConfig": {
            "type": "images",
            "imageFormat": "svg",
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
