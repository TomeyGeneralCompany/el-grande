"""The GitHub preview summary safely displays untrusted website/Qwen text."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.preview_proposal import render_summary


class PreviewSummaryTests(unittest.TestCase):
    def test_untrusted_site_and_qwen_content_is_html_escaped(self):
        summary = render_summary({
            "name": "Example </pre><script>alert(1)</script>",
            "website": "https://example.test",
            "research": [{"quote": "Source </pre><script>bad()</script>"}],
            "service_fits": [],
            "gates": {"all_paragraphs_passed_sequential_gate": True},
            "emails": [{"number": 1, "subject": "Test", "body": "<img src=x onerror=alert(1)>"}],
        })
        self.assertNotIn("<script>", summary)
        self.assertNotIn("<img src=x", summary)
        self.assertIn("&lt;script&gt;", summary)
        self.assertIn("no public email found on the scanned site", summary)
        self.assertNotIn("No email was sent", summary)


    def test_first_contact_email_is_expanded_and_appears_first(self):
        summary = render_summary({
            "name": "Harbor Bakery",
            "website": "https://harborbakery.test",
            "research": [{"quote": "Fresh bread daily."}],
            "service_fits": [],
            "gates": {"all_paragraphs_passed_sequential_gate": True},
            "emails": [
                {"number": 1, "subject": "a local service question", "body": "Hi, this is Isaiz from Tomey General Company."},
                {"number": 2, "subject": "following up", "body": "Follow-up copy."},
            ],
        })
        self.assertIn("<details open><summary><strong>First-Contact Email (Email 1)</strong>", summary)
        self.assertLess(summary.index("First-Contact Email (Email 1)"), summary.index("Website evidence"))

if __name__ == "__main__":
    unittest.main()
