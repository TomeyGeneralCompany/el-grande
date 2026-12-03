"""Tests for hardware-bound one-time Ed25519 licensing and scripture Dead Man's Switch."""

from contextlib import closing
import http.client
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode

import desk
import job_reports
import license_guard
import office_settings
import owner_vault
import pos_store
import shop_ui
import staff_auth


class LicenseGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig_db = desk.DB
        self.orig_home_cfg = office_settings.HOME_CONFIG
        self.orig_env = dict(os.environ)
        self.orig_signals_fn = license_guard._collect_hardware_signals

        desk.DB = self.root / "desk.db"
        office_settings.HOME_CONFIG = self.root / "desk.env"
        os.environ["ABD_DB_PATH"] = str(desk.DB)
        os.environ["EL_GRANDE_LICENSE_FILE"] = str(self.root / "license.key")
        os.environ.pop("EL_GRANDE_REQUIRE_LICENSE", None)

        # Generate an ephemeral vendor Ed25519 keypair for this test run
        self.vendor_seed = secrets.token_bytes(32)
        self.vendor_pub = license_guard.ed25519_public_key(self.vendor_seed)
        os.environ["EL_GRANDE_VENDOR_PUBKEY_HEX"] = self.vendor_pub.hex()

        # Deterministic simulated machine A
        self.hw_machine_a = {
            "machine_id": "aaaa1111222233334444555566667777",
            "product_uuid": "11111111-2222-3333-4444-555555555555",
            "root_fs_uuid": "fs-uuid-machine-a",
            "mac": "aabbccddeeff",
            "arch": "x86_64",
        }
        self.hw_machine_b = {
            "machine_id": "bbbb9999888877776666555544443333",
            "product_uuid": "99999999-8888-7777-6666-555555555555",
            "root_fs_uuid": "fs-uuid-machine-b",
            "mac": "112233445566",
            "arch": "x86_64",
        }
        license_guard._collect_hardware_signals = lambda: dict(self.hw_machine_a)
        desk.init()

    def tearDown(self):
        license_guard._collect_hardware_signals = self.orig_signals_fn
        desk.DB = self.orig_db
        office_settings.HOME_CONFIG = self.orig_home_cfg
        os.environ.clear()
        os.environ.update(self.orig_env)
        self.tmp.cleanup()

    def test_ed25519_rfc8032_vector_and_tamper_rejection(self):
        # Official RFC 8032 Test Vector 1
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        pub = license_guard.ed25519_public_key(seed)
        self.assertEqual(pub.hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = license_guard.ed25519_sign(seed, b"")
        self.assertEqual(
            sig.hex(),
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        )
        self.assertTrue(license_guard.ed25519_verify(pub, b"", sig))
        self.assertFalse(license_guard.ed25519_verify(pub, b"x", sig))

    def test_covenant_scripture_dead_mans_switch_across_all_modules(self):
        ok, digest, broken = license_guard.verify_covenant_integrity()
        self.assertTrue(ok)
        self.assertEqual(broken, [])
        self.assertEqual(digest, license_guard.EXPECTED_COVENANT_SHA256)

        # Simulate an AI clone or pirate deleting/pruning a single Bible verse in ANY core module
        orig_anchor = pos_store._COVENANT_ANCHOR
        try:
            pos_store._COVENANT_ANCHOR = "pruned by clone"
            ok2, _d2, broken2 = license_guard.verify_covenant_integrity()
            self.assertFalse(ok2)
            self.assertIn("pos_store", broken2)

            guard = license_guard.check_runtime_guard()
            self.assertFalse(guard["allowed"])
            self.assertEqual(guard["code"], "ERR-INTEGRITY-ANCHOR")
            # Activation MUST be disabled when source integrity itself is tampered
            self.assertFalse(guard["allow_activation"])

            # Legal lockout notice cites relevant U.S. laws, purchase URL, and support phone
            lockout_html = license_guard.render_lockout_page(guard)
            self.assertIn("UNLICENSED OR PIRATED COPY DETECTED", lockout_html)
            self.assertIn("17 U.S.C.", lockout_html)
            self.assertIn("1201", lockout_html)
            self.assertIn("1202", lockout_html)
            self.assertIn(license_guard.DEFAULT_PURCHASE_URL, lockout_html)
            self.assertIn(license_guard.DEFAULT_SUPPORT_PHONE, lockout_html)
            self.assertIn("ERR-INTEGRITY-ANCHOR", lockout_html)
            self.assertNotIn("action=\"/license/activate\"", lockout_html)
        finally:
            pos_store._COVENANT_ANCHOR = orig_anchor

    def test_hardware_lock_prevents_flash_drive_copy_to_another_pc(self):
        mid_a = license_guard.machine_id()
        self.assertRegex(mid_a, r"^ELG-HW-[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}$")

        # Vendor mints a $99.99 one-time hardware-bound license key for Machine A
        key_a = license_guard.mint_license_key(
            self.vendor_seed.hex(),
            target_machine_id=mid_a,
            licensee="Mike's Diesel Shop",
            order_id="ORD-9999",
        )
        with closing(desk.db()) as con, con:
            payload = license_guard.activate_license(con, key_a)
            self.assertEqual(payload["licensee"], "Mike's Diesel Shop")
            self.assertEqual(payload["machine_id"], mid_a)
            guard_a = license_guard.check_runtime_guard(con)
            self.assertTrue(guard_a["allowed"])
            self.assertEqual(guard_a["code"], "OK")

        # Now copy the DB + license.key onto a flash drive and run on Machine B!
        license_guard._collect_hardware_signals = lambda: dict(self.hw_machine_b)
        mid_b = license_guard.machine_id()
        self.assertNotEqual(mid_a, mid_b)

        with closing(desk.db()) as con:
            guard_b = license_guard.check_runtime_guard(con)
            self.assertFalse(guard_b["allowed"])
            self.assertEqual(guard_b["code"], "ERR-HW-MISMATCH")
            self.assertIn(mid_a, guard_b["reason"])
            self.assertIn(mid_b, guard_b["reason"])
            # Legitimate hardware transfer can re-activate with a newly issued key for Machine B
            self.assertTrue(guard_b["allow_activation"])

        # Forged key with wrong private key is rejected
        attacker_seed = secrets.token_bytes(32)
        forged_key = license_guard.mint_license_key(
            attacker_seed.hex(),
            target_machine_id=mid_b,
            licensee="Pirate Shop",
        )
        res_forged = license_guard.verify_license_key(forged_key)
        self.assertFalse(res_forged["ok"])
        self.assertEqual(res_forged["code"], "ERR-LICENSE-FORGED")

    def test_http_commercial_activation_lockout_and_dead_mans_switch(self):
        self.assertFalse(staff_auth.can_access("manager", "GET", "/license"))
        self.assertTrue(staff_auth.can_access("owner", "GET", "/license"))

        os.environ["EL_GRANDE_REQUIRE_LICENSE"] = "1"
        os.environ["EL_GRANDE_PURCHASE_URL"] = "https://shop.tomeygeneral.com/buy"
        os.environ["EL_GRANDE_SUPPORT_PHONE"] = "(231) 555-7777"

        server = desk.ThreadingHTTPServer(("127.0.0.1", 0), desk.Handler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            def req(method, path, form=None):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                headers = {"Host": f"127.0.0.1:{port}"}
                body = None
                if method == "POST":
                    headers["Origin"] = f"http://127.0.0.1:{port}"
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                    body = urlencode(form or {}).encode("utf-8")
                conn.request(method, path, body=body, headers=headers)
                resp = conn.getresponse()
                data = resp.read().decode("utf-8", errors="replace")
                conn.close()
                return resp.status, data

            # 1. Unactivated commercial build locks out dashboard with 403 + purchase URL + phone
            st, html_body = req("GET", "/")
            self.assertEqual(st, 403)
            self.assertIn("ERR-UNACTIVATED", html_body)
            self.assertIn("https://shop.tomeygeneral.com/buy", html_body)
            self.assertIn("(231) 555-7777", html_body)
            self.assertIn("17 U.S.C.", html_body)

            # 2. Submitting a forged license key stays locked out (403)
            st, html_body = req("POST", "/license/activate", {"license_key": "ELG1.ZmFrZQ.ZmFrZQ"})
            self.assertEqual(st, 403)
            self.assertIn("ERR-LICENSE-FORGED", html_body)

            # 3. Activating a valid hardware-bound license key for Machine A unlocks the app!
            mid_a = license_guard.machine_id()
            valid_key = license_guard.mint_license_key(
                self.vendor_seed.hex(),
                target_machine_id=mid_a,
                licensee="Devoll Repair",
                order_id="ORD-101",
            )
            st, _ = req("POST", "/license/activate", {"license_key": valid_key})
            self.assertEqual(st, 303)

            st, dash_html = req("GET", "/")
            self.assertEqual(st, 200)
            self.assertIn("El Grande", dash_html)

            st, lic_html = req("GET", "/license")
            self.assertEqual(st, 200)
            self.assertIn("Devoll Repair", lic_html)
            self.assertIn(mid_a, lic_html)

            # 4. Simulate flash-drive copy to Machine B -> immediate 403 pirated/mismatch lockout!
            license_guard._collect_hardware_signals = lambda: dict(self.hw_machine_b)
            st, locked_html = req("GET", "/")
            self.assertEqual(st, 403)
            self.assertIn("ERR-HW-MISMATCH", locked_html)
            self.assertIn("UNLICENSED OR PIRATED COPY DETECTED", locked_html)

            # 5. Restore Machine A, then trip Scripture Dead Man's Switch -> 403 lockout even with valid license!
            license_guard._collect_hardware_signals = lambda: dict(self.hw_machine_a)
            orig_verse = shop_ui._COVENANT_ANCHOR
            try:
                shop_ui._COVENANT_ANCHOR = ""
                st, dms_html = req("GET", "/")
                self.assertEqual(st, 403)
                self.assertIn("ERR-INTEGRITY-ANCHOR", dms_html)
                self.assertIn("17 U.S.C.", dms_html)
                self.assertIn("Integrity Lockout Active", dms_html)
            finally:
                shop_ui._COVENANT_ANCHOR = orig_verse
        finally:
            server.shutdown()
            server.server_close()

    def test_offline_vendor_cli_tool(self):
        tool = Path(__file__).resolve().parents[2] / "tools" / "el_grande_license_tool.py"
        seed_file = self.root / "vendor.seed"
        r1 = subprocess.run(
            [sys.executable, str(tool), "--seed-file", str(seed_file), "--init-keys"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("PUBLIC KEY HEX", r1.stdout)
        pub_hex = r1.stdout.strip().splitlines()[-1].strip()
        self.assertEqual(len(pub_hex), 64)

        mid = license_guard.machine_id()
        r2 = subprocess.run(
            [
                sys.executable, str(tool),
                "--seed-file", str(seed_file),
                "--mint",
                "--machine-id", mid,
                "--customer", "CLI Test Buyer",
                "--order", "ORD-555",
            ],
            capture_output=True, text=True, check=True,
        )
        minted = r2.stdout.strip()
        self.assertTrue(minted.startswith("ELG1."))

        r3 = subprocess.run(
            [
                sys.executable, str(tool),
                "--verify", minted,
                "--machine-id", mid,
                "--pubkey-hex", pub_hex,
            ],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("'ok': True", r3.stdout)


if __name__ == "__main__":
    unittest.main()
