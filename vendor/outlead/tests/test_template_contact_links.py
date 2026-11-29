"""The controller-owned email template links only configured contact details."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sequencer import templates


class TemplateContactLinkTests(unittest.TestCase):
    def test_email_and_website_link_without_phone(self):
        with patch.dict(templates.OUTREACH_IDENTITY, {
            "phone": "",
            "email": "hello@allbydevoll.test",
            "website": "allbydevoll.test",
        }):
            text = templates._link_contact_details(
                "Email hello@allbydevoll.test, visit https://allbydevoll.test.")
        self.assertIn('href="mailto:hello@allbydevoll.test"', text)
        self.assertIn('href="https://allbydevoll.test"', text)
        self.assertNotIn("tel:", text)

    def test_phone_email_and_website_are_clickable(self):
        with patch.dict(templates.OUTREACH_IDENTITY, {
            "phone": "(231) 555-0100",
            "email": "hello@allbydevoll.test",
            "website": "allbydevoll.test",
        }):
            text = templates._link_contact_details(
                "Phone (231) 555-0100, email hello@allbydevoll.test, "
                "visit https://allbydevoll.test.")
        self.assertIn('href="tel:2315550100"', text)
        self.assertIn('href="mailto:hello@allbydevoll.test"', text)
        self.assertIn('href="https://allbydevoll.test"', text)


if __name__ == "__main__":
    unittest.main()
