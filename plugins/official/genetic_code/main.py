"""Code génétique : ADN / ARN -> lettres.

Trois lectures :

- **codons** : le code génétique standard. Chaque triplet de bases (codon)
  donne un acide aminé, écrit avec son code d'une lettre (AUG = M,
  méthionine). Les 3 codons stop donnent ``*`` (ou une espace) ; en
  option, UGA = U (sélénocystéine) et UAG = O (pyrrolysine). Sortie en
  codes d'une lettre, de trois lettres (Met-Gly…) ou en noms français.
  Le brin peut être lu tel quel, complémentaire ou complémentaire inversé,
  et un texte sans séparation est lu dans les 3 cadres de lecture.
- **pseudo_dna** : le « pseudo-code ADN » des énigmes (décrit sur
  kryptografie.de) : 64 caractères (A-Z, a-z, 0-9, espace, point) numérotés
  de AAA à TTT, l'espace placée entre N et O (ATG), le point entre s et t
  (GTG).
- **three_letter** : des abréviations à trois lettres (``Met-His-Gly`` ou
  ``MetHisGly``) -> codes d'une lettre.

Encodage : lettres -> codons (un codon par lettre ; les lettres sans acide
aminé B, J, X, Z, et O, U sans l'option étendue, sont signalées) ou pseudo-ADN.
"""

from __future__ import annotations

import re
import time
from itertools import product
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, remove_diacritics


# ----------------------------------------------------------------------
# Code génétique standard (codons ARN)
# ----------------------------------------------------------------------
_CODONS_BY_AMINO_ACID = {
    "F": "UUU UUC", "L": "CUU CUC CUA CUG UUA UUG", "I": "AUU AUC AUA", "M": "AUG",
    "V": "GUU GUC GUA GUG", "S": "UCU UCC UCA UCG AGU AGC", "P": "CCU CCC CCA CCG",
    "T": "ACU ACC ACA ACG", "A": "GCU GCC GCA GCG", "Y": "UAU UAC", "H": "CAU CAC",
    "Q": "CAA CAG", "N": "AAU AAC", "K": "AAA AAG", "D": "GAU GAC", "E": "GAA GAG",
    "C": "UGU UGC", "W": "UGG", "R": "CGU CGC CGA CGG AGA AGG", "G": "GGU GGC GGA GGG",
    "*": "UAA UAG UGA",
}
CODON_TABLE: Dict[str, str] = {
    codon: letter for letter, codons in _CODONS_BY_AMINO_ACID.items() for codon in codons.split()
}
assert len(CODON_TABLE) == 64
EXTENDED_CODONS = {"UGA": "U", "UAG": "O"}  # sélénocystéine, pyrrolysine

AMINO_ACIDS: Dict[str, Tuple[str, str]] = {  # lettre -> (abréviation, nom)
    "A": ("Ala", "alanine"), "R": ("Arg", "arginine"), "N": ("Asn", "asparagine"),
    "D": ("Asp", "acide aspartique"), "C": ("Cys", "cystéine"), "Q": ("Gln", "glutamine"),
    "E": ("Glu", "acide glutamique"), "G": ("Gly", "glycine"), "H": ("His", "histidine"),
    "I": ("Ile", "isoleucine"), "L": ("Leu", "leucine"), "K": ("Lys", "lysine"),
    "M": ("Met", "méthionine"), "F": ("Phe", "phénylalanine"), "P": ("Pro", "proline"),
    "S": ("Ser", "sérine"), "T": ("Thr", "thréonine"), "W": ("Trp", "tryptophane"),
    "Y": ("Tyr", "tyrosine"), "V": ("Val", "valine"), "U": ("Sec", "sélénocystéine"),
    "O": ("Pyl", "pyrrolysine"), "*": ("Stop", "stop"),
}
_THREE_TO_ONE = {abbreviation.upper(): letter for letter, (abbreviation, _) in AMINO_ACIDS.items()}
_THREE_TO_ONE.update({"TER": "*", "STP": "*", "XLE": "J", "ASX": "B", "GLX": "Z", "XAA": "X"})
_SEPARATORS = re.compile(r"[\s,;:/_\-.]+")

# ----------------------------------------------------------------------
# Pseudo-code ADN (AAA … TTT dans l'ordre A-Z, a-z, 0-9 ; espace et point intercalés)
# ----------------------------------------------------------------------
_PSEUDO_ORDER = (
    "ABCDEFGHIJKLMN" + " " + "OPQRSTUVWXYZ" + "abcdefghijklmnopqrs" + "." + "tuvwxyz" + "0123456789"
)
assert len(_PSEUDO_ORDER) == 64
PSEUDO_DNA: Dict[str, str] = {
    "".join(bases): char for bases, char in zip(product("ACGT", repeat=3), _PSEUDO_ORDER)
}
PSEUDO_DNA_REVERSE = {char: triplet for triplet, char in PSEUDO_DNA.items()}

_COMPLEMENT = str.maketrans("ACGU", "UGCA")
STRANDS = {
    "coding": "brin lu tel quel",
    "complement": "brin complémentaire",
    "reverse_complement": "brin complémentaire inversé",
}
STOP_SYMBOLS = {"star": "*", "space": " ", "dot": "."}


def parse_bases(text: str) -> Tuple[List[str], bool]:
    """Bases normalisées en ARN (T -> U). Renvoie (groupes, groupés par 3 ?)."""
    upper = remove_diacritics(text).upper()
    groups = [g.replace("T", "U") for g in re.findall(r"[ACGTU]+", upper)]
    grouped = len(groups) > 1 and all(len(g) == 3 for g in groups)
    return groups, grouped


def transform_strand(bases: str, strand: str) -> str:
    if strand == "complement":
        return bases.translate(_COMPLEMENT)
    if strand == "reverse_complement":
        return bases.translate(_COMPLEMENT)[::-1]
    return bases


def translate_codons(bases: str, extended: bool = False) -> List[str]:
    """Codons ARN (sans séparation) -> codes d'une lettre (``*`` pour stop)."""
    letters = []
    for index in range(0, len(bases) - 2, 3):
        codon = bases[index:index + 3]
        letters.append(EXTENDED_CODONS.get(codon, CODON_TABLE[codon]) if extended else CODON_TABLE[codon])
    return letters


def render_amino_acids(letters: List[str], output: str, stop_symbol: str) -> str:
    if output == "three_letter":
        return "-".join(AMINO_ACIDS[letter][0] for letter in letters)
    if output == "name":
        return ", ".join(AMINO_ACIDS[letter][1] for letter in letters)
    return "".join(stop_symbol if letter == "*" else letter for letter in letters)


def decode_pseudo_dna(text: str) -> Optional[str]:
    upper = remove_diacritics(text).upper()
    if "U" in upper:
        return None
    bases = "".join(re.findall(r"[ACGT]", upper))
    if len(bases) < 3 or len(bases) % 3:
        return None
    return "".join(PSEUDO_DNA[bases[i:i + 3]] for i in range(0, len(bases), 3))


def decode_three_letter(text: str) -> Optional[Tuple[str, int]]:
    """``Met-His-Gly`` ou ``MetHisGly`` -> ``MHG`` ; None si le texte n'est pas fait d'abréviations."""
    tokens = [token.upper() for token in _SEPARATORS.split(text) if token]
    if len(tokens) >= 2 and all(token in _THREE_TO_ONE for token in tokens):
        return "".join(_THREE_TO_ONE[token] for token in tokens), len(tokens)
    compact = "".join(tokens)
    if len(compact) < 6 or len(compact) % 3:
        return None
    letters = []
    for index in range(0, len(compact), 3):
        letter = _THREE_TO_ONE.get(compact[index:index + 3])
        if letter is None:
            return None
        letters.append(letter)
    return "".join(letters), len(letters)


def looks_like_bases(text: str) -> bool:
    """Au moins 6 lettres (2 codons), presque toutes A, C, G, T ou U."""
    letters = re.findall(r"[A-Za-z]", text)
    bases = [letter for letter in letters if letter.upper() in "ACGTU"]
    return len(bases) >= 6 and len(bases) >= 0.9 * len(letters)


class GeneticCodePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "genetic_code"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        variant = str(inputs.get("variant", "auto") or "auto").lower()
        if variant not in {"auto", "codons", "pseudo_dna", "three_letter"}:
            return self._error_response(f"Lecture inconnue : {variant}", start)
        extended = str(inputs.get("extended", "")).lower() in {"1", "true", "yes", "on"}
        stop_symbol = STOP_SYMBOLS.get(str(inputs.get("stop", "star") or "star").lower(), "*")
        if mode == "encode":
            return self._encode(text, variant, inputs, extended, stop_symbol, start)
        if mode not in {"decode", "detect"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        return self._decode(text, variant, inputs, extended, stop_symbol, start)

    # ------------------------------------------------------------------
    # Décodage
    # ------------------------------------------------------------------
    def _decode(self, text, variant, inputs, extended, stop_symbol, start) -> Dict[str, Any]:
        output = str(inputs.get("output", "one_letter") or "one_letter").lower()
        strand_choice = str(inputs.get("strand", "coding") or "coding").lower()
        frame_choice = str(inputs.get("frame", "auto") or "auto").lower()
        if strand_choice != "all" and strand_choice not in STRANDS:
            return self._error_response(f"Brin inconnu : {strand_choice}", start)
        if frame_choice not in {"auto", "0", "1", "2"}:
            return self._error_response("Cadre de lecture : auto, 0, 1 ou 2", start)

        candidates: List[Dict[str, Any]] = []
        if variant in {"auto", "three_letter"}:
            decoded = decode_three_letter(text)
            if decoded:
                letters, count = decoded
                candidates.append({
                    "text": letters.replace("*", stop_symbol),
                    "parameters": {"variant": "three_letter"},
                    "description": f"{count} abréviations d'acides aminés -> codes d'une lettre",
                    "bonus": 0.3,
                })
            elif variant == "three_letter":
                return self._error_response(
                    "Le texte n'est pas une suite d'abréviations à trois lettres (Ala, Arg, Asn…).", start
                )

        groups, grouped = parse_bases(text)
        bases = "".join(groups)
        dna_text = variant != "auto" or looks_like_bases(text)
        if variant in {"auto", "codons"} and dna_text and len(bases) >= 3:
            strands = list(STRANDS) if strand_choice == "all" else [strand_choice]
            frames = [0] if grouped else ([0, 1, 2] if frame_choice == "auto" else [int(frame_choice)])
            if grouped and frame_choice not in {"auto", "0"}:
                frames = [int(frame_choice)]
            for strand in strands:
                strand_bases = transform_strand(bases, strand)
                for frame in frames:
                    letters = translate_codons(strand_bases[frame:], extended)
                    if not letters:
                        continue
                    leftover = (len(strand_bases) - frame) % 3
                    description = f"Codons ({STRANDS[strand]}"
                    description += f", cadre {frame})" if len(frames) > 1 or frame else ")"
                    if leftover:
                        description += f" ; {leftover} base(s) en trop ignorée(s)"
                    candidates.append({
                        "text": render_amino_acids(letters, output, stop_symbol),
                        "score_text": "".join(" " if letter == "*" else letter for letter in letters),
                        "parameters": {"variant": "codons", "strand": strand, "frame": frame, "output": output},
                        "description": description,
                        "bonus": (0.1 if strand == "coding" else 0.0) + (0.1 if not leftover else 0.0),
                    })
        if variant in {"auto", "pseudo_dna"} and dna_text:
            decoded_pseudo = decode_pseudo_dna(text)
            if decoded_pseudo is not None:
                candidates.append({
                    "text": decoded_pseudo,
                    "parameters": {"variant": "pseudo_dna"},
                    "description": "Pseudo-code ADN (AAA = A … TTT = 9)",
                    "bonus": 0.1,
                })
            elif variant == "pseudo_dna":
                return self._error_response(
                    "Pseudo-code ADN : il faut un multiple de 3 bases A, C, G, T (sans U).", start
                )
        if not candidates:
            return self._error_response("Aucune base A, C, G, T/U ni abréviation d'acide aminé reconnue.", start)

        for candidate in candidates:
            score = self._score_full(candidate.get("score_text", candidate["text"]))
            candidate["confidence"] = round(min(1.0, 0.6 * score + candidate["bonus"]), 3)
        candidates.sort(key=lambda c: c["confidence"], reverse=True)
        results = [
            self._make_result(
                text_output=candidate["text"],
                confidence=candidate["confidence"],
                parameters={"mode": "decode", **candidate["parameters"]},
                metadata={"description": candidate["description"]},
                result_id=f"result_{index}",
            )
            for index, candidate in enumerate(candidates, 1)
        ]
        best = candidates[0]
        return self._ok_response(results, f"{best['description']} : {best['text'][:80]}", start)

    # ------------------------------------------------------------------
    # Encodage
    # ------------------------------------------------------------------
    def _encode(self, text, variant, inputs, extended, stop_symbol, start) -> Dict[str, Any]:
        rna = str(inputs.get("alphabet", "dna") or "dna").lower() == "rna"
        if variant == "pseudo_dna":
            plain = remove_diacritics(text)
            triplets, missing = [], []
            for char in plain:
                if char in PSEUDO_DNA_REVERSE:
                    triplets.append(PSEUDO_DNA_REVERSE[char])
                elif not char.isspace():
                    missing.append(char)
                else:
                    triplets.append(PSEUDO_DNA_REVERSE[" "])
            output = " ".join(triplets)
            description = "Pseudo-code ADN (AAA = A … TTT = 9)"
        else:
            first_codon = {letter: codons.split()[0] for letter, codons in _CODONS_BY_AMINO_ACID.items()}
            if extended:
                first_codon.update({"U": "UGA", "O": "UAG"})
            triplets, missing = [], []
            for char in remove_diacritics(text).upper():
                if char == "*" or (char.isspace() and stop_symbol == " "):
                    triplets.append(first_codon["*"])  # stop, ou séparateur de mots
                elif char in first_codon:
                    triplets.append(first_codon[char])
                elif char.isalnum():
                    missing.append(char)
            if not rna:
                triplets = [t.replace("U", "T") for t in triplets]
            output = " ".join(triplets)
            description = "Code génétique (premier codon de chaque acide aminé)"
        if not triplets:
            return self._error_response("Aucun caractère encodable.", start)
        metadata: Dict[str, Any] = {"description": description}
        summary = description
        if missing:
            unique = "".join(dict.fromkeys(missing))
            metadata["unencoded"] = unique
            summary += f" — caractère(s) sans équivalent, omis : {unique}"
        result = self._make_result(
            text_output=output,
            confidence=1.0,
            parameters={"mode": "encode", "variant": "pseudo_dna" if variant == "pseudo_dna" else "codons"},
            metadata=metadata,
        )
        return self._ok_response([result], summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return GeneticCodePlugin().execute(inputs)
