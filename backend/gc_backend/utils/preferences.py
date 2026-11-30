import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

from ..models import AppConfig
from ..database import db


def _schema_path() -> Path:
    return Path(__file__).resolve().parents[3] / 'shared' / 'preferences' / 'geo-preferences-schema.json'


@lru_cache
def load_preference_schema() -> Dict[str, Any]:
    with _schema_path().open(encoding='utf-8') as handle:
        return json.load(handle)


def get_preference_definition(key: str) -> Optional[Dict[str, Any]]:
    schema = load_preference_schema()
    return schema.get('properties', {}).get(key)


def is_sensitive(key: str) -> bool:
    """Vrai si la préférence porte un secret (``x-sensitive`` dans le schéma)."""
    definition = get_preference_definition(key)
    return bool(definition and definition.get('x-sensitive'))


def list_sensitive_keys() -> list[str]:
    properties = load_preference_schema().get('properties', {})
    return [key for key, definition in properties.items() if definition.get('x-sensitive')]


def list_stored_keys() -> list[str]:
    """Clés du schéma ayant réellement une ligne ``AppConfig`` (et non le défaut)."""
    properties = load_preference_schema().get('properties', {})
    if not properties:
        return []
    rows = AppConfig.query.filter(AppConfig.key.in_(list(properties.keys()))).all()
    return sorted(row.key for row in rows)


def list_preferences() -> Dict[str, Any]:
    properties = load_preference_schema().get('properties', {})
    if not properties:
        return {}
    rows = AppConfig.query.filter(AppConfig.key.in_(list(properties.keys()))).all()
    stored_values = {row.key: row.value for row in rows}
    preferences: Dict[str, Any] = {}
    for key, definition in properties.items():
        stored = stored_values.get(key)
        if stored is not None:
            preferences[key] = _deserialize_value(stored)
        elif 'default' in definition:
            preferences[key] = definition['default']
        else:
            preferences[key] = None
    return preferences


def get_preference_value(key: str) -> Any:
    definition = get_preference_definition(key)
    if not definition:
        raise KeyError(f"Préférence inconnue: {key}")

    stored = AppConfig.get_value(key)
    if stored is not None:
        return _deserialize_value(stored)
    return definition.get('default')


def get_value_or_default(key: str, fallback: Any = None) -> Any:
    """
    Récupère la valeur d'une préférence ou retourne une valeur de secours.
    """
    try:
        value = get_preference_value(key)
        return fallback if value is None else value
    except KeyError:
        return fallback


def _validate_and_normalize(key: str, value: Any) -> Any:
    """Validation + normalisation d'une préférence, sans aucune écriture en base."""
    definition = get_preference_definition(key)
    if not definition:
        raise KeyError(f"Préférence inconnue: {key}")

    try:
        return _normalize_value(definition, value)
    except ValueError as error:
        raise ValueError(f"{key} : {error}") from error


def set_preference_value(key: str, value: Any) -> Any:
    normalized = _validate_and_normalize(key, value)
    AppConfig.set_value(key, json.dumps(normalized))
    db.session.commit()
    return normalized


def set_preferences_bulk(values: Dict[str, Any]) -> Dict[str, Any]:
    # Phase 1 : validation de toutes les clés avant la moindre écriture,
    # pour qu'un PATCH invalide ne soit jamais partiellement appliqué.
    normalized_values: Dict[str, Any] = {}
    for key, value in values.items():
        normalized_values[key] = _validate_and_normalize(key, value)

    # Phase 2 : écriture de toutes les lignes puis un commit unique.
    for key, normalized in normalized_values.items():
        AppConfig.set_value(key, json.dumps(normalized))
    db.session.commit()
    return normalized_values


def reset_preference_value(key: str) -> bool:
    """
    Supprime la valeur stockée d'une préférence : elle retombe sur le ``default``
    du schéma (et suivra donc les évolutions de ce défaut).
    Retourne True si une ligne ``AppConfig`` existait.
    """
    definition = get_preference_definition(key)
    if not definition:
        raise KeyError(f"Préférence inconnue: {key}")

    entry = db.session.get(AppConfig, key)
    if entry is None:
        return False
    db.session.delete(entry)
    db.session.commit()
    return True


_BOOLEAN_STRINGS = {
    'true': True,
    'false': False,
    '1': True,
    '0': False,
    'yes': True,
    'no': False,
    'on': True,
    'off': False,
}


def _normalize_value(definition: Dict[str, Any], value: Any) -> Any:
    if value is None:
        raise ValueError('Valeur nulle non autorisée (utiliser DELETE pour réinitialiser)')

    normalized = _coerce_typed_value(definition.get('type'), value, definition)

    enum_values = definition.get('enum')
    if enum_values and normalized not in enum_values:
        raise ValueError(f"Valeur invalide. Options: {enum_values}")

    minimum = definition.get('minimum')
    maximum = definition.get('maximum')
    if minimum is not None and normalized < minimum:
        raise ValueError(f"Valeur minimale {minimum}")
    if maximum is not None and normalized > maximum:
        raise ValueError(f"Valeur maximale {maximum}")

    return normalized


def _coerce_typed_value(pref_type: Optional[str], value: Any, definition: Dict[str, Any]) -> Any:
    if pref_type == 'boolean':
        return _coerce_boolean(value)
    if pref_type == 'integer':
        return _coerce_integer(value)
    if pref_type == 'number':
        return _coerce_number(value)
    if pref_type == 'array':
        if not isinstance(value, list):
            raise ValueError('Valeur tableau attendue')
        return _normalize_array_value(definition, value)
    if pref_type == 'object':
        if not isinstance(value, dict):
            raise ValueError('Valeur objet attendue')
        return _normalize_object_value(definition, value)
    if isinstance(value, str):
        return value
    raise ValueError('Valeur chaîne attendue')


def _coerce_boolean(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        mapped = _BOOLEAN_STRINGS.get(value.strip().lower())
        if mapped is not None:
            return mapped
    raise ValueError('Valeur booléenne attendue')


def _coerce_integer(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError('Valeur entière attendue')
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError('Valeur entière attendue')
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValueError('Valeur entière attendue')
    raise ValueError('Valeur entière attendue')


def _coerce_number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError('Valeur numérique attendue')
    if isinstance(value, (int, float)):
        normalized = float(value)
    elif isinstance(value, str):
        try:
            normalized = float(value.strip())
        except ValueError:
            raise ValueError('Valeur numérique attendue')
    else:
        raise ValueError('Valeur numérique attendue')
    if not math.isfinite(normalized):
        raise ValueError('Valeur numérique finie attendue')
    return normalized


def _normalize_object_value(definition: Dict[str, Any], value: Dict[str, Any]) -> Dict[str, Any]:
    additional = definition.get('additionalProperties')
    if not isinstance(additional, dict):
        return value

    value_type = additional.get('type')
    value_enum = additional.get('enum')
    if not value_type and not value_enum:
        return value

    normalized: Dict[str, Any] = {}
    for object_key, object_value in value.items():
        if value_type:
            coerced = _coerce_typed_value(value_type, object_value, {})
        else:
            coerced = object_value
        if value_enum and coerced not in value_enum:
            raise ValueError(f"Valeur invalide dans l'objet. Options: {value_enum}")
        normalized[object_key] = coerced
    return normalized


def _normalize_array_value(definition: Dict[str, Any], value: list[Any]) -> list[Any]:
    item_definition = definition.get('items') or {}
    item_type = item_definition.get('type')
    enum_values = item_definition.get('enum')
    normalized: list[Any] = []

    for item in value:
        if item is None:
            continue

        if item_type == 'string':
            normalized_item = str(item)
        elif item_type == 'integer':
            try:
                normalized_item = int(item)
            except (TypeError, ValueError):
                raise ValueError('Valeur entière attendue dans le tableau')
        elif item_type == 'number':
            try:
                normalized_item = float(item)
            except (TypeError, ValueError):
                raise ValueError('Valeur numérique attendue dans le tableau')
        elif item_type == 'boolean':
            if not isinstance(item, bool):
                raise ValueError('Valeur booléenne attendue dans le tableau')
            normalized_item = item
        else:
            normalized_item = item

        if enum_values and normalized_item not in enum_values:
            raise ValueError(f"Valeur invalide dans le tableau. Options: {enum_values}")

        normalized.append(normalized_item)

    if definition.get('uniqueItems'):
        deduplicated: list[Any] = []
        for item in normalized:
            if item not in deduplicated:
                deduplicated.append(item)
        return deduplicated

    return normalized


def _deserialize_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw

