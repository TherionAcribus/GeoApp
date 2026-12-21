"""Jeux de langage (langues de cour de récréation) : codage et décodage.

Familles de règles :

- **écho de voyelle** : chaque voyelle (ou groupe de voyelles) est répétée
  derrière un infixe. B-Sprache (``a`` -> ``aba``), langue en P
  (jeringonza, P-taal), langage F (farfallino, ``bonjour`` ->
  ``bofonjoufour``), Löffelsprache (``a`` -> ``alewa``), Hühnersprache
  (``a`` -> ``ahadefa``), Gräfnisch (``a`` -> ``anafa``) ;
- **préfixe de voyelle** : un préfixe devant les voyelles. Javanais
  (``bonjour`` -> ``bavonjavour``), Turkey Irish (``ab``), Ubbi Dubbi (``ub``) ;
- **écho de consonne** : Räubersprache / rövarspråket (``k`` -> ``kok``),
  Opish (``k`` -> ``kop``) ;
- **épellation** : Erbsensprache (``S`` -> ``Serbse``, ``a`` -> ``arbse``) ;
- **déplacement** : Pig Latin (``who`` -> ``owhay``) et louchebem
  (``boucher`` -> ``loucherbem``). Leur décodage est ambigu (combien de
  consonnes remettre devant ?) : chaque mot est départagé avec le
  vocabulaire de la langue.

Règles allemandes et anglaises d'après la page « Spielsprachen » de
kryptografie.de, dont les exemples servent de tests. Le verlan n'est pas
traité : ses inversions de syllabes sont irrégulières (meuf, keuf, relou).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics

try:
    from gc_backend.plugins.scoring.language_model import language_model
except Exception:  # pragma: no cover - exécution sans les ressources de scoring
    language_model = None  # type: ignore[assignment]


# ----------------------------------------------------------------------
# Lettres
# ----------------------------------------------------------------------
def is_vowel(char: str) -> bool:
    if not char.isalpha():
        return False
    lower = char.lower()
    return lower in "æœ" or remove_diacritics(lower) in ("a", "e", "i", "o", "u", "y")


def is_consonant(char: str) -> bool:
    return char.isalpha() and not is_vowel(char)


def _vowel_runs(text: str) -> int:
    """Nombre de groupes de voyelles consécutives."""
    return sum(1 for i, ch in enumerate(text) if is_vowel(ch) and (i == 0 or not is_vowel(text[i - 1])))


def _capitalize_like(word: str, model: str) -> str:
    if model[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


# ----------------------------------------------------------------------
# Écho de voyelle : V -> V + infixe + V (+ infixe2 + V)
# ----------------------------------------------------------------------
def encode_echo(text: str, infixes: Sequence[str]) -> str:
    out, i, n = [], 0, len(text)
    while i < n:
        if is_vowel(text[i]):
            j = i
            while j < n and is_vowel(text[j]):
                j += 1
            group = text[i:j]
            out.append(group + "".join(infix + group.lower() for infix in infixes))
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def decode_echo(text: str, infixes: Sequence[str]) -> Tuple[str, float]:
    """Retire les échos ; tolère les deux usages des diphtongues (``eibei`` et ``ebei``)."""
    out, i, n = [], 0, len(text)
    low = text.lower()
    echoed = 0
    while i < n:
        if is_vowel(text[i]):
            j = i
            while j < n and is_vowel(text[j]):
                j += 1
            group = low[i:j]
            tail = "".join(infix + group for infix in infixes)
            out.append(text[i:j])
            if low.startswith(tail, j):
                echoed += 1
                i = j + len(tail)
            else:
                i = j
        else:
            out.append(text[i])
            i += 1
    decoded = "".join(out)
    return decoded, echoed / max(1, _vowel_runs(decoded))


# ----------------------------------------------------------------------
# Préfixe de voyelle : javanais, Turkey Irish, Ubbi Dubbi
# ----------------------------------------------------------------------
def encode_prefix(text: str, prefix: str, every_vowel: bool, after_consonant_only: bool) -> str:
    out, previous = [], ""
    for char in text:
        if is_vowel(char):
            starts_group = not is_vowel(previous)
            boundary = not previous.isalpha() or is_consonant(previous)
            if every_vowel or (starts_group and (boundary or not after_consonant_only)):
                if char.isupper():
                    out.append(prefix.capitalize() + char.lower())
                else:
                    out.append(prefix + char)
                previous = char
                continue
        out.append(char)
        previous = char
    return "".join(out)


def decode_prefix(text: str, prefix: str) -> Tuple[str, float]:
    out, i, n, size = [], 0, len(text), len(prefix)
    low = text.lower()
    decoded_count = 0
    while i < n:
        if low.startswith(prefix, i) and i + size < n and is_vowel(text[i + size]):
            vowel = text[i + size]
            out.append(vowel.upper() if text[i].isupper() else vowel)
            decoded_count += 1
            i += size + 1
        else:
            out.append(text[i])
            i += 1
    decoded = "".join(out)
    return decoded, min(1.0, decoded_count / max(1, _vowel_runs(decoded)))


# ----------------------------------------------------------------------
# Écho de consonne : Räubersprache (C o C), Opish (C op)
# ----------------------------------------------------------------------
def encode_consonant(text: str, template: str) -> str:
    """``template`` : ``{c}`` = la consonne en minuscule, ex. ``o{c}`` ou ``op``."""
    return "".join(char + template.format(c=char.lower()) if is_consonant(char) else char for char in text)


def decode_consonant(text: str, template: str) -> Tuple[str, float]:
    out, i, n = [], 0, len(text)
    low = text.lower()
    consonants = echoed = 0
    while i < n:
        char = text[i]
        if is_consonant(char):
            consonants += 1
            tail = template.format(c=char.lower())
            if low.startswith(tail, i + 1):
                echoed += 1
                out.append(char)
                i += 1 + len(tail)
                continue
        out.append(char)
        i += 1
    return "".join(out), echoed / max(1, consonants)


# ----------------------------------------------------------------------
# Erbsensprache : chaque lettre épelée, « erbse » après une consonne, « rbse » après une voyelle
# ----------------------------------------------------------------------
_WORD_SEPARATORS = {"/", "|", "//"}


def encode_erbsen(text: str) -> str:
    words = []
    for word in text.split():
        tokens = [ch + ("rbse" if is_vowel(ch) else "erbse") if ch.isalpha() else ch for ch in word]
        words.append(" ".join(tokens))
    return " / ".join(words)


def decode_erbsen(text: str) -> Tuple[str, float]:
    tokens = text.split()
    words: List[str] = []
    current: List[str] = []
    letters = 0
    for token in tokens:
        core = token.rstrip(".,;:!?")
        trailing = token[len(core):]
        lower = core.lower()
        letter: Optional[str] = None
        if len(core) == 5 and lower.endswith("rbse") and is_vowel(core[0]):
            letter = core[0]
        elif len(core) == 6 and lower[1:] == "erbse" and core[0].isalpha():
            letter = core[0]
        if letter is not None:
            letters += 1
            current.append(letter + trailing)
            if trailing:
                words.append("".join(current))
                current = []
            continue
        if current:
            words.append("".join(current))
            current = []
        if token not in _WORD_SEPARATORS:
            words.append(token)
    if current:
        words.append("".join(current))
    return " ".join(words), letters / max(1, len([t for t in tokens if t not in _WORD_SEPARATORS]))


# ----------------------------------------------------------------------
# Déplacements : Pig Latin, louchebem (départagés par le vocabulaire)
# ----------------------------------------------------------------------
_WORD_RE = re.compile(r"[^\W\d_]+")


def _vocabulary(lang: str) -> Dict[str, float]:
    if language_model is None:
        return {}
    try:
        model = language_model(lang)
    except Exception:
        return {}
    return model.segment_vocab if model else {}


_ONE_LETTER_WORDS = {"a": 3.0, "i": 3.0, "y": 5.0, "o": 6.0}  # le vocabulaire ne garde que 2 lettres et plus


def _word_cost(word: str, vocabulary: Dict[str, float]) -> float:
    key = remove_diacritics(word).lower()
    return vocabulary.get(key, _ONE_LETTER_WORDS.get(key, float("inf")))


def _leading_consonants(word: str) -> int:
    lower = word.lower()
    count = 0
    while count < len(word) and (is_consonant(word[count]) or (count == 0 and lower[0] == "y")):
        count += 1
        if lower[count - 1:count + 1] == "qu":
            count += 1  # « qu » se déplace d'un bloc
    return count


def _trailing_consonant_splits(core: str) -> List[str]:
    """Remet devant 1, 2… des consonnes de la fin : ``owh`` -> ``how``, ``who``."""
    run = 0
    while run < len(core) and is_consonant(core[-1 - run]):
        run += 1
    return [core[-k:] + core[:-k] for k in range(1, run + 1)]


def encode_pig_latin(text: str) -> str:
    def word(match: re.Match) -> str:
        original = match.group(0)
        lead = _leading_consonants(original)
        if lead == 0:
            return original + "yay"
        if lead == len(original):
            return original + "ay"
        moved = original[lead:] + original[:lead].lower() + "ay"
        return _capitalize_like(moved.lower(), original)

    return _WORD_RE.sub(word, text)


def _pig_latin_candidates(lower: str) -> List[str]:
    if len(lower) < 3 or not lower.endswith("ay"):
        return []
    base = lower[:-2]
    if not is_vowel(base[0]):
        return _trailing_consonant_splits(base)
    # Commence par une voyelle : mot à voyelle initiale + « yay » (règle usuelle), « way », « hay »
    # ou « ay » ; ou mot à consonne initiale déplacée. Pour un mot inconnu, le premier candidat sert.
    markers = [base[:-1] for marker in ("y", "w", "h") if base.endswith(marker) and len(base) > 1]
    return markers + _trailing_consonant_splits(base) + [base]


LOUCHEBEM_SUFFIXES = ("muche", "oque", "uche", "iche", "anche", "onche", "em", "ès", "és", "ji", "oc", "ic", "é", "i", "e")


def encode_louchebem(text: str, suffix: str = "em") -> str:
    def word(match: re.Match) -> str:
        original = match.group(0)
        lead = _leading_consonants(original)
        if len(original) < 3 or lead == 0 or lead == len(original):
            return original
        moved = "l" + original[lead:] + original[:lead].lower() + suffix
        return _capitalize_like(moved.lower(), original)

    return _WORD_RE.sub(word, text)


def _louchebem_candidates(lower: str) -> List[str]:
    if len(lower) < 4 or not lower.startswith("l"):
        return []
    candidates = []
    for suffix in LOUCHEBEM_SUFFIXES:
        if lower.endswith(suffix) and len(lower) - len(suffix) >= 3:
            core = lower[1:-len(suffix)]
            candidates.extend(_trailing_consonant_splits(core))
    return candidates


def decode_by_vocabulary(text: str, candidates_for: Callable[[str], List[str]], lang: str) -> Tuple[str, float]:
    vocabulary = _vocabulary(lang)
    words = decoded = 0

    def word(match: re.Match) -> str:
        nonlocal words, decoded
        original = match.group(0)
        words += 1
        candidates = candidates_for(original.lower())
        if not candidates:
            return original
        best = min(candidates, key=lambda c: _word_cost(c, vocabulary))
        best_cost = _word_cost(best, vocabulary)
        if best_cost == float("inf"):
            best = candidates[0]  # mot inconnu : une seule consonne déplacée, le cas le plus courant
        elif _word_cost(original, vocabulary) <= best_cost:
            return original  # vrai mot de la langue : on le garde
        decoded += 1
        return _capitalize_like(best, original)

    output = _WORD_RE.sub(word, text)
    return output, decoded / max(1, words)


# ----------------------------------------------------------------------
# Catalogue
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Game:
    key: str
    label: str
    example: str
    encode: Callable[[str], str]
    decode: Callable[[str], Tuple[str, float]]
    min_coverage: float = 0.5
    lang: Optional[str] = None  # langue du vocabulaire (déplacements)


def _echo(infixes: Sequence[str]):
    return (lambda t: encode_echo(t, infixes)), (lambda t: decode_echo(t, infixes))


GAMES: Dict[str, Game] = {}
for _key, _label, _example, (_enc, _dec) in (
    ("b_sprache", "B-Sprache (de)", "Regel -> Rebegebel", _echo(["b"])),
    ("p_language", "Langue en P (jeringonza, P-taal)", "casa -> capasapa", _echo(["p"])),
    ("f_language", "Langage F (farfallino)", "bonjour -> bofonjoufour", _echo(["f"])),
    ("loeffelsprache", "Löffelsprache (de)", "So -> Solewo", _echo(["lew"])),
    ("huehnersprache", "Hühnersprache (de)", "ist -> ihidefist", _echo(["h", "def"])),
    ("graefnisch", "Gräfnisch (ch)", "Kinder -> Kinifindenefer", _echo(["n", "f"])),
):
    GAMES[_key] = Game(_key, _label, _example, _enc, _dec)
GAMES.update({
    "javanais": Game(
        "javanais", "Javanais (fr)", "bonjour -> bavonjavour",
        lambda t: encode_prefix(t, "av", every_vowel=False, after_consonant_only=True),
        lambda t: decode_prefix(t, "av"),
    ),
    "turkey_irish": Game(
        "turkey_irish", "Turkey Irish (en)", "this -> thabis",
        lambda t: encode_prefix(t, "ab", every_vowel=True, after_consonant_only=False),
        lambda t: decode_prefix(t, "ab"),
    ),
    "ubbi_dubbi": Game(
        "ubbi_dubbi", "Ubbi Dubbi (en)", "hello -> hubellubo",
        lambda t: encode_prefix(t, "ub", every_vowel=False, after_consonant_only=False),
        lambda t: decode_prefix(t, "ub"),
    ),
    "raeubersprache": Game(
        "raeubersprache", "Räubersprache / rövarspråket", "Kalle -> Kokalollole",
        lambda t: encode_consonant(t, "o{c}"), lambda t: decode_consonant(t, "o{c}"),
    ),
    "opish": Game(
        "opish", "Opish (en)", "Why -> Wophopy",
        lambda t: encode_consonant(t, "op"), lambda t: decode_consonant(t, "op"),
    ),
    "erbsensprache": Game(
        "erbsensprache", "Erbsensprache (de)", "Satz -> Serbse arbse terbse zerbse",
        encode_erbsen, decode_erbsen,
    ),
    "pig_latin": Game(
        "pig_latin", "Pig Latin (en)", "who -> owhay",
        encode_pig_latin, lambda t: decode_by_vocabulary(t, _pig_latin_candidates, "en"), lang="en",
    ),
    "louchebem": Game(
        "louchebem", "Louchebem (fr)", "boucher -> loucherbem",
        encode_louchebem, lambda t: decode_by_vocabulary(t, _louchebem_candidates, "fr"),
        min_coverage=0.25, lang="fr",
    ),
})


class LanguageGamesPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "language_games"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        choice = str(inputs.get("game", "auto") or "auto").lower()
        if choice != "auto" and choice not in GAMES:
            return self._error_response(f"Jeu inconnu : {choice} (choix : auto, {', '.join(GAMES)}).", start)

        if mode == "encode":
            if choice == "auto":
                return self._error_response("Choisissez le jeu de langage à utiliser pour encoder.", start)
            game = GAMES[choice]
            result = self._make_result(
                text_output=game.encode(text),
                confidence=1.0,
                parameters={"mode": "encode", "game": game.key},
                metadata={"description": game.label},
            )
            return self._ok_response([result], f"{game.label} : {game.example}", start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)

        games = list(GAMES.values()) if choice == "auto" else [GAMES[choice]]
        candidates = []
        for game in games:
            output, coverage = game.decode(text)
            if output == text:
                continue
            if choice == "auto" and coverage < game.min_coverage:
                continue
            score = self._score_full(output)
            candidates.append((round(min(1.0, 0.55 * score + 0.45 * coverage), 3), coverage, game, output))
        if not candidates:
            if choice == "auto":
                return self._error_response("Aucun jeu de langage reconnu dans ce texte.", start)
            return self._error_response(f"Le texte ne contient rien à retirer pour : {GAMES[choice].label}.", start)
        candidates.sort(key=lambda item: item[0], reverse=True)
        results = [
            self._make_result(
                text_output=output,
                confidence=confidence,
                parameters={"mode": "decode", "game": game.key},
                metadata={"description": game.label, "coverage": round(coverage, 3), "example": game.example},
                result_id=f"result_{index}",
            )
            for index, (confidence, coverage, game, output) in enumerate(candidates, 1)
        ]
        best = candidates[0]
        return self._ok_response(results, f"{best[2].label} : {best[3][:80]}", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return LanguageGamesPlugin().execute(inputs)
