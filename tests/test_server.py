from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import server


class LiveServerTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        (self.dist / "index.html").write_text("<h1>Delco Outdoor</h1>", encoding="utf-8")
        self.services = self.root / "data" / "services.json"
        self.services.parent.mkdir()
        self.services.write_text(json.dumps([{"slug": "landscaping"}]), encoding="utf-8")
        self.db_path = self.services.parent / "leads.sqlite3"
        self.httpd = server.create_server(
            host="127.0.0.1",
            port=0,
            static_dir=self.dist,
            db_path=self.db_path,
            services_path=self.services,
        )
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.host, self.port = self.httpd.server_address

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.temp_dir.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(self.host, self.port, timeout=3)
        request_headers = dict(headers or {})
        if body is not None and not isinstance(body, (bytes, str)):
            body = json.dumps(body)
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        raw = response.read()
        result = (response.status, dict(response.getheaders()), raw)
        connection.close()
        return result

    def valid_lead(self, **changes):
        lead = {
            "name": "Test Homeowner",
            "email": "homeowner@example.com",
            "phone": "+1 (610) 555-0123",
            "description": "I would like a quote for a backyard patio.",
            "service": "landscaping",
            "budget": "5000-15000",
            "zip": "19008",
            "timeline": "1-3-months",
            "owner": "yes",
            "consent": True,
        }
        lead.update(changes)
        return lead

    def post_json(self, lead, headers=None):
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        return self.request("POST", "/api/leads", lead, request_headers)

    def test_requested_budget_ranges_are_accepted(self):
        for value in ('under-2500', '2500-10000', '10000-25000', '25000-50000', '50000-plus'):
            with self.subTest(value=value):
                status, _, raw = self.post_json(self.valid_lead(budget=value))
                self.assertEqual(201, status, raw)

    def test_valid_post_persists_private_local_lead(self):
        status, headers, raw = self.post_json(self.valid_lead())

        self.assertEqual(201, status)
        self.assertEqual("application/json; charset=utf-8", headers["Content-Type"])
        payload = json.loads(raw)
        self.assertIs(True, payload["ok"])
        self.assertIn("stored locally", payload["message"].lower())
        self.assertIn("not been sent or distributed", payload["message"].lower())
        self.assertEqual("new", payload["status"])
        self.assertIsInstance(payload["id"], int)
        self.assertGreaterEqual(len(payload["receipt"]), 32)
        self.assertEqual(payload["created_at"], payload["updated_at"])
        self.assertNotIn("Access-Control-Allow-Origin", headers)

        with closing(sqlite3.connect(self.db_path)) as connection:
            row = connection.execute(
                "SELECT name, email, phone, description, service, budget, zip, "
                "timeline, owner, consent, status, created_at, updated_at FROM leads"
            ).fetchone()
        self.assertEqual(
            (
                "Test Homeowner", "homeowner@example.com", "+1 (610) 555-0123",
                "I would like a quote for a backyard patio.", "landscaping",
                "5000-15000", "19008", "1-3-months", "yes", 1, "new",
                payload["created_at"], payload["updated_at"],
            ),
            row,
        )
        self.assertEqual(0o600, os.stat(self.db_path).st_mode & 0o777)

    def test_lead_status_get_requires_receipt_and_exposes_no_form_data(self):
        _, _, created_raw = self.post_json(self.valid_lead())
        created = json.loads(created_raw)

        status, headers, raw = self.request(
            "GET", f"/api/leads/{created['id']}?receipt={created['receipt']}"
        )

        self.assertEqual(200, status)
        self.assertEqual("application/json; charset=utf-8", headers["Content-Type"])
        result = json.loads(raw)
        self.assertIs(True, result["ok"])
        self.assertEqual(created["id"], result["id"])
        self.assertEqual("new", result["status"])
        self.assertEqual(created["created_at"], result["created_at"])
        self.assertEqual(created["updated_at"], result["updated_at"])
        self.assertNotIn("name", result)
        self.assertNotIn("email", result)
        self.assertNotIn("description", result)

    def test_status_get_rejects_missing_or_wrong_receipt_and_never_lists_leads(self):
        _, _, created_raw = self.post_json(self.valid_lead())
        lead_id = json.loads(created_raw)["id"]

        for path in (
            f"/api/leads/{lead_id}",
            f"/api/leads/{lead_id}?receipt=wrong",
            f"/api/leads/{lead_id}?receipt=wrong&receipt=also-wrong",
            "/api/leads",
            "/api/leads/",
        ):
            with self.subTest(path=path):
                status, _, raw = self.request("GET", path)
                self.assertEqual(404, status)
                self.assertIs(False, json.loads(raw)["ok"])

    def test_post_requires_exact_json_fields(self):
        missing = self.valid_lead()
        del missing["phone"]
        extra = self.valid_lead(unexpected="not allowed")

        for lead in (missing, extra, ["not", "an", "object"]):
            with self.subTest(lead=lead):
                status, _, raw = self.post_json(lead)
                self.assertEqual(400, status)
                self.assertIs(False, json.loads(raw)["ok"])

        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0])

    def test_post_validates_text_fields_lengths_and_consent(self):
        invalid_changes = (
            {"name": ""}, {"name": "x" * 121}, {"name": 42},
            {"name": "Bad\nName"},
            {"email": "not-an-email"}, {"email": "a@ example.com"},
            {"email": "x" * 245 + "@example.com"}, {"email": None},
            {"phone": "123"}, {"phone": "not a phone"}, {"phone": 6105550123},
            {"description": "short"}, {"description": "x" * 5001},
            {"description": None},
            {"zip": "1234"}, {"zip": "123456"}, {"zip": "1900A"},
            {"zip": 19008},
            {"consent": False}, {"consent": "true"}, {"consent": 1},
        )

        for changes in invalid_changes:
            with self.subTest(changes=changes):
                status, _, raw = self.post_json(self.valid_lead(**changes))
                self.assertEqual(400, status)
                result = json.loads(raw)
                self.assertIs(False, result["ok"])
                self.assertIsInstance(result["message"], str)

    def test_post_rejects_service_not_in_local_catalog(self):
        status, _, raw = self.post_json(self.valid_lead(service="not-a-real-service"))

        self.assertEqual(400, status)
        self.assertIs(False, json.loads(raw)["ok"])
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0])

    def test_unavailable_service_catalog_fails_closed_without_storing(self):
        self.services.unlink()

        status, _, raw = self.post_json(self.valid_lead())

        self.assertEqual(503, status)
        result = json.loads(raw)
        self.assertIs(False, result["ok"])
        self.assertIn("unavailable", result["message"].lower())
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0])

    def test_reserved_not_sure_is_rejected_if_not_a_catalog_service(self):
        status, _, raw = self.post_json(self.valid_lead(service="not-sure"))
        self.assertEqual(400, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_single_character_name_is_accepted_by_form_contract(self):
        status, _, raw = self.post_json(self.valid_lead(name="A"))
        self.assertEqual(201, status)
        self.assertIs(True, json.loads(raw)["ok"])

    def test_generated_form_contract_values_and_boundaries_are_accepted(self):
        lead = self.valid_lead(
            name="N" * 120,
            phone="",
            description="D" * 20,
            service="landscaping",
            budget="under-5000",
            timeline="as-soon-as-possible",
            owner="no",
        )

        status, _, raw = self.post_json(lead)

        self.assertEqual(201, status)
        self.assertIs(True, json.loads(raw)["ok"])

    def test_post_rejects_unknown_budget_timeline_and_owner_categories(self):
        for changes in (
            {"budget": "one million dollars"},
            {"budget": "x" * 101},
            {"timeline": "yesterday"},
            {"timeline": "x" * 101},
            {"owner": "maybe"},
            {"owner": "x" * 101},
        ):
            with self.subTest(changes=changes):
                status, _, raw = self.post_json(self.valid_lead(**changes))
                self.assertEqual(400, status)
                self.assertIs(False, json.loads(raw)["ok"])

    def test_post_rejects_non_json_content_types(self):
        body = json.dumps(self.valid_lead())
        for content_type in ("text/plain", "application/x-www-form-urlencoded", ""):
            with self.subTest(content_type=content_type):
                status, _, raw = self.request(
                    "POST", "/api/leads", body, {"Content-Type": content_type}
                )
                self.assertEqual(415, status)
                self.assertIs(False, json.loads(raw)["ok"])

    def test_post_rejects_oversized_request_before_parsing(self):
        status, _, raw = self.request(
            "POST", "/api/leads", b"x" * 16385,
            {"Content-Type": "application/json"},
        )

        self.assertEqual(413, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_cross_origin_post_is_rejected(self):
        for origin in ("https://evil.example", "http://localhost:9999", "null"):
            with self.subTest(origin=origin):
                status, headers, raw = self.post_json(
                    self.valid_lead(), {"Origin": origin}
                )
                self.assertEqual(403, status)
                self.assertIs(False, json.loads(raw)["ok"])
                self.assertNotIn("Access-Control-Allow-Origin", headers)
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0])

    def test_host_header_dns_rebinding_is_rejected_even_on_static_pages(self):
        status, _, raw = self.request("GET", "/", headers={"Host": f"attacker.example:{self.port}"})
        self.assertEqual(403, status)
        self.assertNotIn(b"Delco Outdoor", raw)

    def test_static_file_boundary_prevents_listing_traversal_and_symlink_escape(self):
        (self.dist / "empty").mkdir()
        (self.root / "secret.txt").write_text("private-secret", encoding="utf-8")
        (self.dist / "escape.txt").symlink_to(self.root / "secret.txt")
        for path in (
            "/empty/", "/../secret.txt", "/%2e%2e/secret.txt",
            "/escape.txt", "/../data/leads.sqlite3",
        ):
            with self.subTest(path=path):
                status, _, raw = self.request("GET", path)
                self.assertEqual(404, status)
                self.assertNotIn(b"private-secret", raw)
        status, _, raw = self.request("GET", "/")
        self.assertEqual(200, status)
        self.assertIn(b"Delco Outdoor", raw)

    def test_server_refuses_non_loopback_binding_and_private_db_parent(self):
        with self.assertRaises(ValueError):
            server.create_server(host="0.0.0.0", port=0, static_dir=self.dist,
                                 db_path=self.db_path, services_path=self.services)
        self.assertEqual(0o700, os.stat(self.db_path.parent).st_mode & 0o777)

    def test_repeated_submission_is_deduplicated_with_fresh_receipt(self):
        first = json.loads(self.post_json(self.valid_lead())[2])
        status, _, raw = self.post_json(self.valid_lead())
        second = json.loads(raw)

        self.assertEqual(200, status)
        self.assertIs(True, second["ok"])
        self.assertEqual(first["id"], second["id"])
        self.assertIn("duplicate", second["message"].lower())
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0])
        old_status = self.request(
            "GET", f"/api/leads/{first['id']}?receipt={first['receipt']}"
        )[0]
        new_status = self.request(
            "GET", f"/api/leads/{first['id']}?receipt={second['receipt']}"
        )[0]
        self.assertEqual(404, old_status)
        self.assertEqual(200, new_status)

    def test_cli_starts_live_server_on_loopback(self):
        process = subprocess.Popen(
            [sys.executable, str(Path(server.__file__).resolve()),
             "--root", str(self.root), "--port", str(self.port + 1)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            for _ in range(50):
                if process.poll() is not None:
                    break
                try:
                    connection = http.client.HTTPConnection("127.0.0.1", self.port + 1, timeout=0.2)
                    connection.request("GET", "/")
                    response = connection.getresponse()
                    body = response.read()
                    connection.close()
                    self.assertEqual(200, response.status)
                    self.assertIn(b"Delco Outdoor", body)
                    break
                except OSError:
                    time.sleep(0.02)
            else:
                self.fail("CLI server did not start")
            self.assertIsNone(process.poll(), "CLI server exited before serving")
        finally:
            process.terminate()
            process.communicate(timeout=5)

    def test_storage_failure_returns_json_failure(self):
        self.db_path.unlink()
        self.db_path.mkdir()
        status, _, raw = self.post_json(self.valid_lead())
        self.assertEqual(503, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_index_htm_symlink_escape_is_not_served(self):
        folder = self.dist / "other"
        folder.mkdir()
        secret = self.root / "secret.txt"
        secret.write_text("private-secret", encoding="utf-8")
        (folder / "index.htm").symlink_to(secret)
        status, _, raw = self.request("GET", "/other/")
        self.assertEqual(404, status)
        self.assertNotIn(b"private-secret", raw)

    def test_duplicate_json_keys_are_rejected(self):
        body = json.dumps(self.valid_lead())[:-1] + ', "consent": true}'
        status, _, raw = self.request(
            "POST", "/api/leads", body, {"Content-Type": "application/json"}
        )
        self.assertEqual(400, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_script_like_input_never_appears_in_any_http_response(self):
        marker = '<script>alert("test-unsafe")</script>'
        lead = self.valid_lead(description="Project details: " + marker)
        status, _, raw = self.post_json(
            lead, {"Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin"}
        )
        self.assertEqual(201, status)
        self.assertNotIn(marker.encode(), raw)
        result = json.loads(raw)
        _, headers, raw = self.request("GET", f"/api/leads/{result['id']}?receipt={result['receipt']}")
        self.assertEqual("no-referrer", headers.get("Referrer-Policy"))
        self.assertNotIn(marker.encode(), raw)
        _, _, raw = self.request("GET", "/")
        self.assertNotIn(marker.encode(), raw)
        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertIn(marker, connection.execute("SELECT description FROM leads").fetchone()[0])

    def test_malformed_unicode_returns_json_failure_without_disconnect(self):
        status, _, raw = self.post_json(self.valid_lead(name="valid\ud800name"))
        self.assertEqual(400, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_status_lookup_rejects_out_of_range_id_without_disconnect(self):
        status, _, raw = self.request("GET", "/api/leads/99999999999999999999999?receipt=wrong")
        self.assertEqual(404, status)
        self.assertIs(False, json.loads(raw)["ok"])

    def test_status_lookup_returns_json_failure_when_storage_is_unavailable(self):
        self.db_path.unlink()
        self.db_path.mkdir()
        status, _, raw = self.request("GET", "/api/leads/1?receipt=wrong")
        self.assertEqual(503, status)
        self.assertIs(False, json.loads(raw)["ok"])


if __name__ == "__main__":
    unittest.main()
