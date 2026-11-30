"""Website proposal previews run the controller and never send or queue mail."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask
from webui.prospects import bp


class ProposalTestRouteTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(bp)
        self.client = app.test_client()

    def test_preview_returns_all_three_rendered_emails_without_sending(self):
        with patch("webui.prospects.harvest_site",
                   return_value=SimpleNamespace(
                       page_text="Verified public website text. " * 15,
                       email="office@business.example.test",
                       source="https://business.example.test/contact",
                   )) as harvest, \
             patch("webui.prospects.llm_writer.compose_emails",
                   return_value='{"version":5,"steps":[{"service_ids":["routine_trash"]},{"service_ids":["snow_removal"]},{"service_ids":["cleanouts"]}],"gate_checklist":{"all_paragraphs_passed_sequential_gate":true}}') as compose, \
             patch("webui.prospects.templates.render_email",
                   side_effect=[("Email subject", "Finished proposal body", '<img src="cid:all-by-devoll-logo">')] * 3) as render, \
             patch("webui.prospects.mailer.send_email",
                   side_effect=AssertionError("preview must never send email")) as send:
            response = self.client.post("/api/prospects/preview-proposal", json={
                "website": "https://business.example.test",
                "category": "jewelry store",
                "name": "Example Jewelry",
            })
            repeated = self.client.post("/api/prospects/preview-proposal", json={
                "website": "https://business.example.test",
                "category": "jewelry store",
                "name": "Example Jewelry",
            })

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(harvest.call_args.args[1], "https://business.example.test")
        self.assertEqual(compose.call_args.args[0]["category"], "jewelry store")
        self.assertEqual(compose.call_args.args[0]["name"], "Example Jewelry")
        self.assertEqual(repeated.status_code, 200, repeated.get_json())
        self.assertEqual(render.call_count, 6)
        self.assertEqual(
            compose.call_args_list[0].args[0]["place_key"],
            compose.call_args_list[1].args[0]["place_key"],
        )
        result = response.get_json()
        self.assertFalse(result["sent"])
        self.assertFalse(result["saved"])
        self.assertEqual(result["recipient"], "office@business.example.test")
        self.assertEqual(result["recipient_source"], "https://business.example.test/contact")
        self.assertEqual(result["recipient_source_url"], "https://business.example.test/contact")
        self.assertEqual([email["number"] for email in result["emails"]], [1, 2, 3])
        self.assertIn("Finished proposal body", result["emails"][0]["body"])
        self.assertIn("data:image/png;base64,", result["emails"][0]["html"])
        send.assert_not_called()

    def test_blocked_controller_returns_error_without_sending(self):
        with patch("webui.prospects.harvest_site",
                   return_value=SimpleNamespace(page_text="Verified public website text. " * 15)), \
             patch("webui.prospects.llm_writer.compose_emails", return_value=None), \
             patch("webui.prospects.mailer.send_email") as send:
            response = self.client.post("/api/prospects/preview-proposal", json={
                "website": "https://business.example.test",
                "category": "jewelry store",
            })
        self.assertEqual(response.status_code, 422)
        send.assert_not_called()

    def test_preview_does_not_require_smtp_or_test_recipient(self):
        with patch("webui.prospects.harvest_site",
                   return_value=SimpleNamespace(page_text="Verified public website text. " * 15)), \
             patch("webui.prospects.llm_writer.compose_emails",
                   return_value='{"version":5,"steps":[{"service_ids":["routine_trash"]},{"service_ids":["routine_trash"]},{"service_ids":["routine_trash"]}],"gate_checklist":{}}'), \
             patch("webui.prospects.templates.render_email",
                   return_value=("subject", "body", "<p>body</p>")), \
             patch("webui.prospects.mailer.send_email") as send:
            response = self.client.post("/api/prospects/preview-proposal", json={
                "website": "https://business.example.test",
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertIsNone(response.get_json()["recipient"])
        send.assert_not_called()

    def test_invalid_private_ip_never_fetches(self):
        with patch("webui.prospects.harvest_site") as harvest:
            response = self.client.post("/api/prospects/preview-proposal", json={
                "website": "http://127.0.0.1/",
            })
        self.assertEqual(response.status_code, 400)
        harvest.assert_not_called()

if __name__ == "__main__":
    unittest.main()
