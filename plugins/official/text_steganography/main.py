"""Stéganographie de texte : messages cachés dans des caractères invisibles ou dans les blancs.

Le plugin lit la description HTML brute de la cache (les blancs et les caractères invisibles
y sont intacts) ou un texte collé, essaie toutes les lectures connues et les classe sur la
langue du message obtenu. Un dernier résultat dresse l'inventaire de ce qui a été trouvé
(caractères invisibles par sorte, lignes à blancs de fin, espaces doublés, homoglyphes), utile
quand aucun schéma connu ne donne de texte lisible.

- caractères invisibles : voir ``stego_invisible.py`` (Steganographr, 330k, zwsp-steg,
  zero-width-lib, StegCloak, étiquettes Unicode, sélecteurs de variante, lectures génériques) ;
- SNOW (blancs en fin de ligne, compression et mot de passe ICE) : voir ``stego_snow.py`` ;
- mise en page (espaces doublés, sortes d'espaces, fins de ligne, homoglyphes) : ``stego_layout.py``.

À l'encodage : Steganographr, 330k, étiquettes Unicode, sélecteurs de variante ou SNOW.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import html_source_text
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.plugins.code_solving import html_source_text

try:
    from . import stego_invisible as invisible, stego_layout as layout, stego_snow as snow
except ImportError:
    import stego_invisible as invisible  # type: ignore[no-redef]
    import stego_layout as layout  # type: ignore[no-redef]
    import stego_snow as snow  # type: ignore[no-redef]

MAX_RESULTS = 10
MIN_CONFIDENCE = 0.3
RELATIVE_FLOOR = 0.6
# Un schéma reconnu à sa forme (Steganographr, étiquettes, SNOW sans compression…) suffit ;
# une lecture devinée (mise en page, correspondance essayée, Bacon) doit en plus donner de la
# langue, car les descriptions regorgent de blancs et d'espaces insécables naturels.
STRONG_STRUCTURE = 0.9
WEAK_MIN_LANGUAGE = 0.35
BACON_MIN_LANGUAGE = 0.6
EXPLICIT_MIN_LANGUAGE = 0.15     # méthode choisie par l'utilisateur : on montre davantage
# Inventaire seul : assez de caractères invisibles pour porter un message (les descriptions
# contiennent souvent quelques U+200B laissés par un copier-coller).
INVENTORY_MIN_CHARS = 30
INVENTORY_MIN_MIXED = 8
DECODE_METHODS = ("auto", "invisible", "snow", "spaces", "homoglyphs")
ENCODE_METHODS = ("steganographr", "k330", "unicode_tags", "variation_selectors", "snow")
_INVISIBLE_KINDS = {"unicode_tags", "variation_selectors", "steganographr", "zero_width_lib", "stegcloak",
                    "fixed_radix", "separated_binary", "marked_letters"}
_SPACE_KINDS = {"double_spaces", "space_kinds", "trailing_lines", "trailing_chars", "trailing_counts"}


class TextSteganographyPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "text_steganography"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text:
            return self._error_response("Aucun texte fourni", start)
        mode = str(inputs.get("mode", "decode") or "decode").lower()
        try:
            if mode == "encode":
                return self._encode(text, inputs, start)
            if mode != "decode":
                return self._error_response(f"Mode '{mode}' non pris en charge.", start)
            return self._decode(text, inputs, start)
        except ValueError as exc:
            return self._error_response(str(exc), start)

    # ------------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------------
    def _decode(self, raw: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        method = str(inputs.get("method", "auto") or "auto").lower()
        if method not in DECODE_METHODS:
            raise ValueError(f"Méthode inconnue : {method} ({', '.join(DECODE_METHODS)}).")
        password = str(inputs.get("password", "") or "")
        context = inputs.get("context") if isinstance(inputs.get("context"), dict) else {}
        text = html_source_text(raw)
        lines_text = html_source_text(raw, line_breaks=True)

        inv = invisible.inventory(text)
        found: List[invisible.Candidate] = []
        if method in ("auto", "invisible"):
            _, invisible_found = invisible.candidates(text, password)
            found.extend(invisible_found)
        if method in ("auto", "snow"):
            found.extend(self._snow_candidates(lines_text, password))
        if method in ("auto", "spaces"):
            found.extend(c for c in layout.candidates(lines_text) if c.method in _SPACE_KINDS)
        if method in ("auto", "homoglyphs"):
            found.extend(layout.homoglyph_candidates(text))

        results = self._rank(found, context, explicit=method != "auto")
        report = self._inventory(text, lines_text, inv, force=bool(results) or method != "auto")
        if not results and not report:
            raise ValueError(
                "Aucune stéganographie de texte détectée : ni caractère invisible, ni blancs en fin de "
                "ligne, ni espaces doublés, ni lettres déguisées."
            )
        if report:
            results.append(self._make_result(
                report, 0.05 if results else 0.2, {"mode": "decode", "method": "inventory"},
                {"method": "inventaire", "invisible_chars": len(inv.chars)},
                result_id=f"result_{len(results) + 1}",
            ))
        best = results[0]
        if best["parameters"].get("method") == "inventory":
            summary = "Éléments cachés trouvés, mais aucun schéma connu ne donne de texte lisible"
        else:
            summary = f"Message caché : {best['metadata'].get('scheme', '')}"
        return self._ok_response(results, summary, start)

    def _snow_candidates(self, text: str, password: str) -> List[invisible.Candidate]:
        if not snow.has_snow_marker(text):
            return []
        found: List[invisible.Candidate] = []
        seen = set()
        passwords = [password, ""] if password else [""]
        for pw in passwords:
            for compressed in (False, True):
                for skip_blank in (False, True):
                    try:
                        result = snow.decode(text, pw, compressed, skip_blank)
                    except ValueError:
                        continue
                    if not result or not result.data:
                        continue
                    message, encoding = invisible.bytes_to_text(result.data)
                    if not message or message in seen or invisible.printable_ratio(message) < 0.9:
                        continue
                    seen.add(message)
                    options = []
                    if compressed:
                        options.append("compression")
                    if pw:
                        options.append("mot de passe")
                    label = "SNOW (blancs en fin de ligne" + (", " + ", ".join(options) if options else "") + ")"
                    # Décompressés, les blancs de mise en page donnent toujours des lettres (« sssss ») :
                    # la lecture compressée doit faire ses preuves sur la langue.
                    structure = 0.6 if result.residual > 2 else 0.8 if compressed else 0.9
                    found.append(invisible.Candidate(
                        message.rstrip("\x00"), "snow", label, structure,
                        {"bits": result.bits, "lines": result.lines, "encoding": encoding,
                         "skip_blank_lines": skip_blank},
                    ))
        return found

    def _accept(self, candidate: invisible.Candidate, language: float, explicit: bool) -> bool:
        text = candidate.text.strip()
        if candidate.structure >= STRONG_STRUCTURE:
            # Forme reconnue ; SNOW lit aussi les blancs de mise en page, d'où un minimum.
            return candidate.method != "snow" or (len(text) >= 3 and language >= EXPLICIT_MIN_LANGUAGE)
        if explicit:
            # Lettres déguisées ou marquées : leur présence même est l'indice, pas leur langue.
            return candidate.method in ("homoglyphs", "marked_letters") or language >= EXPLICIT_MIN_LANGUAGE
        if "Bacon" in candidate.label:
            # Les fins de ligne d'un source HTML sont trop bruitées pour du Bacon deviné.
            return (not candidate.method.startswith("trailing") and len(text) >= 4
                    and language >= BACON_MIN_LANGUAGE)
        return language >= WEAK_MIN_LANGUAGE

    def _rank(self, found: List[invisible.Candidate], context: Dict[str, Any],
              explicit: bool = False) -> List[Dict[str, Any]]:
        scored = []
        for candidate in found:
            if candidate.text:
                language = self._score_full(candidate.text, context=context, default=0.5)
                if not self._accept(candidate, language, explicit):
                    continue
                confidence = candidate.structure * (0.55 + 0.45 * language)
            else:
                confidence = candidate.structure * 0.5   # StegCloak chiffré sans mot de passe…
            scored.append((round(min(1.0, confidence), 3), candidate))
        scored.sort(key=lambda item: -item[0])
        best_by_text: Dict[str, Any] = {}
        ordered = []
        for confidence, candidate in scored:
            key = candidate.text or candidate.label
            if key in best_by_text:
                continue
            best_by_text[key] = True
            ordered.append((confidence, candidate))
        if ordered:
            # Les lectures nettement moins bonnes que la meilleure sont du bruit (mauvaise
            # correspondance, SNOW lu avec compression alors qu'il n'y en a pas…).
            top = ordered[0][0]
            floor = min(top, max(MIN_CONFIDENCE, top * RELATIVE_FLOOR))
            ordered = [item for item in ordered if item[0] >= floor]
        results = []
        for index, (confidence, candidate) in enumerate(ordered[:MAX_RESULTS], 1):
            text_output = candidate.text or candidate.label
            metadata = {"scheme": candidate.label}
            metadata.update({key: value for key, value in candidate.details.items() if value not in ("", None)})
            results.append(self._make_result(
                text_output, confidence, {"mode": "decode", "method": candidate.method}, metadata,
                result_id=f"result_{index}",
            ))
        return results

    def _inventory(self, text: str, lines_text: str, inv: invisible.Inventory, force: bool = False) -> str:
        """Ce qui a été trouvé. Seul (aucun message lu), il faut assez d'indices pour le montrer."""
        if not force and not self._significant(text, inv):
            return ""
        lines: List[str] = []
        if inv.chars:
            lines.append(f"Caractères invisibles : {len(inv.chars)} ({inv.describe()})")
            visible = invisible.visible_text(text).strip()
            if visible:
                lines.append(f"Texte visible : {visible[:200]}{' …' if len(visible) > 200 else ''}")
            lines.append(f"Texte révélé : {invisible.reveal(text.strip())}")
        if inv.ignored_emoji and inv.chars:
            lines.append(f"Caractères invisibles d'émojis ignorés : {inv.ignored_emoji}")
        trailing = [line for line in layout.source_lines(lines_text)
                    if line.strip() and line != line.rstrip(" \t")]
        if trailing:
            tabs = sum(1 for line in trailing if "\t" in line[len(line.rstrip(' \t')):])
            lines.append(f"Lignes terminées par des blancs : {len(trailing)} (dont {tabs} avec tabulation)")
        doubles = sum(1 for gap in layout.word_gaps(lines_text) if gap.startswith("  "))
        if doubles:
            lines.append(f"Espaces doublés entre des mots : {doubles}")
        positions = layout.homoglyph_positions(text)
        if positions:
            sample = " ".join(f"{text[i]}=U+{ord(text[i]):04X}" for i in positions[:12])
            lines.append(f"Lettres déguisées (homoglyphes) : {len(positions)} ({sample})")
        return "\n".join(lines)

    @staticmethod
    def _significant(text: str, inv: invisible.Inventory) -> bool:
        counts = inv.counts
        if any(invisible.is_tag(cp) or invisible.is_variation_selector(cp) for cp in counts):
            return True
        if len(inv.chars) >= INVENTORY_MIN_CHARS:
            return True
        if len(counts) >= 2 and len(inv.chars) >= INVENTORY_MIN_MIXED:
            return True
        return len(layout.homoglyph_positions(text)) >= 3

    # ------------------------------------------------------------------
    # Écriture
    # ------------------------------------------------------------------
    def _encode(self, message: str, inputs: Dict[str, Any], start: float) -> Dict[str, Any]:
        method = str(inputs.get("encode_method", "steganographr") or "steganographr").lower()
        if method not in ENCODE_METHODS:
            raise ValueError(f"Méthode d'encodage inconnue : {method} ({', '.join(ENCODE_METHODS)}).")
        cover = str(inputs.get("cover_text", "") or "")
        password = str(inputs.get("password", "") or "")
        metadata: Dict[str, Any] = {}
        if method == "snow":
            compressed = str(inputs.get("snow_compress", "no") or "no").lower() in ("yes", "true", "1", "oui")
            output, extra = snow.encode(message.encode("utf-8"), cover, password, compressed)
            metadata.update({"compression": compressed, "password": bool(password)})
            if extra:
                metadata["extra_lines"] = f"{extra} ligne(s) vide(s) ajoutée(s) : la couverture était trop courte"
            label = "SNOW (blancs en fin de ligne)"
        else:
            if method == "steganographr":
                hidden, label = invisible.encode_steganographr(message), "Steganographr"
            elif method == "k330":
                hidden, label = invisible.encode_330k(message), "330k (U+200C U+200D U+202C U+FEFF)"
            elif method == "unicode_tags":
                hidden, label = invisible.encode_tags(message), "étiquettes Unicode"
            else:
                hidden, label = invisible.encode_variation_selectors(message), "sélecteurs de variante"
                if not cover:
                    cover = "\U0001F600"
            output = invisible.insert_after_first_char(cover, hidden)
            metadata["hidden_chars"] = len(hidden)
        metadata["scheme"] = label
        metadata["preview"] = invisible.reveal(output, 300)
        result = self._make_result(output, 1.0, {"mode": "encode", "encode_method": method}, metadata,
                                   result_id="result_1")
        return self._ok_response([result], f"Message caché avec {label}", start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return TextSteganographyPlugin().execute(inputs)
