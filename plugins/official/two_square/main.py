"""Chiffre Two-square (Delastelle, « double Playfair ») : deux carrés 5×5 à
clé, l'un au-dessus de l'autre (vertical) ou côte à côte (horizontal).

Chiffrer une paire (a, b) : a dans le 1er carré (haut ou gauche), b dans le
2e ; les lettres chiffrées sont les deux autres coins du rectangle, la 1re
dans le 1er carré (vertical : ligne de a, colonne de b ; horizontal : ligne de
b, colonne de a), la 2e dans le 2e carré. Cas particuliers (Wikipédia) :

- vertical, même colonne : la paire reste inchangée (« transparence ») ;
- horizontal, même ligne : la paire est inversée (option : inchangée).

L'inversion de l'horizontal rend le chiffre ambigu : une paire inversée peut
ressembler au chiffré d'une autre paire (environ une paire sur cinq). Le
déchiffrement propose alors deux lectures des paires ambiguës, classées par
vraisemblance.

Référence (Wikipédia, vertical, Q supprimé) : clés EXAMPLE et KEYWORD,
« help me obi wan kenobi » -> « HEDLXWSDJYANHOTKDG ».
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.digraph_text import DigraphText
    from gc_backend.plugins.code_solving.polybius_square import ALPHABET_MODES, KeyedSquare, normalize_letter
    from gc_backend.plugins.scoring.language_model import language_model
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving.digraph_text import DigraphText
    from gc_backend.plugins.code_solving.polybius_square import ALPHABET_MODES, KeyedSquare, normalize_letter
    from gc_backend.plugins.scoring.language_model import language_model


ARRANGEMENTS = ("vertical", "horizontal")
SAME_ROW_RULES = ("reverse", "keep")


class TwoSquare:
    def __init__(self, key1: str, key2: str, mode: str, arrangement: str, same_row: str = "reverse") -> None:
        if arrangement not in ARRANGEMENTS:
            raise ValueError(f"Disposition inconnue : {arrangement} (vertical ou horizontal)")
        if same_row not in SAME_ROW_RULES:
            raise ValueError(f"Règle inconnue pour la même ligne : {same_row} (reverse ou keep)")
        self.first = KeyedSquare(key1, mode)
        self.second = KeyedSquare(key2, mode)
        self.arrangement = arrangement
        self.same_row = same_row
        # Deux tables inverses : en cas d'ambiguïté, l'une préfère la lecture « rectangle »,
        # l'autre la lecture « paire inversée ». Elles sont identiques sans ambiguïté.
        self.inverse_rectangle: Dict[Tuple[str, str], Tuple[str, str]] = {}
        self.inverse_swapped: Dict[Tuple[str, str], Tuple[str, str]] = {}
        self.ambiguous_pairs = set()
        for a in self.first.letters:
            for b in self.second.letters:
                encrypted = self.encrypt_pair(a, b)
                swapped = self._is_swapped_case(a, b)
                for table, wins in ((self.inverse_rectangle, not swapped), (self.inverse_swapped, swapped)):
                    if encrypted not in table or wins:
                        if encrypted in table and table[encrypted] != (a, b):
                            self.ambiguous_pairs.add(encrypted)
                        table[encrypted] = (a, b)

    def _is_swapped_case(self, a: str, b: str) -> bool:
        return (
            self.arrangement == "horizontal"
            and self.same_row == "reverse"
            and self.first.position[a][0] == self.second.position[b][0]
        )

    def encrypt_pair(self, a: str, b: str) -> Tuple[str, str]:
        ra, ca = self.first.position[a]
        rb, cb = self.second.position[b]
        if self.arrangement == "vertical":
            if ca == cb:
                return a, b  # même colonne : transparence
            return self.first.at(ra, cb), self.second.at(rb, ca)
        if ra == rb:
            return (b, a) if self.same_row == "reverse" else (a, b)  # même ligne
        return self.first.at(rb, ca), self.second.at(ra, cb)

    def decrypt_pair(self, x: str, y: str, prefer_swapped: bool = False) -> Tuple[str, str]:
        table = self.inverse_swapped if prefer_swapped else self.inverse_rectangle
        return table.get((x, y), (x, y))

    def readings(self, x: str, y: str) -> List[Tuple[str, str]]:
        """Lectures possibles d'une paire chiffrée (deux si elle est ambiguë)."""
        first = self.decrypt_pair(x, y)
        second = self.decrypt_pair(x, y, prefer_swapped=True)
        return [first] if first == second else [first, second]


def choose_readings(cipher: "TwoSquare", letters: List[str], languages: Sequence[str]) -> Dict[int, Tuple[str, str]]:
    """Lecture la plus vraisemblable de chaque paire ambiguë (indice de paire -> lecture).

    Programmation dynamique sur les couples de lettres du modèle de langue :
    couple interne de chaque paire, et couple qui enjambe deux paires voisines.
    """
    pairs = [cipher.readings(letters[i], letters[i + 1]) for i in range(0, len(letters) - 1, 2)]
    if all(len(options) == 1 for options in pairs):
        return {}
    best_choice: Dict[int, Tuple[str, str]] = {}
    best_total = None
    for lang in languages:
        model = language_model(lang)
        if model is None:
            continue
        bigram = model.bigram_log
        score = lambda a, b: bigram[(ord(a) - 65) * 26 + ord(b) - 65]  # noqa: E731
        # states[k] = (score cumulé, chemin) pour la lecture k de la paire courante
        states = [(score(*option), [option]) for option in pairs[0]]
        for options in pairs[1:]:
            new_states = []
            for option in options:
                inner = score(*option)
                total, path = max(
                    ((prev_total + score(prev_path[-1][1], option[0]) + inner, prev_path) for prev_total, prev_path in states),
                    key=lambda item: item[0],
                )
                new_states.append((total, path + [option]))
            states = new_states
        total, path = max(states, key=lambda item: item[0])
        # Affinage sur les quadrigrammes : chaque paire ambiguë est rejugée avec ses deux
        # lectures, sur le texte entier, jusqu'à stabilité.
        path = list(path)
        to_ints = lambda chosen: [ord(ch) - 65 for pair in chosen for ch in pair]  # noqa: E731
        current = model.quadgram_mean(to_ints(path))
        improved = True
        while improved:
            improved = False
            for index, options in enumerate(pairs):
                if len(options) < 2:
                    continue
                for option in options:
                    if option == path[index]:
                        continue
                    trial = path[:index] + [option] + path[index + 1:]
                    value = model.quadgram_mean(to_ints(trial))
                    if value > current + 1e-12:
                        path, current, improved = trial, value, True
        if best_total is None or current > best_total:
            best_total = current
            best_choice = {index: option for index, option in enumerate(path) if len(pairs[index]) > 1}
    return best_choice


class TwoSquarePlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "two_square"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        if mode not in {"decode", "encode"}:
            return self._error_response(f"Mode '{mode}' non pris en charge.", start)
        key1 = str(inputs.get("key1") or "")
        key2 = str(inputs.get("key2") or "")
        if not key1.strip() or not key2.strip():
            return self._error_response("Indiquez les deux clés (1er et 2e carré).", start)
        alphabet_mode = str(inputs.get("alphabet_mode", "I=J") or "I=J")
        if alphabet_mode not in ALPHABET_MODES:
            return self._error_response(f"Alphabet inconnu : {alphabet_mode}", start)
        arrangement_choice = str(inputs.get("arrangement", "vertical") or "vertical").lower()
        same_row = str(inputs.get("same_row", "reverse") or "reverse").lower()
        filler = normalize_letter(str(inputs.get("filler") or "X")[:1], alphabet_mode) or "X"
        try:
            arrangements = list(ARRANGEMENTS) if arrangement_choice == "auto" and mode == "decode" else [arrangement_choice]
            ciphers = [TwoSquare(key1, key2, alphabet_mode, arrangement, same_row) for arrangement in arrangements]
        except ValueError as exc:
            return self._error_response(str(exc), start)

        source = DigraphText(text, alphabet_mode)
        if not source.letters:
            return self._error_response("Aucune lettre à traiter.", start)
        results = []
        runs = []
        for cipher in ciphers:
            if mode == "encode":
                runs.append((cipher, cipher.encrypt_pair, None))
                continue
            if not cipher.ambiguous_pairs:
                runs.append((cipher, cipher.decrypt_pair, None))
                continue
            # Paires ambiguës : lecture la plus vraisemblable paire par paire, puis les
            # deux lectures « tout rectangle » et « tout inversé » en alternatives.
            letters = source.letters + ([filler] if len(source.letters) % 2 else [])
            choices = choose_readings(cipher, letters, ("fr", "en"))
            counter = iter(range(len(letters) // 2))

            def chosen(x, y, c=cipher, choices=choices, counter=counter):
                index = next(counter)
                return choices.get(index, c.decrypt_pair(x, y))

            runs.append((cipher, chosen, "la plus vraisemblable, paire par paire"))
            runs.append((cipher, cipher.decrypt_pair, "rectangle"))
            runs.append((cipher, lambda x, y, c=cipher: c.decrypt_pair(x, y, prefer_swapped=True), "paire inversée"))
        seen = set()
        for cipher, function, reading in runs:
            output, padding = source.transform(function, filler)
            if output in seen:
                continue
            seen.add(output)
            metadata: Dict[str, Any] = {
                "alphabet_mode": alphabet_mode,
                "arrangement": cipher.arrangement,
                "same_row": cipher.same_row,
                "square_1": cipher.first.rows(),
                "square_2": cipher.second.rows(),
                "padding_added": padding,
            }
            if reading:
                metadata["ambiguous_reading"] = (
                    f"Paires ambiguës lues en priorité comme « {reading} » "
                    f"({len(cipher.ambiguous_pairs)} paires ambiguës possibles avec ces clés)."
                )
            if source.dropped:
                metadata["warning"] = f"{source.dropped} lettre(s) Q retirée(s) : l'alphabet choisi n'a pas de Q."
            confidence = 1.0 if mode == "encode" else self._score_full(output, context=inputs.get("context") or {}, default=0.5)
            results.append(
                self._make_result(
                    output, confidence,
                    {"mode": mode, "key1": key1, "key2": key2, "alphabet_mode": alphabet_mode,
                     "arrangement": cipher.arrangement, "same_row": cipher.same_row},
                    metadata, result_id=f"result_{len(results) + 1}",
                )
            )
        results.sort(key=lambda r: r["confidence"], reverse=True)
        return self._ok_response(results, "Chiffrement Two-square" if mode == "encode" else "Déchiffrement Two-square", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TwoSquarePlugin().execute(inputs)
