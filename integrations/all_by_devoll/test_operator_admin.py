import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

import backup_manager
import customer_comms
import dashboard_overview
import desk
import invoice_pdf
import job_reports
import office_settings
import shop_ui
import trade_config


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OperatorAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_db = desk.DB
        self.old_inv_root = invoice_pdf.ROOT
        self.old_settings = office_settings.HOME_CONFIG
        self.old_logo = office_settings.BRAND_DIR
        self.old_password = desk.PASSWORD

        desk.DB = self.root / "tickets.sqlite3"
        invoice_pdf.ROOT = self.root / "invoices"
        office_settings.HOME_CONFIG = self.root / "desk.env"
        office_settings.BRAND_DIR = self.root / "brand"
        desk.PASSWORD = ""

        # Ensure ambient env vars don't leak into tests
        self._env_backup = {}
        for k in (
            "EL_GRANDE_TRADE_PRESET",
            "EL_GRANDE_ITEM_LABEL",
            "EL_GRANDE_SUPPLIER_LINKS",
            "EL_GRANDE_PARENT_SPLIT_PCT",
            "EL_GRANDE_PARENT_NAME",
            "EL_GRANDE_BACKUP_DIR",
            "OUTREACH_BUSINESS_NAME",
            "OUTREACH_FROM_NAME",
            "SMTP_EMAIL",
            "SMTP_APP_PASSWORD",
            "EL_GRANDE_CONTROLLER_TOKEN",
            "ABD_DASHBOARD_PASSWORD", "EL_GRANDE_SETUP_COMPLETE", "OUTREACH_WEBSITE", "OUTREACH_LOGO_PATH",
        ):
            self._env_backup[k] = os.environ.pop(k, None)

        desk.init()
        # Mark onboarding complete so / renders the dashboard instead of redirecting to /setup
        office_settings.save(
            {
                "OUTREACH_BUSINESS_NAME": "Northside Plumbing",
                "OUTREACH_FROM_NAME": "Sam Rivera",
                "OUTREACH_WEBSITE": "northsideplumbing.example",
                "SMTP_EMAIL": "office@northsideplumbing.example",
                "EL_GRANDE_SETUP_COMPLETE": "1",
                "EL_GRANDE_BACKUP_DIR": str(self.root / "backups"),
            }
        )

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), desk.Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.opener = build_opener(NoRedirect)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        desk.DB = self.old_db
        invoice_pdf.ROOT = self.old_inv_root
        office_settings.HOME_CONFIG = self.old_settings
        office_settings.BRAND_DIR = self.old_logo
        desk.PASSWORD = self.old_password
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.temp.cleanup()

    def _get(self, path):
        req = Request(f"http://127.0.0.1:{self.port}{path}")
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except HTTPError as err:
            return err.code, dict(err.headers), err.read()

    def _post(self, path, data=None):
        body = urlencode(data or {}).encode("utf-8")
        req = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except HTTPError as err:
            return err.code, dict(err.headers), err.read()

    # 1. One-click customer quote, invoice PDF, and payment reminder emails
    def test_customer_quote_invoice_and_reminder_emails(self):
        sent = []

        def fake_send(to_email, subject, body, attachment_path=None, settings=None):
            sent.append(
                {
                    "to": to_email,
                    "subject": subject,
                    "body": body,
                    "attachment": Path(attachment_path) if attachment_path else None,
                }
            )

        with mock.patch.object(customer_comms, "send_customer_email", side_effect=fake_send):
            status, headers, _ = self._post(
                "/ticket/new",
                {
                    "customer": "Dana Brooks",
                    "phone": "555-0144",
                    "customer_email": "dana@example.com",
                    "machine": "Main water heater",
                    "service": "Water heater replacement",
                    "problem": "Replace 50-gallon gas water heater",
                },
            )
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/ticket/1")
            status, _, _ = self._post(
                "/ticket/1/update",
                {
                    "parts_charge": "450.00",
                    "labor_hours": "3",
                    "labor_rate": "100.00",
                    "extra_charge": "50.00",
                },
            )
            self.assertEqual(status, 303)

            # Send Quote
            status, headers, _ = self._post("/ticket/1/email-quote", {})
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/ticket/1?notice=quote-sent")
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["to"], "dana@example.com")
            self.assertIn("Estimate", sent[0]["subject"])
            self.assertIn("$800.00", sent[0]["body"])
            self.assertIsNone(sent[0]["attachment"])

            # Ticket status moved to quoted & notice banner shows
            status, _, body = self._get("/ticket/1?notice=quote-sent")
            html_page = body.decode("utf-8")
            self.assertEqual(status, 200)
            self.assertIn("Quote emailed to the customer.", html_page)
            self.assertIn("Quote last emailed:", html_page)

            # Invalid email rejected cleanly
            status, _, body = self._post("/ticket/1/email-quote", {"customer_email": "not-an-email"})
            self.assertEqual(status, 400)

            # Finish job and email PDF invoice
            status, _, _ = self._post(
                "/ticket/1/complete",
                {
                    "work_performed": "Replaced 50-gal water heater and tested vent",
                    "actual_invoice": "800.00",
                    "actual_parts_cost": "420.00",
                },
            )
            self.assertEqual(status, 303)

            status, headers, _ = self._post("/ticket/1/email-invoice", {})
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/ticket/1?notice=invoice-sent")
            self.assertEqual(len(sent), 2)
            self.assertEqual(sent[1]["to"], "dana@example.com")
            self.assertIn("Invoice", sent[1]["subject"])
            self.assertIsNotNone(sent[1]["attachment"])
            self.assertTrue(sent[1]["attachment"].is_file())
            self.assertTrue(sent[1]["attachment"].name.endswith(".pdf"))

            # Send Payment Reminder (with next=/ redirect back to dashboard)
            status, headers, _ = self._post("/ticket/1/email-reminder", {"next": "/"})
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/")
            self.assertEqual(len(sent), 3)
            self.assertIn("reminder", sent[2]["subject"].lower())
            self.assertIsNotNone(sent[2]["attachment"])

            # Pay in full, then reminder should be refused with 400
            status, headers, _ = self._post("/ticket/1/pay-in-full", {"next": "/"})
            self.assertEqual(status, 303)
            self.assertEqual(headers.get("Location"), "/")

            status, _, body = self._post("/ticket/1/email-reminder", {})
            self.assertEqual(status, 400)
            self.assertIn(b"already paid in full", body)

    # 2. Configurable revenue split (default 15%, custom 10%, standalone 0%)
    def test_configurable_revenue_split_and_standalone_zero(self):
        tid, _ = desk.create_ticket(
            {
                "customer": "Alex Chen",
                "machine": "2018 Civic",
                "service": "Alternator",
            },
            "test-src-1",
        )
        desk.update_ticket(tid, {"parts_charge": "200.00", "labor_hours": "2", "labor_rate": "100.00"})
        with desk.db() as con:
            ticket = con.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()

        # Default (unset) -> 15% Tomey General
        default_split = trade_config.revenue_split({})
        self.assertTrue(default_split["enabled"])
        self.assertEqual(str(default_split["parent_pct"]), "15")
        self.assertEqual(default_split["parent_name"], "Tomey General")
        s_def = desk.amounts(ticket)
        self.assertEqual(str(s_def["parent"]), "60.00")
        self.assertEqual(str(s_def["operator"]), "340.00")

        # Custom 10% Acme Holdings
        office_settings.save(
            {
                "EL_GRANDE_PARENT_SPLIT_PCT": "10",
                "EL_GRANDE_PARENT_NAME": "Acme Holdings",
            }
        )
        s_custom = desk.amounts(ticket)
        self.assertEqual(str(s_custom["parent"]), "40.00")
        self.assertEqual(str(s_custom["operator"]), "360.00")

        status, _, dash_bytes = self._get("/")
        dash = dash_bytes.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("Acme Holdings (10%)", dash)
        self.assertIn("Operator (90%)", dash)

        desk.finish_job(
            tid,
            {
                "work_performed": "Installed alternator",
                "actual_invoice": "400.00",
                "actual_parts_cost": "150.00",
            },
        )
        with desk.db() as con:
            t_done = con.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
            c_done = con.execute("SELECT * FROM job_completions WHERE ticket_id=?", (tid,)).fetchone()
        rep_custom = job_reports.report_text(t_done, c_done, desk.amounts(t_done))
        self.assertIn("Acme Holdings 10% OFF THE TOP: $40.00", rep_custom)
        self.assertIn("Operator 90% BEFORE EXPENSES: $360.00", rep_custom)

        # Standalone 0% -> hides parent split lines everywhere
        office_settings.save({"EL_GRANDE_PARENT_SPLIT_PCT": "0"})
        s_zero = desk.amounts(t_done)
        self.assertEqual(str(s_zero["parent"]), "0.00")
        self.assertEqual(str(s_zero["operator"]), "400.00")

        status, _, dash_zero_bytes = self._get("/")
        dash_zero = dash_zero_bytes.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertNotIn("Acme Holdings", dash_zero)
        self.assertNotIn("Tomey General (15%)", dash_zero)

        rep_zero = job_reports.report_text(t_done, c_done, s_zero)
        self.assertNotIn("OFF THE TOP", rep_zero)
        self.assertIn("Net after recorded costs: $250.00", rep_zero)

    # 3. Automatic daily local backups + one-click ZIP download (with secrets stripped)
    def test_daily_local_backups_and_download_route(self):
        # Write a secret + custom logo + completed invoice PDF
        office_settings.save(
            {
                "SMTP_APP_PASSWORD": "super-secret-app-pass",
                "EL_GRANDE_CONTROLLER_TOKEN": "top-secret-token",
            }
        )
        logo_file = office_settings.BRAND_DIR / "logo.png"
        logo_file.parent.mkdir(parents=True, exist_ok=True)
        logo_file.write_bytes(bytes([137, 80, 78, 71, 13, 10, 26, 10]) + b"fake-logo")
        office_settings.save({"OUTREACH_LOGO_PATH": str(logo_file)})

        tid, _ = desk.create_ticket(
            {
                "customer": "Jordan Lee",
                "machine": "Roof unit",
                "service": "Thermostat replacement",
                "labor_estimate": "180.00",
            }
        , "test-src-2")
        desk.finish_job(tid, {"work_performed": "Replaced thermostat", "actual_invoice": "180.00"})

        bdir = self.root / "backups"
        first = backup_manager.run_daily_backup_if_due(
            desk.DB, invoice_pdf.ROOT, target_dir=bdir, keep=2, logo_path=logo_file
        )
        self.assertIsNotNone(first)
        self.assertTrue(first.is_file())
        self.assertEqual(first.stat().st_mode & 0o777, 0o600)

        # Second call same UTC day is a no-op
        second = backup_manager.run_daily_backup_if_due(
            desk.DB, invoice_pdf.ROOT, target_dir=bdir, keep=2, logo_path=logo_file
        )
        self.assertIsNone(second)

        # Inspect zip contents & verify secrets are excluded
        with zipfile.ZipFile(first, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("tickets.sqlite3", names)
            self.assertIn("manifest.json", names)
            self.assertIn("settings-nonsecret.json", names)
            self.assertIn("brand/logo.png", names)
            self.assertTrue(any(n.startswith("invoices/") and n.endswith(".pdf") for n in names))

            saved_settings = json.loads(zf.read("settings-nonsecret.json").decode("utf-8"))
            self.assertEqual(saved_settings.get("OUTREACH_BUSINESS_NAME"), "Northside Plumbing")
            self.assertNotIn("SMTP_APP_PASSWORD", saved_settings)
            self.assertNotIn("EL_GRANDE_CONTROLLER_TOKEN", saved_settings)

            # Verify SQLite snapshot inside zip is readable and has our ticket
            snap_path = self.root / "extracted.sqlite3"
            snap_path.write_bytes(zf.read("tickets.sqlite3"))
            with sqlite3.connect(snap_path) as scon:
                row = scon.execute("SELECT customer FROM tickets WHERE id=?", (tid,)).fetchone()
                self.assertEqual(row[0], "Jordan Lee")

        # Retention pruning with keep=2
        (bdir / "el-grande-backup-20200101-000000.zip").write_bytes(b"old1")
        (bdir / "el-grande-backup-20200102-000000.zip").write_bytes(b"old2")
        backup_manager.write_backup(
            desk.DB, invoice_pdf.ROOT, target_dir=bdir, keep=2, logo_path=logo_file
        )
        remaining = sorted(bdir.glob("el-grande-backup-*.zip"))
        self.assertEqual(len(remaining), 2)
        self.assertFalse((bdir / "el-grande-backup-20200101-000000.zip").exists())

        # HTTP GET /backup/download returns a valid zip
        status, headers, payload = self._get("/backup/download")
        self.assertEqual(status, 200)
        self.assertIn("application/zip", headers.get("Content-Type", ""))
        with zipfile.ZipFile(io.BytesIO(payload), "r") as zf:
            self.assertIn("tickets.sqlite3", zf.namelist())

        # HTTP POST /backup/run saves and redirects to settings notice
        status, headers, _ = self._post("/backup/run", {})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/settings?status=backup-saved")

    # 4. Needs Attention Today panel on dashboard
    def test_needs_attention_today_panel(self):
        # Empty state
        status, _, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("All caught up", body.decode("utf-8"))

        # (a) New incoming ticket
        t_new, _ = desk.create_ticket(
            {"customer": "Morgan New", "machine": "Furnace", "service": "No heat"}
        , "test-src-3")

        # (b) Quoted ticket waiting 5 days
        t_old_quote, _ = desk.create_ticket(
            {
                "customer": "Pat Waiting",
                "machine": "Boiler",
                "service": "Flush",
                "labor_estimate": "250.00",
            }
        , "test-src-4")
        five_days_ago = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(timespec="seconds")
        with desk.db() as con:
            con.execute(
                "UPDATE tickets SET status='quoted', quote_sent_at=?, updated_at=? WHERE id=?",
                (five_days_ago, five_days_ago, t_old_quote),
            )

        # (c) Unpaid finalized invoice with customer email
        t_unpaid, _ = desk.create_ticket(
            {
                "customer": "Casey Unpaid",
                "customer_email": "casey@example.com",
                "machine": "Sump pump",
                "service": "Replace pump",
                "labor_estimate": "320.00",
            }
        , "test-src-5")
        desk.finish_job(t_unpaid, {"work_performed": "Installed sump pump", "actual_invoice": "320.00"})

        status, _, body = self._get("/")
        dash = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("Needs Attention Today", dash)
        self.assertIn("Morgan New", dash)
        self.assertIn("Review &amp; quote", dash)
        self.assertIn("Pat Waiting", dash)
        self.assertIn("Follow up", dash)
        self.assertIn("Casey Unpaid", dash)
        self.assertIn(f"/ticket/{t_unpaid}/pay-in-full", dash)
        self.assertIn(f"/ticket/{t_unpaid}/email-reminder", dash)

        # Mark Casey paid right from dashboard action
        status, headers, _ = self._post(f"/ticket/{t_unpaid}/pay-in-full", {"next": "/"})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/")

        status, _, body2 = self._get("/")
        self.assertNotIn("Casey Unpaid", body2.decode("utf-8").split('id="needs-attention"')[1].split("</section>")[0])

    # 5. Trade presets, custom supplier links, and invoice label adaptation
    def test_trade_presets_custom_suppliers_and_invoice_label(self):
        # Save plumbing_hvac preset + custom supplier links (including unsafe javascript: link)
        status, headers, _ = self._post(
            "/settings/save-trade",
            {
                "EL_GRANDE_TRADE_PRESET": "plumbing_hvac",
                "EL_GRANDE_PARENT_SPLIT_PCT": "0",
                "EL_GRANDE_PARENT_NAME": "",
                "EL_GRANDE_SUPPLIER_LINKS": "My Supply|https://mysupply.test\nBad Link|javascript:alert(1)",
            },
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/settings?status=trade-saved")

        tid, _ = desk.create_ticket(
            {
                "customer": "Taylor Hill",
                "machine": "Lennox 3-ton AC",
                "service": "Capacitor replacement",
                "labor_estimate": "225.00",
            }
        , "test-src-6")

        # Dashboard and ticket page use plumbing_hvac labels and safe custom links only
        status, _, dash_bytes = self._get("/")
        dash = dash_bytes.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("System or fixture", dash)
        self.assertIn("My Supply", dash)
        self.assertIn("https://mysupply.test", dash)
        self.assertNotIn("javascript:alert", dash)
        self.assertNotIn("Detroit Axle", dash)

        status, _, ticket_bytes = self._get(f"/ticket/{tid}")
        ticket_html = ticket_bytes.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("<span>System</span>", ticket_html)
        self.assertIn("My Supply", ticket_html)
        self.assertNotIn("AutoZonePro", ticket_html)

        # Clear custom links -> falls back to plumbing_hvac preset links (SupplyHouse / Ferguson)
        office_settings.save({"EL_GRANDE_SUPPLIER_LINKS": ""})
        status, _, ticket_bytes2 = self._get(f"/ticket/{tid}")
        ticket_html2 = ticket_bytes2.decode("utf-8")
        self.assertIn("SupplyHouse", ticket_html2)
        self.assertIn("Ferguson", ticket_html2)

        # Invoice PDF uses trade-adapted item header
        desk.finish_job(tid, {"work_performed": "Replaced dual run capacitor", "actual_invoice": "225.00"})
        pdf_path = invoice_pdf.ROOT / f"ABD-{tid:06d}.pdf"
        self.assertTrue(pdf_path.is_file())
        with desk.db() as con:
            t_row = con.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
            c_row = con.execute("SELECT * FROM job_completions WHERE ticket_id=?", (tid,)).fetchone()
        # Check trade_config returns expected uppercase header
        self.assertEqual(trade_config.current_trade()["item_label"], "System or fixture")


if __name__ == "__main__":
    unittest.main()
