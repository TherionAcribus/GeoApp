"""Fragments en chiffres mayas ou cunéiformes repérés dans une description."""

from gc_backend.blueprints.plugins.listing import _extract_secret_fragments
from gc_backend.services.listing_analysis_service import extract_secret_fragments

MAYA = "N \U0001D2E2\U0001D2E8 \U0001D2E2\U0001D2EB.\U0001D2E6\U0001D2E3"
CUNEIFORM = "\U00012079\U00012079 \U0001230B\U0001230B\U00012079\U00012079\U00012079 \U00012079\U00012079\U00012079"


def _fragments(extract, description):
    return extract(title="Mystère", description=description, hint="", waypoint_text="",
                   hidden_comments=[], hidden_texts=[], max_fragments=10)


def test_fragments_in_both_copies():
    for extract in (extract_secret_fragments, _extract_secret_fragments):
        for text, evidence in ((MAYA, "Maya numeral characters detected"),
                               (CUNEIFORM, "Babylonian cuneiform numerals detected")):
            fragments = _fragments(extract, f"Le trésor est caché aux coordonnées suivantes : {text}. Bonne chasse !")
            assert any(evidence in fragment["evidence"] for fragment in fragments), (extract.__name__, text)
