"""Phase 1 end-to-end tests in the Phase 0 monitored synthetic installation."""
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from test_containment import Browser, IsolatedInstallation, MONITOR, PASSWORD


PREFS = dict(paper_capital_usd="456.78", core_asset="0.55", small_cap="0.25",
             combined_open="1.125", daily_loss="1.5", weekly_loss="3",
             review_drawdown="5", suspension_drawdown="10")


class IdentityTests(IsolatedInstallation):
    def test_fresh_database_migrations_foreign_keys_and_rollback(self):
        self.cli("migrate")
        self.cli("migrate")
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM owner").fetchone()[0], 0)
            db.execute("DROP TABLE preferences")
            db.execute("PRAGMA user_version=1")
            db.commit()
        self.cli("migrate")
        script = MONITOR + """
import sqlite3
from signalbridge_v2.storage import Store
store = Store()
try:
    with store.transaction() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute("DELETE FROM preferences")
        conn.execute("INSERT INTO sessions(owner_id, digest, created, last_seen, expires) VALUES (9,'fake',1,1,2)")
except sqlite3.IntegrityError:
    pass
else:
    raise AssertionError("foreign key not enforced")
with store.transaction() as conn:
    assert conn.execute("SELECT count(*) FROM preferences").fetchone()[0] == 1
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", script], cwd=self.work,
                       env=self.env, check=True)
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("PRAGMA user_version=99")
        self.cli("migrate", success=False)

    def test_no_public_registration_or_duplicate_setup(self):
        with self.running() as port:
            client = Browser(port)
            for path in ("/status", "/settings", "/security", "/activity", "/backups", "/"):
                self.assertIn(client.request(path)[0], (401, 303))
            for path in ("/settings", "/sessions/revoke", "/logout", "/backups"):
                self.assertIn(client.request(path, {})[0], (401, 403))
            for path in ("/signup", "/auth/google/start", "/restore"):
                self.assertEqual(client.request(path)[0], 404)
            client.request("/setup")
            data = {"code": "unissued", "password": PASSWORD, "confirm": PASSWORD}
            self.assertEqual(client.request("/setup", data)[0], 403)
            first, second = self.cli("bootstrap"), self.cli("bootstrap")
            self.assertEqual(client.request("/setup", dict(data, code=first))[0], 403)
            self.assertEqual(client.request("/setup", dict(data, code=second))[0], 303)
            other = Browser(port)
            other.request("/login")
            self.assertEqual(other.request("/setup", dict(data, code=second))[0], 409)
            self.cli("bootstrap", success=False)
            with closing(sqlite3.connect(self.database)) as db:
                hashes = db.execute("SELECT password_hash FROM owner").fetchall()
                self.assertEqual(len(hashes), 1)
                self.assertTrue(hashes[0][0].startswith("$argon2id$"))
            for secret in (PASSWORD, first, second):
                self.assertFalse(secret.encode() in self.database.read_bytes())

    def test_session_revocation_expiry_and_logout(self):
        with self.running() as port:
            a = self.setup_owner(port)
            b = Browser(port)
            code, _, headers = b.login()
            self.assertEqual(code, 303)
            cookies = " ".join(headers.get_all("Set-Cookie")).lower()
            self.assertIn("httponly", cookies)
            self.assertIn("samesite=strict", cookies)
            self.assertNotIn("domain=", cookies)
            with closing(sqlite3.connect(self.database)) as db:
                sid = db.execute("SELECT max(id) FROM sessions").fetchone()[0]
            self.assertEqual(a.request("/sessions/revoke", {"session_id": str(sid)})[0], 303)
            self.assertEqual(b.request("/status")[0], 401)
            b.login()
            with closing(sqlite3.connect(self.database)) as db:
                db.execute("UPDATE sessions SET expires=1 WHERE id=(SELECT max(id) FROM sessions)")
                db.commit()
            self.assertEqual(b.request("/status")[0], 401)
            a.request("/")
            old = Browser(port)
            old.cookies.load(a.cookies.output(header="", sep="; ").strip())
            self.assertEqual(a.request("/logout", {})[0], 303)
            self.assertEqual(old.request("/status")[0], 401)

    def test_login_throttle_survives_restart_and_audit_is_safe(self):
        with self.running() as port:
            client = self.setup_owner(port)
            outsider = Browser(port)
            for _ in range(5):
                code, text, _ = outsider.login("sensitive-test-canary")
                self.assertEqual(code, 401)
                self.assertNotIn("sensitive-test-canary", text)
            self.assertEqual(outsider.login()[0], 429)
            page = client.request("/activity")[1]
            self.assertIn("WAT", page)
            self.assertNotIn("sensitive-test-canary", page)
            self.assertIn("Login failed", page)
        with self.running() as port:
            self.assertEqual(Browser(port).login()[0], 429)
        self.assertFalse(b"sensitive-test-canary" in self.database.read_bytes())

    def test_csrf_origin_validation_and_no_reflection(self):
        with self.running() as port:
            client = self.setup_owner(port)
            self.assertEqual(client.request("/settings")[2]["Referrer-Policy"], "same-origin")
            self.assertEqual(client.request("/settings", PREFS, "null")[0], 403)
            other = Browser(port)
            other.login()
            other.request("/")
            self.assertEqual(client.request("/settings", dict(PREFS, csrf=other.csrf))[0], 403)
            self.assertEqual(client.request("/settings", PREFS, "https://foreign.invalid")[0], 403)
            self.assertEqual(client.request("/logout", {"csrf": ""})[0], 403)
            for changes in ({"execution_mode": "live"}, {"ai": "on"}, {"currency": "EUR"},
                            {"daily_loss": "NaN"}, {"combined_open": "0.2"},
                            {"paper_capital_usd": "1.001"}, {"weekly_loss": "0"},
                            {"small_cap": "1e2"}, {"review_drawdown": "12"},
                            {"core_asset": "private-marker-456"}):
                code, text, _ = client.request("/settings", {**PREFS, **changes})
                self.assertEqual(code, 422)
                self.assertNotIn("private-marker-456", text)
            self.assertEqual(json.loads(client.request("/status")[1])["paper_capital_usd"], "100.00")

    def test_decimal_settings_survive_restart_and_environment_reseed(self):
        with self.running() as port:
            a = self.setup_owner(port)
            self.assertEqual(a.request("/settings", PREFS)[0], 303)
        self.env["SIGNALBRIDGE_V2_PAPER_CAPITAL_USD"] = "999"
        with self.running() as port:
            a.port = port
            self.assertEqual(a.request("/status")[0],401)
            self.assertEqual(a.login()[0],303)
            status = json.loads(a.request("/status")[1])
            self.assertEqual(status["currency"], "USD")
            self.assertEqual(status["paper_capital_usd"], "456.78")
            self.assertEqual(status["risk_percent"]["combined_open"], "1.125")
            self.assertEqual(status["execution_mode"], "paper")
            self.assertIn("Settings updated", a.request("/activity")[1])

    def test_recovery_one_use_ends_all_sessions(self):
        with self.running() as port:
            client = self.setup_owner(port)
            ticket = self.cli("recover")
            reset = Browser(port)
            reset.request("/recover")
            data = dict(code=ticket, password=PASSWORD + "new", confirm=PASSWORD + "new")
            self.assertEqual(reset.request("/recover", data)[0], 303)
            self.assertEqual(client.request("/status")[0], 401)
            reset.request("/recover")
            self.assertEqual(reset.request("/recover", data)[0], 403)
            self.assertEqual(reset.login()[0], 401)
            self.assertEqual(reset.login(PASSWORD + "new")[0], 303)

    def test_restore_preserves_current_password_and_revokes_sessions(self):
        with self.running() as port:
            client = self.setup_owner(port)
            self.assertEqual(client.request("/backups", {"path": "../elsewhere"})[0], 422)
            self.assertEqual(client.request("/backups", {})[0], 303)
            root = self.database.parent / "backups"
            snapshot, = root.glob("*.json")
            self.assertNotIn("argon2", snapshot.read_text())
            self.assertNotIn(PASSWORD, snapshot.read_text())
            ticket = self.cli("recover")
            client.request("/recover")
            new = PASSWORD + "new"
            client.request("/recover", dict(code=ticket, password=new, confirm=new))
            self.assertEqual(client.login(new)[0], 303)
            client.request("/settings")
            self.assertEqual(client.request("/settings", PREFS)[0], 303)
        self.cli("restore", "../" + snapshot.name, success=False)
        self.cli("restore", snapshot.name)
        with self.running() as port:
            client.port = port
            self.assertEqual(client.request("/status")[0], 401)
            self.assertEqual(client.login()[0], 401)
            self.assertEqual(client.login(new)[0], 303)
            self.assertEqual(json.loads(client.request("/status")[1])["paper_capital_usd"], "100.00")
            self.assertIn("Backup restored", client.request("/activity")[1])
        snapshot.write_text("{}")
        self.cli("restore", snapshot.name, success=False)

    def test_restore_to_empty_database_requires_local_recovery(self):
        with self.running() as port:
            client = self.setup_owner(port)
            self.assertEqual(client.request("/settings", PREFS)[0], 303)
        name = self.cli("backup")
        self.database.rename(self.work / "original.sqlite3")
        self.cli("restore", name)
        self.cli("bootstrap", success=False)
        with self.running() as port:
            self.assertEqual(Browser(port).login()[0], 401)
            client = Browser(port)
            client.request("/recover")
            self.assertEqual(client.request("/recover", dict(
                code=self.cli("recover"), password=PASSWORD, confirm=PASSWORD))[0], 303)
            client.login()
            self.assertEqual(json.loads(client.request("/status")[1])["paper_capital_usd"], "456.78")

    def test_setup_race_only_one_owner_and_no_ticket_reuse(self):
        from concurrent.futures import ThreadPoolExecutor
        with self.running() as port:
            code = self.cli("bootstrap")
            browsers = [Browser(port), Browser(port)]
            for browser in browsers:
                browser.request("/setup")
            data = {"code": code, "password": PASSWORD, "confirm": PASSWORD}
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda browser: browser.request("/setup", data)[0], browsers))
            self.assertEqual(sorted(results), [303, 409])
            with closing(sqlite3.connect(self.database)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM owner").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM tickets").fetchone()[0], 0)

    def test_expired_codes_idle_timeout_and_login_csrf(self):
        with self.running() as port:
            user = Browser(port)
            user.request("/setup")
            code = self.cli("bootstrap")
            with closing(sqlite3.connect(self.database)) as db:
                db.execute("UPDATE tickets SET expires=0")
                db.commit()
            self.assertEqual(user.request("/setup", dict(code=code, password=PASSWORD,
                                                        confirm=PASSWORD))[0], 403)
            active = self.setup_owner(port)
            code = self.cli("recover")
            with closing(sqlite3.connect(self.database)) as db:
                db.execute("UPDATE tickets SET expires=0")
                db.execute("UPDATE sessions SET last_seen=last_seen-1801")
                db.commit()
            self.assertEqual(active.request("/status")[0], 401)
            user.request("/recover")
            self.assertEqual(user.request("/recover", dict(code=code, password=PASSWORD,
                                                          confirm=PASSWORD))[0], 403)
            user.request("/login")
            self.assertEqual(user.request("/login", dict(password=PASSWORD, csrf=""))[0], 403)
            self.assertEqual(user.request("/login", dict(password=PASSWORD), "null")[0], 403)
            self.assertEqual(user.login()[0], 303)

    def test_settings_log_only_known_fields_and_no_secret_values(self):
        with self.running() as port:
            a = self.setup_owner(port)
            self.assertEqual(a.request("/settings", PREFS)[0], 303)
            self.assertEqual(a.request("/settings", {**PREFS, "private-marker": "hidden"})[0], 422)
            text = a.request("/activity")[1]
            self.assertIn("Starting capital changed", text)
            self.assertNotIn("private-marker", text)
            self.assertNotIn("456.78", text)
            raw = self.database.read_bytes()
            self.assertFalse(a.cookies["sbv2_session"].value.encode() in raw)
            self.assertFalse(a.csrf.encode() in raw)

    def test_backup_cannot_overwrite_different_owner(self):
        with self.running() as port:
            self.setup_owner(port)
        name = self.cli("backup")
        self.database.rename(self.work / "first.sqlite3")
        with self.running() as port:
            second = self.setup_owner(port)
            self.assertEqual(second.request("/settings", PREFS)[0], 303)
        self.cli("restore", name, success=False)
        with self.running() as port:
            second.port = port
            self.assertEqual(second.request("/status")[0],401)
            self.assertEqual(second.login()[0],303)
            self.assertEqual(json.loads(second.request("/status")[1])["paper_capital_usd"], "456.78")
            self.assertIn("Restore rejected", second.request("/activity")[1])

    def test_unknown_database_and_hard_link_are_refused(self):
        self.database.parent.mkdir()
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("CREATE TABLE legacy (id INTEGER)")
        original = self.database.read_bytes()
        self.cli("migrate", success=False)
        self.assertTrue(original == self.database.read_bytes())
        self.database.rename(self.work / "foreign.sqlite3")
        self.cli("migrate")
        (self.work / "another.db").hardlink_to(self.database)
        self.cli("migrate", success=False)
