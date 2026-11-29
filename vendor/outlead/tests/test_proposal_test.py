"""The one-off website proposal test can only send to TEST_SEND_ADDRESS."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask
from sequencer.mailer import SendResult
from webui.prospects import bp


class ProposalTestRouteTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(bp)
        self.client = app.test_client()

    def test_proposal_sends_only_to_fixed_test_recipient(self):
        with patch("webui.prospects.TEST_SEND_ADDRESS", "owner@example.test"), \
             patch("webui.prospects.harvest_site",
                   return_value=SimpleNamespace(page_text="Verified public website text. " * 15)) as harvest, \
             patch("webui.prospects.llm_writer.compose_emails",
                   return_value='{"version":3}') as compose, \
             patch("webui.prospects.templates.render_email",
                   return_value=("A local service question", "proposal body", "<p>proposal</p>")), \
             patch("webui.prospects.mailer.send_email",
                   return_value=SendResult("sent")) as send:
            response = self.client.post("/api/prospects/test-proposal", json={
                "website": "https://business.example.test",
                "category": "jewelry store",
                "recipient": "attacker@example.test",
            })

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(harvest.call_args.args[1], "https://business.example.test")
        self.assertEqual(compose.call_args.args[0]["category"], "jewelry store")
        self.assertEqual(send.call_args.args[:3],
                         ("owner@example.test", "A local service question", "proposal body"))
        self.assertEqual(send.call_args.kwargs["dry_run"], False)

    def test_blocked_controller_never_sends(self):
        with patch("webui.prospects.TEST_SEND_ADDRESS", "owner@example.test"), \
             patch("webui.prospects.harvest_site",
                   return_value=SimpleNamespace(page_text="Verified public website text. " * 15)), \
             patch("webui.prospects.llm_writer.compose_emails", return_value=None), \
             patch("webui.prospects.mailer.send_email") as send:
            response = self.client.post("/api/prospects/test-proposal", json={
                "website": "https://business.example.test",
                "category": "jewelry store",
            })
        self.assertEqual(response.status_code, 422)
        send.assert_not_called()

    def test_missing_test_inbox_blocks_before_site_fetch(self):
        with patch("webui.prospects.TEST_SEND_ADDRESS", ""), \
             patch("webui.prospects.harvest_site") as harvest:
            response = self.client.post("/api/prospects/test-proposal", json={
                "website": "https://business.example.test",
            })
        self.assertEqual(response.status_code, 400)
        harvest.assert_not_called()


if __name__ == "__main__":
    unittest.main()
