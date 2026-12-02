"""Regression tests for source-backed numeric details in benefit copy."""
from __future__ import annotations

import unittest

from enrichment.llm_writer import _section_gate_errors


class BenefitNumericGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lead = {
            "name": "Example Fleet",
            "category": "commercial truck fleet",
        }
        self.service = {
            "id": "vehicle_maintenance",
            "description": "business vehicle service and maintenance",
            "reason": "The website describes a commercial truck fleet.",
        }
        self.research = {
            "facts": [{"quote": "Our fleet includes 12 service trucks.",
                       "claim": "The business operates a 12-truck fleet."}],
            "service_matches": [{
                "service_id": "vehicle_maintenance",
                "reason": "The website describes a commercial truck fleet.",
            }],
        }

    def errors(self, text: str) -> list[str]:
        return _section_gate_errors(
            "tailored_benefit", text, lead=self.lead,
            research=self.research, service=self.service)

    def test_relevant_number_from_verified_quote_passes(self) -> None:
        errors = self.errors(
            "Your fleet of 12 service trucks could benefit from business vehicle "
            "service and maintenance.")
        self.assertFalse(any("numerical detail" in error for error in errors), errors)

    def test_number_absent_from_verified_quote_fails(self) -> None:
        errors = self.errors(
            "Your fleet of 14 service trucks could benefit from business vehicle "
            "service and maintenance.")
        self.assertIn(
            "contains a numerical detail not present in verified website evidence",
            errors)

    def test_currency_claim_fails_even_when_the_number_is_in_evidence(self) -> None:
        errors = self.errors(
            "Your fleet of 12 service trucks could benefit from business vehicle "
            "service and maintenance for $12 per vehicle.")
        self.assertIn("contains a price or specific savings claim", errors)


if __name__ == "__main__":
    unittest.main()
