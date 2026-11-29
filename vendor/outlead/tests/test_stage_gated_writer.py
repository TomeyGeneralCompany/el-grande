"""Offline checks for El Grande's Qwen paragraph gates."""
import hashlib
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from enrichment import llm_writer


SOURCE = ("Baker Roofing provides residential roof repair and roof replacement. "
          "The company serves homes throughout Manistee County and operates a local crew. "
          "Services include emergency storm repair, roof inspections, shingle replacement, "
          "and gutter repair. It also works on historic homes and new construction projects "
          "across several nearby townships.")
LEAD = {
    "place_key": "test-roofing",
    "name": "Baker Roofing",
    "category": "Roofing contractor",
    "address": "Manistee County",
    "website": "https://example.test",
    "fit_reason": "Local roofing company",
}
RESEARCH = {
    "business_summary": SOURCE,
    "facts": [{
        "claim": "The company provides roofing services.",
        "quote": "Baker Roofing provides residential roof repair and roof replacement.",
    }],
    "service_matches": [{
        "service_id": "routine_trash",
        "reason": "Roofing contractors may have routine packaging and job-site waste.",
    }],
    "source_digest": hashlib.sha256(SOURCE.encode("utf-8")).hexdigest(),
    "source_url": "https://example.test",
}
SECTIONS = {
    "greeting": "Hello Baker Roofing team,",
    "thanks": "Thank you for taking the time to read this note.",
    "business_intro": (
        "All by Devoll offers low-cost cleanouts, scheduled trash pickup, scrap metal "
        "collection, construction debris removal, and vehicle service and maintenance."
    ),
    "tailored_benefit": (
        "For roofing crews, scheduled trash pickup can give you a lower-cost option "
        "to clear routine packaging and job-site waste."
    ),
    "invitation": (
        "Contact us for more information, or reply with any questions about our services."
    ),
}


def qwen_result(operation):
    if operation == "research_business_for_outreach":
        return {
            "business_summary": "The company provides residential roof repair.",
            "facts": RESEARCH["facts"],
            "service_matches": RESEARCH["service_matches"],
            "source_url": "https://example.test",
        }
    section = operation.removeprefix("write_outreach_")
    return {"text": SECTIONS[section]}


class WriterStageGateTests(unittest.TestCase):
    def test_sections_run_sequentially_and_save_only_after_all_pass(self):
        calls = []

        def fake_complete_json(**kwargs):
            calls.append(kwargs["operation"])
            return qwen_result(kwargs["operation"])

        with patch.object(llm_writer, "complete_json", side_effect=fake_complete_json):
            output = llm_writer.compose_emails(LEAD, SOURCE)

        self.assertIsNotNone(output)
        self.assertEqual(len(calls), 16)  # research + 5 individually gated sections x 3
        self.assertEqual(calls[1:6], [
            "write_outreach_greeting", "write_outreach_thanks",
            "write_outreach_business_intro", "write_outreach_tailored_benefit",
            "write_outreach_invitation",
        ])
        draft = __import__("json").loads(output)
        self.assertTrue(llm_writer.validate_saved_draft(LEAD, draft, SOURCE))
        self.assertEqual(len(draft["steps"]), 3)
        self.assertEqual(draft["steps"][0]["sections"]["greeting"],
                         SECTIONS["greeting"])

    def test_bad_greeting_stops_progression_after_retry_gate(self):
        calls = []

        def fake_complete_json(**kwargs):
            calls.append(kwargs["operation"])
            if kwargs["operation"] == "research_business_for_outreach":
                return qwen_result(kwargs["operation"])
            return {"text": "No greeting, so this must be rejected."}

        with patch.object(llm_writer, "complete_json", side_effect=fake_complete_json):
            output = llm_writer.compose_emails(LEAD, SOURCE)

        self.assertIsNone(output)
        self.assertEqual(calls, [
            "research_business_for_outreach",
            "write_outreach_greeting",
            "write_outreach_greeting",
        ])


if __name__ == "__main__":
    unittest.main()
