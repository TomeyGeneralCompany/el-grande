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


if __name__ == "__main__":
    unittest.main()
