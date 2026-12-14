"""Plugin Enigma : chiffrement, déchiffrement et recherche des réglages inconnus.

13 modèles (Enigma I, M3, M4, Norenigma, Sondermaschine, D/K, Swiss-K,
Reichsbahn, Tirpitz, Zählwerk, Abwehr G-111/G-312/G-260), double pas,
bagues, tableau de connexions, réflecteur réglable ou personnalisé (UKW D),
procédures de clé de message (indicateur doublé d'avant 1940, indicateur
simple, indicateur d'en-tête).

Un « ? » dans un réglage (rotors, réflecteur, bagues, positions) lance la
recherche : tous les réglages compatibles sont essayés et classés par
vraisemblance linguistique ; un mot connu (crib) l'accélère et la fiabilise.
Le moteur est dans ``enigma_engine.py``.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase, parse_bool
except ImportError:  # exécution hors backend (tests directs)
    import sys as _sys
    import pathlib as _pathlib

    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase, parse_bool

try:
    from .enigma_engine import (  # type: ignore[import-not-found]
        EnigmaKey, EnigmaMachine, ModelSpec, SearchSpec, SearchTooLarge, doubled_message_key,
        format_letters, get_model, group_letters, ints_to_letters, letters_to_ints, military_preparation,
        normalize_letters, parse_letter_values, parse_plugboard, parse_reflector_wiring, parse_rotor_order, search,
    )
except ImportError:
    from enigma_engine import (  # type: ignore[no-redef]
        EnigmaKey, EnigmaMachine, ModelSpec, SearchSpec, SearchTooLarge, doubled_message_key,
        format_letters, get_model, group_letters, ints_to_letters, letters_to_ints, military_preparation,
        normalize_letters, parse_letter_values, parse_plugboard, parse_reflector_wiring, parse_rotor_order, search,
    )


DEFAULT_ROTORS = {"M4": "Beta I II III", "G111": "I II V"}
AUTO_LANGUAGES = ("fr", "en", "de")
DEFAULT_SEARCH_SECONDS = 40.0
MAX_SEARCH_SECONDS = 55.0  # le gestionnaire coupe les plugins à 60 s par défaut
SHORT_TEXT = 30  # en dessous, une recherche trouve souvent de faux clairs plausibles


class EnigmaPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "enigma"
        self.version = "1.0.0"

    # ------------------------------------------------------------------
    # Lecture des réglages
    # ------------------------------------------------------------------
    @staticmethod
    def _values(raw: Any, model: ModelSpec, what: str) -> List[Optional[int]]:
        """Bagues ou positions ; pour le M4, 3 valeurs suffisent (rotor grec en A)."""
        count = model.slot_count
        try:
            return parse_letter_values(raw, count, what)
        except ValueError:
            if not model.greek:
                raise
            try:
                return [0] + parse_letter_values(raw, 3, what)
            except ValueError:
                pass
            raise

    @staticmethod
    def _reflectors(model: ModelSpec, raw: Any, custom: Any) -> Tuple[List[str], str]:
        """Réflecteur(s) à utiliser et câblage personnalisé éventuel."""
        choice = str(raw or "auto").strip().upper().replace(" ", "_").replace("-", "_")
        choice = choice.removeprefix("UKW_")
        names = [r.name for r in model.reflectors]
        if choice in {"", "AUTO", "DEFAULT"}:
            return (["B"] if "B" in names else names[:1]), ""
        if choice == "?":
            if model.custom_reflector and str(custom or "").strip():
                return names + ["CUSTOM"], parse_reflector_wiring(custom)
            return names, ""
        if choice in {"CUSTOM", "D", "UKW_D"}:
            if not model.custom_reflector:
                raise ValueError(f"{model.label} n'accepte pas de réflecteur personnalisé (UKW D : Enigma I et M3).")
            return ["CUSTOM"], parse_reflector_wiring(custom)
        if model.greek:
            choice = choice.removesuffix("_THIN").removesuffix("_MINCE")
        elif choice.endswith(("_THIN", "_MINCE")):
            raise ValueError(f"Les réflecteurs minces sont propres au M4, pas à {model.label}.")
        if choice in names:
            return [choice], ""
        if len(names) == 1:
            raise ValueError(f"{model.label} n'a qu'un réflecteur : choisissez « auto ».")
        raise ValueError(f"Réflecteur « {raw} » absent de {model.label} (choix : {', '.join(names)}).")

    def _read(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        model = get_model(inputs.get("model") or "I")
        rotors_raw = str(inputs.get("rotors") or "").strip() or DEFAULT_ROTORS.get(model.key, "I II III")
        rotors = parse_rotor_order(rotors_raw, model)
        rings = self._values(inputs.get("rings"), model, "Bagues (Ringstellung)")
        positions = self._values(inputs.get("positions"), model, "Positions (Grundstellung)")
        reflectors, wiring = self._reflectors(model, inputs.get("reflector"), inputs.get("custom_reflector"))
        reflector_position: Optional[int] = 0
        if model.reflector_settable:
            reflector_position = parse_letter_values(inputs.get("reflector_position") or "A", 1, "Position du réflecteur")[0]
        plug_raw = str(inputs.get("plugboard") or "").strip()
        if plug_raw and not model.plugboard:
            raise ValueError(f"{model.label} n'a pas de tableau de connexions : laissez le champ vide.")
        plugboard = tuple(parse_plugboard(plug_raw))
        return {
            "spec": SearchSpec(model, rotors, rings, positions, reflectors, wiring, reflector_position, plugboard),
            "model": model,
        }

    @staticmethod
    def _key(spec: SearchSpec) -> EnigmaKey:
        return EnigmaKey(
            spec.model, tuple(spec.rotors), tuple(spec.rings), tuple(spec.positions), spec.reflectors[0],
            spec.reflector_wiring, spec.reflector_position or 0, spec.plugboard,
        )

    @staticmethod
    def _languages(raw: Any) -> List[str]:
        try:
            from gc_backend.plugins.scoring.language_model import available_languages
        except ImportError:  # pragma: no cover
            return list(AUTO_LANGUAGES)
        available = list(available_languages())
        choice = str(raw or "auto").lower()
        if choice == "auto":
            return [lang for lang in AUTO_LANGUAGES if lang in available] or available[:1]
        if choice == "all":
            return available
        if choice not in available:
            raise ValueError(f"Langue « {choice} » non disponible (choix : auto, all, {', '.join(available)}).")
        return [choice]

    # ------------------------------------------------------------------
    # Texte
    # ------------------------------------------------------------------
    @staticmethod
    def _layout(text: str) -> List[Tuple[bool, str]]:
        """Découpe le texte : (True, lettres A-Z) ou (False, caractère hors alphabet)."""
        parts: List[Tuple[bool, str]] = []
        for ch in text:
            letters = normalize_letters(ch)
            parts.append((True, letters) if letters else (False, ch))
        return parts

    @staticmethod
    def _render(layout: List[Tuple[bool, str]], letters: str) -> str:
        out, index = [], 0
        for is_letter, value in layout:
            if is_letter:
                out.append(letters[index:index + len(value)])
                index += len(value)
            else:
                out.append(value)
        out.append(letters[index:])
        return "".join(out)

    @staticmethod
    def _format(letters: str, fmt: str, model: ModelSpec, encoding: bool) -> str:
        fmt = (fmt or "auto").lower()
        if fmt == "auto":
            fmt = "groups" if encoding else "raw"
        if fmt == "groups":
            return group_letters(letters, model.group_size)
        if fmt == "x_space":
            return re.sub(r"\s+", " ", letters.replace("X", " ")).strip()
        return letters

    def _result(self, position: int, text: str, confidence: float, key: EnigmaKey,
                extra_params: Optional[Dict[str, Any]] = None, metadata: Optional[Dict[str, Any]] = None,
                mode: str = "decode") -> Dict[str, Any]:
        params: Dict[str, Any] = {"mode": mode, **key.as_parameters()}
        params.update(extra_params or {})
        meta: Dict[str, Any] = {"settings": key.describe()}
        meta.update(metadata or {})
        return self._make_result(text, confidence, params, meta, result_id=f"result_{position}")

    # ------------------------------------------------------------------
    # Chiffrement
    # ------------------------------------------------------------------
    def _encode(self, inputs: Dict[str, Any], spec: SearchSpec, start: float) -> Dict[str, Any]:
        if spec.has_unknowns():
            return self._error_response("Pour chiffrer, tous les réglages doivent être connus (pas de « ? »).", start)
        model = spec.model
        key = self._key(spec)
        text = str(inputs.get("text") or "")
        prepare = str(inputs.get("prepare") or "letters").lower()
        keep_other = parse_bool(inputs.get("keep_other_chars", False))
        if prepare == "military":
            text = military_preparation(text)
            keep_other = False
        letters = letters_to_ints(normalize_letters(text))
        if not letters:
            return self._error_response("Aucune lettre à chiffrer.", start)

        indicator_mode = str(inputs.get("indicator") or "none").lower()
        message_key_raw = str(inputs.get("message_key") or "").strip()
        prefix: List[int] = []
        meta: Dict[str, Any] = {}
        extra: Dict[str, Any] = {}
        body_key = key
        if message_key_raw:
            message_key = parse_letter_values(message_key_raw, model.slot_count, "Clé de message", allow_unknown=False)
            doubled = indicator_mode == "doubled"
            indicator = EnigmaMachine(key).process(list(message_key) * (2 if doubled else 1))
            body_key = key.with_positions(message_key)
            extra["message_key"] = format_letters(message_key)
            extra["indicator"] = ints_to_letters(indicator)
            if indicator_mode in {"doubled", "single"}:
                prefix = indicator
                meta["indicator_note"] = (
                    f"Les {len(indicator)} premières lettres sont la clé de message {'doublée ' if doubled else ''}"
                    f"chiffrée à la position de départ {format_letters(key.positions)}."
                )
            else:
                meta["indicator_note"] = (
                    f"À transmettre en en-tête : position de départ {format_letters(key.positions)} et indicateur "
                    f"{ints_to_letters(indicator)} (clé de message {format_letters(message_key)} chiffrée)."
                )
        machine = EnigmaMachine(body_key)
        body = machine.process(letters)
        meta["final_positions"] = format_letters(machine.positions)
        cipher = ints_to_letters(prefix + body)
        if keep_other and not prefix:
            output = self._render(self._layout(text), cipher)
        else:
            output = self._format(cipher, str(inputs.get("output_format") or "auto"), model, encoding=True)
        result = self._result(1, output, 1.0, key, extra, meta, mode="encode")
        summary = f"Chiffré avec {key.describe()}"
        if "indicator" in extra:
            summary += f" — indicateur {extra['indicator']}"
        return self._ok_response([result], summary, start)

    # ------------------------------------------------------------------
    # Déchiffrement (réglages connus)
    # ------------------------------------------------------------------
    def _decode(self, inputs: Dict[str, Any], spec: SearchSpec, start: float) -> Dict[str, Any]:
        model = spec.model
        key = self._key(spec)
        text = str(inputs.get("text") or "")
        letters = letters_to_ints(normalize_letters(text))
        if not letters:
            return self._error_response("Aucune lettre à déchiffrer.", start)
        context = inputs.get("context") or {}
        fmt = str(inputs.get("output_format") or "auto")
        keep_other = parse_bool(inputs.get("keep_other_chars", False))
        indicator_mode = str(inputs.get("indicator") or "auto").lower()
        header = normalize_letters(str(inputs.get("indicator_letters") or ""))
        n = model.slot_count
        layout = self._layout(text)
        results: List[Dict[str, Any]] = []
        notes: List[str] = []

        def emit(plain: List[int], used_key: EnigmaKey, extra: Dict[str, Any], meta: Dict[str, Any],
                 offset: int = 0) -> None:
            letters_out = ints_to_letters(plain)
            if keep_other and offset == 0:
                shown = self._render(layout, letters_out)
            elif keep_other:
                shown = self._render(self._layout(self._skip_letters(text, offset)), letters_out)
            else:
                shown = self._format(letters_out, fmt, model, encoding=False)
            if "X" in letters_out:
                meta.setdefault("readable", self._format(letters_out, "x_space", model, encoding=False))
            confidence = self._score_full(letters_out, context=context, default=0.5)
            results.append(self._result(len(results) + 1, shown, confidence, used_key, extra, meta))

        def message_key_from(indicator: List[int], label: str) -> Optional[Tuple[int, ...]]:
            decoded = EnigmaMachine(key).process(indicator)
            if len(indicator) == 2 * n:
                found = doubled_message_key(decoded, n)
                if found is None:
                    notes.append(
                        f"{label} {ints_to_letters(indicator)} déchiffré en {ints_to_letters(decoded)} : "
                        "ce n'est pas une clé doublée, la première moitié est utilisée."
                    )
                    return tuple(decoded[:n])
                return found
            return tuple(decoded[:n])

        if header:
            if len(header) not in {n, 2 * n}:
                return self._error_response(
                    f"Indicateur d'en-tête : {n} lettres (ou {2 * n} si doublé) attendues, {len(header)} reçues.", start
                )
            mk = message_key_from(letters_to_ints(header), "Indicateur")
            body_key = key.with_positions(mk)
            machine = EnigmaMachine(body_key)
            plain = machine.process(letters)
            emit(plain, body_key, {"message_key": format_letters(mk), "indicator": header,
                                   "ground_setting": format_letters(key.positions)},
                 {"final_positions": format_letters(machine.positions),
                  "indicator_note": f"Indicateur {header} déchiffré à {format_letters(key.positions)} : "
                                    f"clé de message {format_letters(mk)}."})
        elif indicator_mode in {"doubled", "single"}:
            size = 2 * n if indicator_mode == "doubled" else n
            if len(letters) <= size:
                return self._error_response("Texte trop court pour contenir un indicateur et un message.", start)
            mk = message_key_from(letters[:size], "Indicateur")
            body_key = key.with_positions(mk)
            machine = EnigmaMachine(body_key)
            plain = machine.process(letters[size:])
            emit(plain, body_key, {"message_key": format_letters(mk), "indicator": ints_to_letters(letters[:size]),
                                   "ground_setting": format_letters(key.positions)},
                 {"final_positions": format_letters(machine.positions),
                  "indicator_note": f"Clé de message {format_letters(mk)} lue dans les {size} premières lettres."},
                 offset=size)
        else:
            machine = EnigmaMachine(key)
            plain = machine.process(letters)
            raw_meta = {"final_positions": format_letters(machine.positions)}
            mk = doubled_message_key(plain, n) if indicator_mode == "auto" and len(letters) > 2 * n + 3 else None
            if mk is not None:
                body_key = key.with_positions(mk)
                body_machine = EnigmaMachine(body_key)
                body = body_machine.process(letters[2 * n:])
                emit(body, body_key, {"message_key": format_letters(mk), "indicator": ints_to_letters(letters[:2 * n]),
                                      "ground_setting": format_letters(key.positions)},
                     {"final_positions": format_letters(body_machine.positions),
                      "indicator_note": f"Le texte commence par la clé de message doublée "
                                        f"{ints_to_letters(plain[:2 * n])} : le reste est déchiffré à "
                                        f"{format_letters(mk)} (procédure 1930-1940)."},
                     offset=2 * n)
                results[0]["confidence"] = max(results[0]["confidence"], 0.9)
            emit(plain, key, {}, raw_meta)

        summary = f"Déchiffré avec {results[0]['metadata']['settings']}"
        if "message_key" in results[0]["parameters"]:
            summary += f" — clé de message {results[0]['parameters']['message_key']}"
        response = self._ok_response(results, summary, start)
        if notes:
            for result in results:
                result["metadata"]["notes"] = notes
        return response

    @staticmethod
    def _skip_letters(text: str, count: int) -> str:
        """Retire du texte ses ``count`` premières lettres (l'indicateur)."""
        consumed = 0
        for position, ch in enumerate(text):
            if consumed >= count:
                return text[position:].lstrip()
            consumed += len(normalize_letters(ch))
        return ""

    # ------------------------------------------------------------------
    # Recherche
    # ------------------------------------------------------------------
    def _search(self, inputs: Dict[str, Any], spec: SearchSpec, start: float) -> Dict[str, Any]:
        model = spec.model
        letters = letters_to_ints(normalize_letters(str(inputs.get("text") or "")))
        if len(letters) < 8:
            return self._error_response("Texte trop court pour chercher les réglages (8 lettres au moins).", start)
        n = model.slot_count
        indicator_mode = str(inputs.get("indicator") or "auto").lower()
        header = normalize_letters(str(inputs.get("indicator_letters") or ""))
        notes: List[str] = []
        body = letters
        doubled = {"doubled": "only", "auto": "try"}.get(indicator_mode, "no")
        if header or indicator_mode == "single":
            # Le message ne dépend que de la clé de message : on la cherche
            # directement comme position de départ du corps du texte.
            doubled = "no"
            if indicator_mode == "single" and not header:
                body = letters[n:]
            if not any(v is None for v in spec.positions):
                return self._error_response(
                    "Indicateur simple ou d'en-tête : la clé de message est inconnue, mettez « ? » dans les "
                    "positions pour la chercher directement.", start
                )
            notes.append(
                "Indicateur simple : le message ne dépend que de la clé de message, cherchée directement "
                "(les positions trouvées sont cette clé ; l'indicateur est ignoré)."
            )

        crib_words = [w for w in re.split(r"[,;]+", str(inputs.get("crib") or "")) if normalize_letters(w)]
        crib_map: Optional[Dict[int, int]] = None
        crib_pos_raw = inputs.get("crib_position")
        if crib_words and crib_pos_raw not in (None, "", 0, "0") and doubled != "only":
            try:
                crib_start = int(crib_pos_raw) - 1
            except (TypeError, ValueError):
                return self._error_response("Position du mot connu : un nombre à partir de 1.", start)
            word = normalize_letters(crib_words[0])
            if crib_start < 0 or crib_start + len(word) > len(body):
                return self._error_response("Le mot connu dépasse la fin du texte à cette position.", start)
            clash = [i for i, ch in enumerate(word) if body[crib_start + i] == ord(ch) - 65]
            if clash:
                i = clash[0]
                return self._error_response(
                    f"Le mot connu ne peut pas commencer à la lettre {crib_start + 1} : Enigma ne chiffre jamais une "
                    f"lettre par elle-même, or « {word[i]} » tomberait sur « {word[i]} ».", start
                )
            crib_map = {crib_start + i: ord(ch) - 65 for i, ch in enumerate(word)}
        try:
            languages = self._languages(inputs.get("language"))
            budget = float(inputs.get("max_search_seconds") or DEFAULT_SEARCH_SECONDS)
        except (TypeError, ValueError) as exc:
            return self._error_response(str(exc), start)
        budget = max(5.0, min(MAX_SEARCH_SECONDS, budget))
        try:
            max_results = max(1, min(50, int(inputs.get("max_results") or 10)))
        except (TypeError, ValueError):
            max_results = 10
        try:
            report = search(
                body, spec, languages, crib=crib_map, crib_words=crib_words, doubled_indicator=doubled,
                max_results=max_results, budget_seconds=budget,
            )
        except SearchTooLarge as exc:
            return self._error_response(str(exc), start)
        except ValueError as exc:
            return self._error_response(str(exc), start)
        notes = notes + report.notes
        if len(body) < SHORT_TEXT:
            notes.append(
                f"Texte court ({len(body)} lettres) : plusieurs réglages peuvent donner un faux clair plausible."
            )

        context = inputs.get("context") or {}
        fmt = str(inputs.get("output_format") or "auto")
        results: List[Dict[str, Any]] = []
        search_meta = {
            "searched": spec.unknowns(),
            "evaluated": report.evaluated,
            "total": report.total,
            "complete": report.complete,
            "seconds": round(report.elapsed, 1),
            "languages": languages,
        }
        try:
            from gc_backend.plugins.scoring.language_model import fitness_from_logp
        except ImportError:  # pragma: no cover
            def fitness_from_logp(value: float) -> float:
                return max(0.0, min(1.0, (value + 5.4) / 1.2))
        for candidate in report.candidates[:max_results]:
            letters_out = candidate.text
            extra: Dict[str, Any] = {}
            meta: Dict[str, Any] = {"search": search_meta, "quadgram_fitness": round(fitness_from_logp(candidate.score), 3)}
            if candidate.message_key is not None:
                extra.update({
                    "message_key": format_letters(candidate.message_key),
                    "indicator": ints_to_letters(letters[:2 * n]),
                    "ground_setting": format_letters(candidate.key.positions),
                })
                meta["indicator_note"] = (
                    f"Position de départ {format_letters(candidate.key.positions)} : les {2 * n} premières lettres "
                    f"donnent {candidate.indicator}, clé de message {format_letters(candidate.message_key)}."
                )
            if crib_words:
                meta["crib_found"] = candidate.crib_found
            if "X" in letters_out:
                meta["readable"] = self._format(letters_out, "x_space", model, encoding=False)
            if notes:
                meta["notes"] = notes
            confidence = self._score_full(letters_out, context=context, default=fitness_from_logp(candidate.score))
            if candidate.crib_found or crib_map:
                confidence = max(confidence, min(0.95, confidence + 0.15))
            results.append(self._result(len(results) + 1, self._format(letters_out, fmt, model, encoding=False),
                                        confidence, candidate.key, extra, meta))
        if not results:
            return self._error_response("Aucun réglage ne correspond (vérifiez le mot connu et sa position).", start)
        best = results[0]
        summary = f"Réglage le plus probable : {best['metadata']['settings']}"
        if "message_key" in best["parameters"]:
            summary += f" — clé de message {best['parameters']['message_key']}"
        if not report.complete:
            summary += " (recherche incomplète)"
        return self._ok_response(results, summary, start)

    # ------------------------------------------------------------------
    # Point d'entrée
    # ------------------------------------------------------------------
    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = inputs.get("text")
        if not isinstance(text, str) or not text.strip():
            return self._error_response("Aucun texte fourni.", start)
        mode = str(inputs.get("mode") or "decode").lower()
        try:
            spec = self._read(inputs)["spec"]
            if mode == "encode":
                return self._encode(inputs, spec, start)
            if mode not in {"decode", "detect", "bruteforce", "crack"}:
                return self._error_response(f"Mode « {mode} » non pris en charge (decode ou encode).", start)
            if spec.has_unknowns():
                return self._search(inputs, spec, start)
            return self._decode(inputs, spec, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return EnigmaPlugin().execute(inputs)
