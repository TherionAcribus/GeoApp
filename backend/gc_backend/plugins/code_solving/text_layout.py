"""Mise en page d'un texte source : lignes, paragraphes, mots, passages mis en
valeur dans du HTML.

Les plugins qui comptent dans un texte (acrostiches, chiffre de livre)
reçoivent souvent la description d'une géocache, c'est-à-dire du HTML : les
retours à la ligne y sont des ``<br>`` ou des ``<p>``, pas des ``\\n``.
``source_lines`` les reconstruit avant de compter.

Conventions de comptage :

- une **ligne** est une ligne non vide (option : compter aussi les vides) ;
- un **paragraphe** est un bloc de lignes séparé par une ligne vide ;
- un **mot** est un groupe séparé par des espaces, débarrassé de sa
  ponctuation de bord : « l'arbre » et « rendez-vous » comptent pour un mot,
  « — » seul n'en est pas un. Option : couper aussi aux apostrophes ;
- les **lettres** d'un mot sont ses caractères alphabétiques (accents compris).
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Dict, List, Tuple

# Une vraie balise : nom collé au chevron (« a < b et c > d » n'est pas du HTML).
_TAG = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?/?>")
# Blocs qui séparent des paragraphes (ligne vide), et ceux qui changent seulement de ligne.
_PARAGRAPH_TAGS = {
    "p", "div", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "pre", "hr", "section", "article", "header", "footer",
}
_LINE_TAGS = {"br", "li", "tr", "dd", "dt"}
_VOID_TAGS = {"br", "hr", "img", "input", "meta", "link", "wbr", "area", "col", "embed", "source", "track", "base"}
_APOSTROPHES = "'’ʼ`"


def looks_like_html(text: str) -> bool:
    return bool(_TAG.search(text or ""))


class _TextExtractor(HTMLParser):
    """HTML -> texte : un retour à la ligne par bloc ou ``<br>``, scripts et styles ignorés.

    Relève aussi les passages mis en valeur (gras, italique, souligné, couleur).
    """

    EMPHASIS = {
        "b": "bold", "strong": "bold",
        "i": "italic", "em": "italic",
        "u": "underline", "ins": "underline",
        "mark": "colored", "font": "colored",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.skip_depth = 0
        self.open_tags: List[Tuple[str, str]] = []  # (balise, type de mise en valeur ou "")
        self.emphasis: Dict[str, List[str]] = {}

    def _kind(self, tag: str, attrs) -> str:
        kind = self.EMPHASIS.get(tag, "")
        if tag == "font" and not any(name == "color" for name, _ in attrs):
            kind = ""
        if tag == "span":
            style = " ".join(value or "" for name, value in attrs if name == "style").lower()
            if re.search(r"(^|;|\s)color\s*:", style):
                kind = "colored"
            elif "font-weight" in style and ("bold" in style or re.search(r"font-weight\s*:\s*[6-9]00", style)):
                kind = "bold"
            elif "italic" in style:
                kind = "italic"
            elif "underline" in style:
                kind = "underline"
        return kind

    def _break(self, tag: str) -> None:
        if tag in _PARAGRAPH_TAGS:
            self.parts.append("\n\n")
        elif tag in _LINE_TAGS:
            self.parts.append("\n")

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip_depth += 1
        self._break(tag)
        if tag not in _VOID_TAGS:  # un <br> n'a pas de balise fermante : ne pas l'empiler
            self.open_tags.append((tag, self._kind(tag, attrs)))

    def handle_startendtag(self, tag, attrs):
        self._break(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip_depth:
            self.skip_depth -= 1
        if tag in _PARAGRAPH_TAGS:
            self.parts.append("\n\n")
        # Dépile jusqu'à la balise ouvrante correspondante (HTML mal fermé toléré).
        if any(open_tag == tag for open_tag, _ in self.open_tags):
            while self.open_tags:
                open_tag, _ = self.open_tags.pop()
                if open_tag == tag:
                    break

    def handle_data(self, data):
        if self.skip_depth:
            return
        data = re.sub(r"[ \t\r\n]+", " ", data)
        self.parts.append(data)
        for kind in {kind for _, kind in self.open_tags if kind}:
            self.emphasis.setdefault(kind, []).append(data)


def html_to_text(source: str) -> str:
    """Texte d'un HTML, avec un retour à la ligne par bloc ; un texte brut est rendu tel quel."""
    if not looks_like_html(source):
        return source
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = [line.strip() for line in text.split("\n")]
    # Les blocs imbriqués produisent plusieurs retours : au plus une ligne vide à la suite.
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


_LINE_END_TAG = re.compile(
    r"<br\s*/?>|</(?:p|div|li|tr|h[1-6]|pre|blockquote|dd|dt|section|article)\s*>", re.IGNORECASE
)


def html_source_text(source: str, line_breaks: bool = False) -> str:
    """Texte source d'un HTML, **tous les blancs conservés** (rien n'est tassé ni rogné).

    Pour les plugins qui lisent les blancs eux-mêmes (programme Whitespace, espaces en fin de
    ligne de SNOW, espaces doublés entre les mots) ou les caractères invisibles : les balises
    sont retirées entières (les espaces entre leurs attributs ne sont pas du texte), scripts et
    styles aussi, les délimiteurs de commentaires seulement (leur contenu reste) ; les entités
    sont décodées (``&#9;`` donne une vraie tabulation, ``&zwnj;`` un antiliant). Un texte brut
    est rendu tel quel.

    ``line_breaks`` : un ``<br>`` ou une fin de bloc (``</p>``, ``</div>``…) donne en plus un
    retour à la ligne, pour les lectures « fin de ligne » d'un texte collé dans un éditeur
    visuel qui met tout sur une seule ligne de source. À éviter pour un programme Whitespace,
    où un retour à la ligne de plus est une instruction.
    """
    if not looks_like_html(source):
        return source
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", "", source, flags=re.IGNORECASE | re.DOTALL)
    text = text.replace("<!--", "").replace("-->", "")
    if line_breaks:
        text = _LINE_END_TAG.sub(lambda match: match.group(0) + "\n", text)
    text = _TAG.sub("", text)
    return html.unescape(text)


def html_emphasis(source: str) -> Dict[str, str]:
    """Texte des passages en gras / italique / souligné / couleur, par type (vide pour un texte brut)."""
    if not looks_like_html(source):
        return {}
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    return {
        kind: re.sub(r"\s+", " ", " ".join(chunks)).strip()
        for kind, chunks in parser.emphasis.items()
        if "".join(chunks).strip()
    }


def source_lines(source: str, keep_empty: bool = False) -> List[str]:
    lines = html_to_text(source).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.strip() for line in lines]
    return lines if keep_empty else [line for line in lines if line]


def source_paragraphs(source: str) -> List[List[str]]:
    """Paragraphes (listes de lignes non vides), séparés par des lignes vides."""
    paragraphs: List[List[str]] = [[]]
    for line in source_lines(source, keep_empty=True):
        if line:
            paragraphs[-1].append(line)
        elif paragraphs[-1]:
            paragraphs.append([])
    return [p for p in paragraphs if p]


def line_words(line: str, split_apostrophes: bool = False) -> List[str]:
    """Mots d'une ligne (voir les conventions du module)."""
    words: List[str] = []
    for chunk in line.split():
        pieces = re.split(f"[{_APOSTROPHES}]", chunk) if split_apostrophes else [chunk]
        for piece in pieces:
            word = re.sub(r"^[^\w]+|[^\w]+$", "", piece)
            if word and re.search(r"[^\W_]", word):
                words.append(word)
    return words


def word_letters(word: str) -> str:
    return "".join(ch for ch in word if ch.isalpha())


__all__ = [
    "html_emphasis",
    "html_to_text",
    "line_words",
    "looks_like_html",
    "source_lines",
    "source_paragraphs",
    "word_letters",
]
