"""Décimales de π, e, φ, √2 et √3 : chiffre à une position donnée, ou
position d'une suite de chiffres.

- **decode** : ``49 100 1000`` -> le chiffre à chaque position (position 1 =
  premier chiffre après la virgule). Avec ``count`` > 1, on lit plusieurs
  chiffres à partir de chaque position. Des lignes ``N …`` / ``E …``
  reconstruisent une coordonnée DDM.
- **search** : ``999999`` -> position(s) où la suite apparaît (762 pour π).

Les décimales sont calculées à la demande jusqu'à 100 000 (``constant_digits``).
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

try:
    from .constant_digits import CONSTANTS, MAX_DECIMALS, decimals, integer_part  # type: ignore[import-not-found]
except ImportError:
    from constant_digits import CONSTANTS, MAX_DECIMALS, decimals, integer_part  # type: ignore[no-redef]

MAX_COUNT = 50  # chiffres lus par position
MAX_OCCURRENCES = 10  # positions listées par suite recherchée


class PiDigitsPlugin:
    def __init__(self) -> None:
        self.name = "pi_digits"
        self.version = "1.2.0"
        self.description = "Chiffres de π, e, φ, √2 et √3 à partir de leur position dans les décimales."
        self.max_position = MAX_DECIMALS

    # ------------------------------------------------------------------
    # Lecture des décimales
    # ------------------------------------------------------------------
    def get_digits(self, constant: str, position: int, count: int = 1) -> Optional[str]:
        """``count`` chiffres à partir de ``position`` (1 = premier après la virgule), ou None hors limites."""
        end = position + count - 1
        if position < 1 or end > self.max_position:
            return None
        return decimals(constant, end)[position - 1:end]

    def get_pi_digit(self, position: int) -> Optional[str]:
        return self.get_digits("pi", position)

    # ------------------------------------------------------------------
    # Analyse du texte
    # ------------------------------------------------------------------
    def parse_positions(self, text: str, allowed_chars: Optional[str] = None) -> List[int]:
        if allowed_chars is None:
            allowed_chars = " \t\r\n.A^oNSEW"

        cleaned_text = text
        for char in allowed_chars:
            cleaned_text = cleaned_text.replace(char, ' ')

        cleaned_text = cleaned_text.replace(',', ' ').replace(';', ' ').replace(':', ' ').replace('-', ' ')
        matches = re.findall(r'\d+', cleaned_text)

        positions: List[int] = []
        for match in matches:
            try:
                pos = int(match)
            except ValueError:
                continue
            if pos > 0:
                positions.append(pos)
        return positions

    def parse_axis_positions(self, text: str, allowed_chars: Optional[str] = None) -> Dict[str, List[int]]:
        axis_positions: Dict[str, List[int]] = {}
        line_pattern = re.compile(r'^\s*([NSEW])\s+(.+?)\s*$', re.IGNORECASE)

        for raw_line in text.splitlines():
            match = line_pattern.match(raw_line)
            if not match:
                continue
            axis = match.group(1).upper()
            payload = match.group(2).strip()
            positions = self.parse_positions(payload, allowed_chars)
            if positions:
                axis_positions[axis] = positions

        return axis_positions

    def _format_ddm_axis(self, axis: str, digits: str) -> Optional[str]:
        axis = (axis or '').upper()
        expected_deg_digits = 2 if axis in {'N', 'S'} else 3 if axis in {'E', 'W'} else 0
        if expected_deg_digits == 0:
            return None
        if len(digits) < expected_deg_digits + 3:
            return None

        degrees = digits[:expected_deg_digits]
        minutes_int = digits[expected_deg_digits:expected_deg_digits + 2]
        minutes_dec = digits[expected_deg_digits + 2:]
        if not minutes_dec:
            return None

        return f"{axis} {degrees}° {minutes_int}.{minutes_dec}'"

    def _build_coordinates_from_axis_digits(self, axis_digits: Dict[str, str]) -> Optional[Dict[str, Any]]:
        lat_axis = next((axis for axis in ('N', 'S') if axis in axis_digits), None)
        lon_axis = next((axis for axis in ('E', 'W') if axis in axis_digits), None)
        if not lat_axis or not lon_axis:
            return None

        ddm_lat = self._format_ddm_axis(lat_axis, axis_digits[lat_axis])
        ddm_lon = self._format_ddm_axis(lon_axis, axis_digits[lon_axis])
        if not ddm_lat or not ddm_lon:
            return None

        coordinates: Dict[str, Any] = {
            'exist': True,
            'ddm_lat': ddm_lat,
            'ddm_lon': ddm_lon,
            'ddm': f'{ddm_lat} {ddm_lon}',
        }

        try:
            from gc_backend.blueprints.coordinates import convert_ddm_to_decimal

            decimal_coords = convert_ddm_to_decimal(ddm_lat, ddm_lon)
            if isinstance(decimal_coords, dict):
                coordinates['decimal_latitude'] = decimal_coords.get('latitude')
                coordinates['decimal_longitude'] = decimal_coords.get('longitude')
        except Exception:
            pass

        return coordinates

    # ------------------------------------------------------------------
    # Exécution
    # ------------------------------------------------------------------
    def _response(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        return {
            'status': 'success',
            'plugin_info': {
                'name': self.name,
                'version': self.version,
                'execution_time': 0,
            },
            'inputs': inputs.copy(),
            'results': [],
            'summary': {
                'best_result_id': None,
                'total_results': 0,
                'message': '',
            },
        }

    @staticmethod
    def _finish(response: Dict[str, Any], start_time: float, error: Optional[str] = None) -> Dict[str, Any]:
        if error is not None:
            response['status'] = 'error'
            response['summary']['message'] = error
        response['plugin_info']['execution_time'] = int((time.time() - start_time) * 1000)
        return response

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start_time = time.time()
        response = self._response(inputs)

        text = str(inputs.get('text', '') or '')
        mode = str(inputs.get('mode', 'decode') or 'decode').lower()
        output_format = str(inputs.get('format', 'digits_only') or 'digits_only').lower()
        allowed_chars = inputs.get('allowed_chars', " \t\r\n.A^oNSEW")
        constant_choice = str(inputs.get('constant', 'pi') or 'pi').lower()

        if not text:
            return self._finish(response, start_time, 'Aucun texte fourni a traiter.')
        if mode not in {'decode', 'search'}:
            return self._finish(response, start_time, f"Mode non supporte: {mode}. Modes disponibles : decode, search.")
        if constant_choice != 'all' and constant_choice not in CONSTANTS:
            return self._finish(
                response, start_time,
                f"Constante inconnue : {constant_choice} (choix : all, {', '.join(CONSTANTS)}).",
            )
        try:
            raw_count = inputs.get('count')
            count = 1 if raw_count in (None, '') else int(raw_count)
        except (TypeError, ValueError):
            return self._finish(response, start_time, 'Le nombre de chiffres par position doit etre un entier.')
        if not 1 <= count <= MAX_COUNT:
            return self._finish(response, start_time, f'Nombre de chiffres par position entre 1 et {MAX_COUNT}.')

        constants = list(CONSTANTS) if constant_choice == 'all' else [constant_choice]
        try:
            if mode == 'search':
                return self._search(response, text, constants, output_format, start_time)
            return self._decode(response, text, constants, count, output_format, allowed_chars, start_time)
        except Exception as exc:
            return self._finish(response, start_time, f'Erreur pendant le traitement : {exc}')

    def _decode(self, response, text, constants, count, output_format, allowed_chars, start_time):
        positions = self.parse_positions(text, allowed_chars)
        axis_positions = self.parse_axis_positions(text, allowed_chars)
        if not positions:
            return self._finish(response, start_time, 'Aucune position valide trouvee dans le texte.')

        valid = [pos for pos in positions if self.get_digits(constants[0], pos, count) is not None]
        valid_set = set(valid)
        invalid_positions = [pos for pos in positions if pos not in valid_set]
        if not valid:
            last = self.max_position - count + 1
            return self._finish(
                response, start_time,
                f'Aucune position valide. Les positions doivent etre entre 1 et {last}.',
            )

        several = len(constants) > 1
        for constant in constants:
            result_item = self._decode_one(
                constant, positions, axis_positions, count, output_format, invalid_positions,
            )
            result_item['id'] = f"result_{len(response['results']) + 1}"
            result_item['confidence'] = 0.5 if several else 1.0
            response['results'].append(result_item)

        first = response['results'][0]
        coordinates = first.get('coordinates')
        if several:
            label = ', '.join(CONSTANTS[c][1] for c in constants)
            message = f"{len(valid)} position(s) lue(s) dans {label}"
        else:
            label = CONSTANTS[constants[0]][0]
            message = f"{len(valid) * count} chiffre(s) de {label} trouve(s)"
            response['primary_coordinates'] = coordinates
        if invalid_positions:
            message += f" ({len(invalid_positions)} position(s) invalide(s) ignoree(s))"
        if coordinates and not several:
            message += f" | coordonnees: {coordinates['ddm']}"
        response['summary'].update({
            'best_result_id': 'result_1',
            'total_results': len(response['results']),
            'message': message,
        })
        return self._finish(response, start_time)

    def _decode_one(self, constant, positions, axis_positions, count, output_format, invalid_positions):
        name, symbol, _ = CONSTANTS[constant]
        results_data: List[Dict[str, Any]] = []
        for pos in positions:
            digits = self.get_digits(constant, pos, count)
            if digits is not None:
                results_data.append({'position': pos, 'digit': digits})

        axis_positions_data: Dict[str, List[Dict[str, Any]]] = {}
        axis_digits: Dict[str, str] = {}
        for axis, axis_values in axis_positions.items():
            axis_items = [
                {'position': pos, 'digit': digits}
                for pos in axis_values
                if (digits := self.get_digits(constant, pos, count)) is not None
            ]
            if axis_items:
                axis_positions_data[axis] = axis_items
                axis_digits[axis] = ''.join(item['digit'] for item in axis_items)

        structured_coordinates = self._build_coordinates_from_axis_digits(axis_digits)
        raw_digits = ''.join(item['digit'] for item in results_data)

        if output_format == 'digits_only':
            text_output = structured_coordinates['ddm'] if structured_coordinates and structured_coordinates.get('ddm') else raw_digits
        elif output_format == 'positions_and_digits':
            if axis_positions_data:
                chunks: List[str] = []
                for axis in ('N', 'S', 'E', 'W'):
                    items = axis_positions_data.get(axis)
                    if items:
                        chunks.append(f"{axis} " + ' '.join(f"{item['position']}={item['digit']}" for item in items))
                text_output = ' | '.join(chunks)
            else:
                text_output = ' '.join(f"{item['position']}={item['digit']}" for item in results_data)
        else:
            lines = [f"Position {item['position']}: {item['digit']}" for item in results_data]
            if structured_coordinates and structured_coordinates.get('ddm'):
                lines.extend(['', f"Coordonnees: {structured_coordinates['ddm']}"])
            text_output = '\n'.join(lines)

        metadata: Dict[str, Any] = {
            'constant': constant,
            'constant_name': name,
            'constant_value': f"{integer_part(constant)},{decimals(constant, 10)}…",
            'digits_per_position': count,
            'total_positions': len(positions),
            'valid_positions': len(results_data),
            'invalid_positions': invalid_positions if invalid_positions else None,
            'max_available_position': self.max_position,
            'positions_data': results_data,
            'axis_positions': axis_positions or None,
            'axis_positions_data': axis_positions_data or None,
            'axis_digits': axis_digits or None,
            'raw_digits_only': raw_digits,
            'structured_coordinates': structured_coordinates,
        }
        result_item: Dict[str, Any] = {
            'text_output': text_output,
            'parameters': {
                'mode': 'decode',
                'constant': constant,
                'format': output_format,
                'count': count,
            },
            'metadata': metadata,
            'description': f"Décimales de {symbol}",
        }
        if structured_coordinates:
            result_item['coordinates'] = structured_coordinates
            result_item['decimal_latitude'] = structured_coordinates.get('decimal_latitude')
            result_item['decimal_longitude'] = structured_coordinates.get('decimal_longitude')
        return result_item

    def _search(self, response, text, constants, output_format, start_time):
        sequences = list(dict.fromkeys(re.findall(r'\d+', text)))
        if not sequences:
            return self._finish(response, start_time, 'Indiquez une ou plusieurs suites de chiffres a rechercher.')

        for constant in constants:
            name, symbol, _ = CONSTANTS[constant]
            digits = decimals(constant, self.max_position)
            found: List[Dict[str, Any]] = []
            for sequence in sequences:
                occurrences: List[int] = []
                index = digits.find(sequence)
                while index >= 0 and len(occurrences) <= MAX_OCCURRENCES:
                    occurrences.append(index + 1)
                    index = digits.find(sequence, index + 1)
                found.append({
                    'sequence': sequence,
                    'positions': occurrences[:MAX_OCCURRENCES],
                    'more': len(occurrences) > MAX_OCCURRENCES,
                })
            if not any(item['positions'] for item in found):
                continue

            if output_format == 'digits_only':
                text_output = ' '.join(str(item['positions'][0]) if item['positions'] else '?' for item in found)
            else:
                lines = []
                for item in found:
                    if item['positions']:
                        listed = ', '.join(str(p) for p in item['positions'])
                        more = ' (et d\'autres)' if item['more'] else ''
                        lines.append(f"{item['sequence']} : position {listed}{more}")
                    else:
                        lines.append(f"{item['sequence']} : absente des {self.max_position:,} premières décimales".replace(',', ' '))
                text_output = '\n'.join(lines)

            response['results'].append({
                'id': f"result_{len(response['results']) + 1}",
                'text_output': text_output,
                'confidence': 1.0 if len(constants) == 1 else 0.5,
                'parameters': {'mode': 'search', 'constant': constant, 'format': output_format},
                'metadata': {
                    'constant': constant,
                    'constant_name': name,
                    'searched_decimals': self.max_position,
                    'occurrences': found,
                },
                'description': f"Recherche dans les décimales de {symbol}",
            })

        if not response['results']:
            listed = ', '.join(CONSTANTS[c][1] for c in constants)
            return self._finish(
                response, start_time,
                f"Suite(s) absente(s) des {self.max_position:,} premières décimales de {listed}.".replace(',', ' ', 1),
            )
        first = response['results'][0]
        response['summary'].update({
            'best_result_id': 'result_1',
            'total_results': len(response['results']),
            'message': f"{CONSTANTS[first['parameters']['constant']][1]} : {first['text_output'].splitlines()[0]}",
        })
        return self._finish(response, start_time)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return PiDigitsPlugin().execute(inputs)
