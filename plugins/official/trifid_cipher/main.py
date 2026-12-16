"""Chiffre trifide (Félix Delastelle, 1902) : un alphabet de 27 symboles
rangé dans un cube 3×3×3 ; chaque symbole a trois coordonnées (couche, ligne,
colonne, de 1 à 3).

Chiffrer un groupe de N symboles (la période) : écrire verticalement sous
chaque symbole ses trois chiffres, relire les trois lignes à la suite,
regrouper les chiffres par trois et remplacer chaque triplet par son symbole.
Le dernier groupe peut être plus court.

Référence (Wikipédia) : clé FELIX MARIE DELASTELLE, alphabet
``FELIXMARDSTBCGHJKNOPQUVWYZ+``, période 5 :
« aide-toi, le ciel t'aidera » -> « FMJFV OISSU FTFPU FEQQC ».

Le 27e symbole est ``+`` (Wikipédia) par défaut ; dCode utilise ``_``. Les
caractères hors alphabet (espaces, ponctuation) restent en place et ne
comptent pas dans les groupes ; option : coder les espaces avec le 27e
symbole, comme dCode.

Sans période : toutes les périodes de 2 à 20 sont essayées. Sans clé : les
mots courants (français + anglais) sont essayés comme clé, sur les périodes 5
et 7 (ou la période indiquée).
"""

from __future__ import annotations

import string
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import dictionary_keys, resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool, remove_diacritics
    from gc_backend.plugins.code_solving.periodic_cracker import dictionary_keys, resolve_languages
    from gc_backend.plugins.scoring.language_model import fitness_from_logp, language_model


DEFAULT_PERIOD = 5
MAX_PERIOD = 50
PERIOD_SEARCH = range(2, 21)
DICTIONARY_PERIODS = (5, 7)
SCAN_LETTERS = 60
SHORTLIST = 30
DICTIONARY_BUDGET_SECONDS = 20.0
MAX_RESULTS = 10


def keyed_alphabet(key: str, extra: str) -> str:
    """Clé (sans doublon, lettres et 27e symbole) puis le reste de A-Z et le 27e symbole."""
    base = string.ascii_uppercase + extra
    seen: List[str] = []
    for ch in remove_diacritics(key).upper():
        if ch in base and ch not in seen:
            seen.append(ch)
    return "".join(seen) + "".join(ch for ch in base if ch not in seen)


class Trifid:
    def __init__(self, alphabet: str) -> None:
        if len(alphabet) != 27 or len(set(alphabet)) != 27:
            raise ValueError("L'alphabet du trifide doit compter 27 symboles distincts.")
        self.alphabet = alphabet
        self.coords = {ch: (i // 9, (i // 3) % 3, i % 3) for i, ch in enumerate(alphabet)}

    def _symbol(self, a: int, b: int, c: int) -> str:
        return self.alphabet[a * 9 + b * 3 + c]

    def encrypt(self, symbols: Sequence[str], period: int) -> List[str]:
        out: List[str] = []
        for start in range(0, len(symbols), period):
            group = [self.coords[ch] for ch in symbols[start:start + period]]
            digits = [coord[k] for k in range(3) for coord in group]  # lignes : couches, lignes, colonnes
            out.extend(self._symbol(*digits[i:i + 3]) for i in range(0, len(digits), 3))
        return out

    def decrypt(self, symbols: Sequence[str], period: int) -> List[str]:
        out: List[str] = []
        for start in range(0, len(symbols), period):
            group = symbols[start:start + period]
            length = len(group)
            digits = [d for ch in group for d in self.coords[ch]]
            out.extend(self._symbol(digits[i], digits[length + i], digits[2 * length + i]) for i in range(length))
        return out

    def decrypt_indices(self, symbols: Sequence[str], period: int) -> List[int]:
        """Comme ``decrypt`` mais en indices 0-25 (27e symbole -> -1), pour la notation."""
        letters = []
        for ch in self.decrypt(symbols, period):
            letters.append(ord(ch) - 65 if "A" <= ch <= "Z" else -1)
        return letters


class _Text:
    """Symboles de l'alphabet du texte, leur position et leur casse."""

    def __init__(self, text: str, alphabet: str, encode_spaces: bool) -> None:
        self.source = remove_diacritics(text)
        extra = alphabet[-1] if alphabet[-1] not in string.ascii_uppercase else None
        self.symbols: List[str] = []
        self.slots: List[Tuple[int, bool]] = []
        # Le 27e symbole (« + ») n'a pas de casse : à sa place, la lettre déchiffrée
        # prend la casse majoritaire du texte.
        letters = [ch for ch in self.source if ch.isalpha()]
        mostly_lower = sum(ch.islower() for ch in letters) * 2 > len(letters)
        for position, ch in enumerate(self.source):
            upper = ch.upper()
            if len(upper) == 1 and upper in alphabet:
                self.symbols.append(upper)
                self.slots.append((position, ch.islower() if ch.isalpha() else mostly_lower))
            elif encode_spaces and ch == " " and extra:
                self.symbols.append(extra)
                self.slots.append((position, mostly_lower))

    def render(self, symbols: Sequence[str]) -> str:
        chars = list(self.source)
        for (position, lower), symbol in zip(self.slots, symbols):
            chars[position] = symbol.lower() if lower else symbol
        return "".join(chars)


def _letters_score(model, letters: List[int]) -> float:
    return model.quadgram_mean([v for v in letters if v >= 0])


class TrifidCipherPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "trifid_cipher"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        extra = str(inputs.get("extra_symbol") or "+")[:1]
        if extra.upper() in string.ascii_uppercase:
            return self._error_response("Le 27e symbole ne peut pas être une lettre.", start)
        raw_key = str(inputs.get("key") or "")
        raw_alphabet = str(inputs.get("alphabet") or "").strip().upper()
        encode_spaces = parse_bool(inputs.get("encode_spaces", False), default=False)
        try:
            period = self._period(inputs.get("period"))
            if mode == "encode":
                period = period or DEFAULT_PERIOD
                trifid = Trifid(raw_alphabet or keyed_alphabet(raw_key, extra))
                source = _Text(text, trifid.alphabet, encode_spaces)
                output = source.render(trifid.encrypt(source.symbols, period))
                result = self._make_result(output, 1.0, {"mode": "encode", "key": raw_key, "period": period}, self._meta(trifid))
                return self._ok_response([result], "Chiffrement trifide", start)
            if mode not in {"decode", "detect"}:
                raise ValueError(f"Mode '{mode}' non pris en charge.")
            if raw_key.strip() or raw_alphabet:
                trifid = Trifid(raw_alphabet or keyed_alphabet(raw_key, extra))
                return self._decode_with_key(text, trifid, raw_key, period, encode_spaces, inputs, mode, start)
            return self._dictionary_attack(text, extra, period, encode_spaces, inputs, mode, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    @staticmethod
    def _period(raw: Any) -> Optional[int]:
        """Période saisie, ou None si elle est inconnue (vide, « auto » ou 0)."""
        if raw is None or str(raw).strip().lower() in ("", "0", "auto"):
            return None
        try:
            period = int(str(raw).strip())
        except ValueError:
            raise ValueError("Période : un nombre (souvent 5 ou 7) ou « auto »") from None
        if not 1 <= period <= MAX_PERIOD:
            raise ValueError(f"Période entre 1 et {MAX_PERIOD}")
        return period

    @staticmethod
    def _meta(trifid: Trifid) -> Dict[str, Any]:
        layers = [trifid.alphabet[i:i + 9] for i in range(0, 27, 9)]
        return {"alphabet": trifid.alphabet, "layers": [[layer[r * 3:r * 3 + 3] for r in range(3)] for layer in layers]}

    def _decode_with_key(self, text, trifid, raw_key, period, encode_spaces, inputs, mode, start):
        source = _Text(text, trifid.alphabet, encode_spaces)
        if not source.symbols:
            raise ValueError("Aucun symbole de l'alphabet dans le texte.")
        periods = [period] if period is not None else list(PERIOD_SEARCH)
        context = inputs.get("context") or {}
        results = []
        for candidate in periods:
            output = source.render(trifid.decrypt(source.symbols, candidate))
            if encode_spaces and trifid.alphabet[-1] not in string.ascii_uppercase:
                output = output.replace(trifid.alphabet[-1], " ")
            confidence = self._score_full(output, context=context, default=0.5)
            results.append(
                self._make_result(output, confidence, {"mode": "decode", "key": raw_key, "period": candidate}, self._meta(trifid))
            )
        results.sort(key=lambda r: r["confidence"], reverse=True)
        results = results[:1] if mode == "detect" else results[:MAX_RESULTS]
        for position, result in enumerate(results, 1):
            result["id"] = f"result_{position}"
        summary = "Déchiffrement trifide" if period is not None else f"Période la plus probable : {results[0]['parameters']['period']}"
        return self._ok_response(results, summary, start)

    def _dictionary_attack(self, text, extra, period, encode_spaces, inputs, mode, start):
        languages = resolve_languages(inputs.get("language"))
        models = [m for m in (language_model(lang) for lang in languages) if m is not None]
        probe = _Text(text, keyed_alphabet("", extra), encode_spaces)
        if len(probe.symbols) < 15:
            raise ValueError("Texte trop court pour essayer des clés du dictionnaire (15 symboles au moins).")
        periods = [period] if period is not None else list(DICTIONARY_PERIODS)
        scan = probe.symbols[:SCAN_LETTERS]
        first = models[0]
        deadline = time.perf_counter() + DICTIONARY_BUDGET_SECONDS
        scored: List[Tuple[float, str, int]] = []
        tried = 0
        for key in dictionary_keys(tuple(languages)):
            if time.perf_counter() > deadline:
                break
            word = "".join(chr(65 + k) for k in key)
            trifid = Trifid(keyed_alphabet(word, extra))
            for candidate in periods:
                tried += 1
                scored.append((_letters_score(first, trifid.decrypt_indices(scan, candidate)), word, candidate))
        complete = time.perf_counter() <= deadline
        scored.sort(reverse=True)
        context = inputs.get("context") or {}
        best: Dict[str, Tuple[float, str, int, str]] = {}
        for _, word, candidate in scored[:SHORTLIST]:
            trifid = Trifid(keyed_alphabet(word, extra))
            source = _Text(text, trifid.alphabet, encode_spaces)
            letters = trifid.decrypt_indices(source.symbols, candidate)
            value = max(_letters_score(model, letters) for model in models)
            output = source.render(trifid.decrypt(source.symbols, candidate))
            if output not in best or value > best[output][0]:
                best[output] = (value, word, candidate, trifid.alphabet)
        ranked = sorted(best.items(), key=lambda item: item[1][0], reverse=True)
        limit = 1 if mode == "detect" else MAX_RESULTS
        results = []
        for position, (output, (value, word, candidate, alphabet)) in enumerate(ranked[:limit], 1):
            metadata = {**self._meta(Trifid(alphabet)), "method": "dictionnaire", "keys_tried": tried, "complete": complete,
                        "quadgram_mean_logp": round(value, 3)}
            results.append(
                self._make_result(
                    output, self._score_full(output, context=context, default=fitness_from_logp(value)),
                    {"mode": "decode", "key": word, "period": candidate}, metadata, result_id=f"result_{position}",
                )
            )
        summary = f"Clé la plus probable (dictionnaire) : {results[0]['parameters']['key']}, période {results[0]['parameters']['period']}"
        if not complete:
            summary += " — essai du dictionnaire interrompu (limite de temps)"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TrifidCipherPlugin().execute(inputs)
