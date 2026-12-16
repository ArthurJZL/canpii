"""Recognizer for Quebec RAMQ health insurance numbers (NAM)."""

from __future__ import annotations

import re

from presidio_analyzer import Pattern, RecognizerResult
from presidio_analyzer.nlp_engine import NlpArtifacts

from canpii import validators
from canpii.recognizers._base import CanadianPatternRecognizer
from canpii.recognizers._context import HEALTH_EN, HEALTH_FR


class CaQcRamqRecognizer(CanadianPatternRecognizer):
    """Recognize Quebec health insurance numbers (CA_HEALTH_NUMBER, province QC).

    Format: 4 letters + 8 digits, e.g. ``ABCD 1234 5678`` - first three letters
    of the surname, first letter of the given name, YY, MM (+50 for biological
    sex female), DD, and a 2-digit RAMQ administrative code.

    Validation (official): the embedded birth month (01-12 or 51-62) and day
    must be plausible; otherwise the match is rejected. An all-uppercase match
    (as printed on the card) receives a small bonus.

    Negative context: a match without the uppercase bonus is dropped when a
    :attr:`NEGATIVE_CONTEXT` word ("order", "commande", ...) comes shortly
    before it and none of this recognizer's context words does. "Commande
    case 2401 1503" is an order reference; "Suivi RAMQ bouf 9451 1419" is kept.

    Reference: Gouvernement du Québec (MSSS), "Carte d'assurance maladie avec
    le marqueur de genre X", https://cdn-contenu.quebec.ca/cdn-contenu/sante/documents/Systeme_et_services_de_sante/regimes-assurance/feuillet_marqueur_X.pdf
    """

    ENTITY = "CA_HEALTH_NUMBER"
    PROVINCE = "QC"
    LABEL = "Quebec health insurance number (RAMQ / NAM)"
    UNVERIFIED_BONUS = 0.10

    PATTERNS = [
        Pattern(
            "RAMQ NAM (medium)",
            # YY, then MM (01-12, or 51-62 for female), then DD (01-31), then
            # the administrative code. The ranges live in the regex so that
            # exports, which lose verified_check, still reject impossible dates.
            r"\b[A-Z]{4}[ -]?\d{2}(?:0[1-9]|1[0-2]|5[1-9]|6[0-2])[ -]?"
            r"(?:0[1-9]|[12]\d|3[01])\d{2}\b",
            0.40,
        ),
    ]

    CONTEXT = [
        "ramq",
        "régie",
        "regie",
        "assurance",
        "insurance",
        "québec",
        "quebec",
        *HEALTH_EN,
        *HEALTH_FR,
    ]

    def verified_check(self, pattern_text: str) -> bool | None:
        """Reject if the embedded birth date is impossible."""
        return validators.ramq_valid(pattern_text)

    def unverified_check(self, pattern_text: str) -> bool | None:
        """Bonus when the letters are uppercase, as printed on the card."""
        letters = pattern_text[:4]
        return letters.isupper()

    def analyze(
        self,
        text: str,
        entities: list[str],
        nlp_artifacts: NlpArtifacts | None = None,
        regex_flags: int | None = None,
    ) -> list[RecognizerResult]:
        """Drop matches without the uppercase bonus that follow negative context."""
        results = super().analyze(text, entities, nlp_artifacts, regex_flags)
        return [r for r in results if not self._is_other_reference(text, r)]

    def _is_other_reference(self, text: str, result: RecognizerResult) -> bool:
        if self.unverified_check(text[result.start : result.end]):
            return False
        if not self.has_negative_context(text, result.start):
            return False
        window = text[max(0, result.start - self.NEGATIVE_CONTEXT_WINDOW) : result.start]
        return self._context_re().search(window) is None

    def _context_re(self) -> re.Pattern[str]:
        words = "|".join(re.escape(w) for w in self.context)
        return re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.IGNORECASE)
