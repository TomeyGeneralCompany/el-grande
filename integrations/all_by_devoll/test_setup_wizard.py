"""Tests for first-run onboarding wizard, template config, and launcher defaults."""
import http.client
import importlib.util
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import types
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import desk
import invoice_pdf
import office_settings
import setup_wizard


def _load_launcher_module():
    launcher_path = Path(__file__).resolve().parents[2] / "packaging" / "el-grande-launcher.py"
    spec = importlib.util.spec_from_file_location("el_grande_launcher_test", launcher_path)
    mod = importlib.util.module_from_spec(spec)
    fake_tk = types.ModuleType("tkinter")
    fake_tk.messagebox = types.SimpleNamespace(showerror=lambda *a, **k: None)
    with patch.dict(sys.modules, {"tkinter": fake_tk}):
        spec.loader.exec_module(mod)
    return mod


class SetupWizardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.env_file = self.base / "desk.env"
        self._orig_env = dict(os.environ)
        self.addCleanup(self._restore_env)
        for obj, name, value in (
            (desk, "DB", self.base / "desk.sqlite"),
            (invoice_pdf, "ROOT", self.base / "invoices"),
            (office_settings, "HOME_CONFIG", self.env_file),
        ):
            ctx = patch.object(obj, name, value)
            ctx.start()
            self.addCleanup(ctx.stop)
        desk.init()

    def _restore_env(self):
        os.environ.clear()
        os.environ.update(self._orig_env)

    def _request(self, port, method, path, data=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            headers = {"Origin": f"http://127.0.0.1:{port}"}
            body = None
            if data is not None:
                body = urlencode(data).encode("utf-8")
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read().decode("utf-8")
        finally:
            conn.close()

    def test_needs_setup_flag_semantics(self):
        self.assertFalse(office_settings.needs_setup({}))
        self.assertFalse(office_settings.needs_setup({"EL_GRANDE_SETUP_COMPLETE": "1"}))
        self.assertTrue(office_settings.needs_setup({"EL_GRANDE_SETUP_COMPLETE": "0"}))

    def test_setup_page_hides_saved_password_and_is_brand_neutral(self):
        rendered = setup_wizard.page({
            "EL_GRANDE_SETUP_COMPLETE": "0",
            "SMTP_APP_PASSWORD": "super-secret-password",
            "OUTREACH_BUSINESS_NAME": "North Star Plumbing",
        })
        self.assertIn("Welcome to El Grande", rendered)
        self.assertIn("North Star Plumbing", rendered)
        self.assertNotIn("super-secret-password", rendered)
        self.assertNotIn("All By DeVoll", rendered)
        self.assertNotIn("All by Devoll", rendered)

    def test_first_run_redirect_save_and_dashboard_unlock(self):
        self.env_file.write_text("EL_GRANDE_SETUP_COMPLETE=0\n")
        with desk.ThreadingHTTPServer(("127.0.0.1", 0), desk.Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            port = server.server_port
            try:
                status, headers, _ = self._request(port, "GET", "/")
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/setup")

                status, _, body = self._request(port, "GET", "/setup")
                self.assertEqual(status, 200)
                self.assertIn('action="/setup/save"', body)
                self.assertIn('name="OUTREACH_TEMPLATE_INTRO"', body)

                # Invalid characters should return 400 and never echo submitted password.
                status, _, err_body = self._request(port, "POST", "/setup/save", {
                    "OUTREACH_BUSINESS_NAME": "North Star Plumbing",
                    "OUTREACH_FROM_NAME": "Jordan Lee",
                    "OUTREACH_WEBSITE": "northstarplumbing.test",
                    "SMTP_EMAIL": "hello@northstarplumbing.test",
                    "SMTP_APP_PASSWORD": "do-not-echo-this-secret",
                    "OUTREACH_TEMPLATE_CLOSING": 'Contains "quotes" not allowed',
                })
                self.assertEqual(status, 400)
                self.assertNotIn("do-not-echo-this-secret", err_body)
                self.assertIn("quotes", err_body)

                # Valid onboarding save unlocks dashboard and persists templates + synced email.
                with patch.object(desk.subprocess, "run") as mock_run:
                    status, headers, _ = self._request(port, "POST", "/setup/save", {
                        "OUTREACH_BUSINESS_NAME": "North Star Plumbing",
                        "OUTREACH_FROM_NAME": "Jordan Lee",
                        "OUTREACH_TITLE": "Owner",
                        "OUTREACH_WEBSITE": "northstarplumbing.test",
                        "OUTREACH_PHONE": "(555) 234-5678",
                        "SMTP_EMAIL": "hello@northstarplumbing.test",
                        "SMTP_APP_PASSWORD": "abcd efgh ijkl mnop",
                        "OUTREACH_SERVICES": "commercial plumbing;\nemergency leak repair; drain maintenance",
                        "OUTREACH_WHAT_YOU_SELL": "North Star Plumbing provides commercial plumbing and drain maintenance.",
                        "OUTREACH_ANGLE": "Offer a reliable local maintenance option without guessing prices.",
                        "OUTREACH_MODEL_INSTRUCTIONS": "Keep it practical and brief.\nFocus on avoiding downtime.",
                        "OUTREACH_TEMPLATE_GREETING": "Hello {business_name} team,",
                        "OUTREACH_TEMPLATE_INTRO": "This is {sender}, {title}, with {business_name}. We handle {services}.",
                        "OUTREACH_TEMPLATE_RESEARCH_INTRO": "After reviewing your site, here is how we could help:",
                        "OUTREACH_TEMPLATE_INVITATION": "Reach us at {email}, call {phone}, or visit {website}.",
                        "OUTREACH_TEMPLATE_CLOSING": "Thanks for your time today.",
                        "OUTREACH_TEMPLATE_SUBJECTS": "plumbing support | checking back in | quick closing note",
                        "OUTREACH_REPLY_NOTE": "Reply STOP anytime to opt out.",
                    })
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/?status=setup-complete")
                self.assertTrue(mock_run.called)

                saved = office_settings.existing()
                self.assertEqual(saved["EL_GRANDE_SETUP_COMPLETE"], "1")
                self.assertEqual(saved["ABD_IMAP_USER"], "hello@northstarplumbing.test")
                self.assertEqual(saved["OUTREACH_CONTACT_EMAIL"], "hello@northstarplumbing.test")
                self.assertEqual(saved["ABD_OWNER_REPORT_TO"], "hello@northstarplumbing.test")
                self.assertEqual(saved["SMTP_APP_PASSWORD"], "abcdefghijklmnop")
                self.assertEqual(saved["ABD_IMAP_APP_PASSWORD"], "abcdefghijklmnop")
                self.assertEqual(
                    saved["OUTREACH_SERVICES"],
                    "commercial plumbing; emergency leak repair; drain maintenance",
                )
                self.assertEqual(
                    saved["OUTREACH_MODEL_INSTRUCTIONS"],
                    "Keep it practical and brief. Focus on avoiding downtime.",
                )
                self.assertEqual(stat.S_IMODE(self.env_file.stat().st_mode), 0o600)

                status, _, dash_body = self._request(port, "GET", "/")
                self.assertEqual(status, 200)
                self.assertIn("Settings", dash_body)
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_first_run_skip_unlocks_dashboard_without_email(self):
        self.env_file.write_text("EL_GRANDE_SETUP_COMPLETE=0\n")
        with desk.ThreadingHTTPServer(("127.0.0.1", 0), desk.Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            port = server.server_port
            try:
                status, headers, _ = self._request(port, "POST", "/setup/skip", {})
                self.assertEqual(status, 303)
                self.assertEqual(headers.get("Location"), "/")
                self.assertEqual(office_settings.existing().get("EL_GRANDE_SETUP_COMPLETE"), "1")
                status, _, _ = self._request(port, "GET", "/")
                self.assertEqual(status, 200)
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_launcher_defaults_fresh_install_vs_existing_install(self):
        launcher = _load_launcher_module()
        fresh_env = self.base / "fresh" / "desk.env"
        fresh_data = self.base / "fresh_data"
        with patch.object(launcher, "ENV", fresh_env), patch.object(launcher, "DATA", fresh_data):
            launcher.ensure_first_run_defaults()
            vals = launcher.read_env()
            self.assertEqual(vals["EL_GRANDE_SETUP_COMPLETE"], "0")
            self.assertEqual(vals["EL_GRANDE_CONTROLLER_BIND"], "127.0.0.1")
            self.assertEqual(vals["OUTREACH_BUSINESS_NAME"], "")
            self.assertEqual(vals["OUTREACH_FROM_NAME"], "")
            self.assertEqual(vals["ABD_IMAP_USER"], "")

        existing_env = self.base / "existing" / "desk.env"
        existing_env.parent.mkdir(parents=True, exist_ok=True)
        existing_env.write_text("OUTREACH_BUSINESS_NAME=Existing Shop\nSMTP_EMAIL=shop@example.test\n")
        existing_data = self.base / "existing_data"
        with patch.object(launcher, "ENV", existing_env), patch.object(launcher, "DATA", existing_data):
            launcher.ensure_first_run_defaults()
            vals = launcher.read_env()
            self.assertEqual(vals["EL_GRANDE_SETUP_COMPLETE"], "1")
            self.assertEqual(vals["OUTREACH_BUSINESS_NAME"], "Existing Shop")


if __name__ == "__main__":
    unittest.main()
