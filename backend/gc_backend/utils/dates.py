"""Helpers de sérialisation des dates.

Les dates sont écrites en base en UTC mais SQLite ne conserve pas le fuseau :
à la relecture ce sont des `datetime` naives. Sérialisées telles quelles avec
`isoformat()`, elles ne portent aucun suffixe de fuseau et un client JavaScript
(`new Date(...)`) les interprète alors en **heure locale**, ce qui décale
l'affichage du nombre d'heures du fuseau de l'utilisateur.
"""

from __future__ import annotations

from datetime import datetime, timezone


def as_utc(value: datetime) -> datetime:
    """Une date naive est de l'UTC stocké en base ; une date consciente est convertie."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def isoformat_utc(value: datetime | None) -> str | None:
    """`isoformat()` toujours suffixé du fuseau, que la date soit naive ou consciente.

    Uniformise aussi la sérialisation : sans cela, un objet encore en session
    (conscient) était sérialisé avec « +00:00 » et le même objet relu depuis
    SQLite (naif) sans aucun suffixe.
    """
    return as_utc(value).isoformat() if value is not None else None
