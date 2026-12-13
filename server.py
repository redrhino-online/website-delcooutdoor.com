#!/usr/bin/env python3
"""Local-only demo server for Delco Outdoor lead capture."""

from contextlib import closing
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit


FORM_FIELDS = (
    "name", "email", "phone", "description", "service", "budget",
    "zip", "timeline", "owner", "consent",
)
BASE_DIR = Path(__file__).resolve().parent

BUDGET_ALIASES = {
    "under-2500": "under-2500",
    "2500-10000": "2500-10000",
    "10000-25000": "10000-25000",
    "25000-50000": "25000-50000",
    "50000-plus": "50000-plus",
    "under-5000": "under-5000",
    "under $5,000": "under-5000",
    "5000-15000": "5000-15000",
    "$5,000-$15,000": "5000-15000",
    "15000-35000": "15000-35000",
    "$15,000-$35,000": "15000-35000",
    "35000-75000": "35000-75000",
    "$35,000-$75,000": "35000-75000",
    "75000-plus": "75000-plus",
    "$75,000+": "75000-plus",
    "not-sure": "not-sure",
    "not established": "not-sure",
}
TIMELINE_ALIASES = {
    "as-soon-as-possible": "as-soon-as-possible",
    "as soon as possible": "as-soon-as-possible",
    "asap": "as-soon-as-possible",
    "1-3-months": "1-3-months",
    "within 1-3 months": "1-3-months",
    "3-6-months": "3-6-months",
    "within 3-6 months": "3-6-months",
    "6-plus-months": "6-plus-months",
    "more than 6 months away": "6-plus-months",
    "exploring": "exploring",
    "just exploring": "exploring",
}
OWNER_ALIASES = {
    "yes": "yes",
    "owner": "yes",
    "property owner": "yes",
    "no": "no",
    "renter": "no",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def normalize_category(value, aliases):
    key = re.sub(r"\s+", " ", value.strip().lower()).replace("–", "-").replace("—", "-")
    if len(key) > 100 or key not in aliases:
        raise ValueError("Unknown form category")
    return aliases[key]


def validate_lead(lead):
    if not isinstance(lead, dict) or set(lead) != set(FORM_FIELDS):
        raise ValueError("Expected exactly the lead form fields")
    for field in FORM_FIELDS[:-1]:
        if type(lead[field]) is not str:
            raise ValueError(f"{field} must be text")
    if lead["consent"] is not True:
        raise ValueError("Consent must be true")

    cleaned = {field: lead[field].strip() for field in FORM_FIELDS[:-1]}
    cleaned["budget"] = normalize_category(cleaned["budget"], BUDGET_ALIASES)
    cleaned["timeline"] = normalize_category(cleaned["timeline"], TIMELINE_ALIASES)
    cleaned["owner"] = normalize_category(cleaned["owner"], OWNER_ALIASES)
    if not 1 <= len(cleaned["name"]) <= 120:
        raise ValueError("Invalid name length")
    if any(ord(character) < 32 or ord(character) == 127 for character in cleaned["name"]):
        raise ValueError("Invalid name characters")
    if not 3 <= len(cleaned["email"]) <= 254 or not re.fullmatch(
        r"[^\s@]+@[^\s@]+\.[^\s@]+", cleaned["email"]
    ):
        raise ValueError("Invalid email")
    phone = cleaned["phone"]
    if phone and (len(phone) > 40 or not re.fullmatch(r"[0-9+().\-\s xX]+", phone)):
        raise ValueError("Invalid phone")
    if phone and not 7 <= sum(character.isdigit() for character in phone) <= 20:
        raise ValueError("Invalid phone digit count")
    if not 20 <= len(cleaned["description"]) <= 3000:
        raise ValueError("Invalid description length")
    if any(
        (ord(character) < 32 and character not in "\n\r\t") or ord(character) == 127
        for character in cleaned["description"]
    ):
        raise ValueError("Invalid description characters")
    if not re.fullmatch(r"[0-9]{5}", cleaned["zip"]):
        raise ValueError("Invalid ZIP code")
    cleaned["consent"] = True
    return cleaned


def load_service_slugs(path):
    with open(path, "r", encoding="utf-8") as catalog_file:
        catalog = json.load(catalog_file)
    if isinstance(catalog, dict):
        catalog = catalog["services"]
    slugs = set()
    for service in catalog:
        slug = service if isinstance(service, str) else service["slug"]
        if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError("Invalid service catalog")
        slugs.add(slug)
    return slugs


class LeadHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, static_dir, db_path, services_path):
        self.static_dir = str(Path(static_dir).resolve())
        self.db_path = Path(db_path)
        self.services_path = Path(services_path)
        if self.db_path.resolve().is_relative_to(Path(self.static_dir)):
            raise ValueError("Database must be outside the static site")
        self._initialize_database()
        super().__init__(address, handler)

    def _initialize_database(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.db_path.parent, 0o700)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.db_path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Database must be a regular file")
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    receipt_hash TEXT NOT NULL,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    description TEXT NOT NULL,
                    service TEXT NOT NULL,
                    budget TEXT NOT NULL,
                    zip TEXT NOT NULL,
                    timeline TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    consent INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
        os.chmod(self.db_path, 0o600)


class LeadRequestHandler(SimpleHTTPRequestHandler):
    server_version = "DelcoLocalDemo/1.0"

    def __init__(self, request, client_address, server):
        super().__init__(
            request, client_address, server, directory=server.static_dir
        )

    def parse_request(self):
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host", [])
        allowed_hosts = {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        }
        if self.server.server_port == 80:
            allowed_hosts.update({"127.0.0.1", "localhost"})
        if len(hosts) != 1 or hosts[0].lower() not in allowed_hosts:
            self.close_connection = True
            self.send_json(403, {"ok": False, "message": "Invalid local host."})
            return False
        return True

    def log_message(self, format, *args):
        # Do not log lead data, query strings, or status-retrieval receipts.
        pass

    def send_json(self, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/api/leads":
            self.send_json(404, {"ok": False, "message": "Not found."})
            return
        host = self.headers.get("Host", "")
        origins = self.headers.get_all("Origin", [])
        fetch_site = self.headers.get("Sec-Fetch-Site", "")
        if (
            len(origins) > 1
            or (origins and origins[0].lower() != f"http://{host.lower()}")
            or fetch_site.lower() not in ("", "same-origin", "none")
        ):
            self.close_connection = True
            self.send_json(403, {"ok": False, "message": "Cross-origin request rejected."})
            return
        if self.headers.get_content_type() != "application/json" or (
            self.headers.get_content_charset() not in (None, "utf-8")
        ):
            self.close_connection = True
            self.send_json(415, {
                "ok": False, "message": "Content-Type must be application/json.",
            })
            return
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
            self.close_connection = True
            self.send_json(400, {"ok": False, "message": "A single Content-Length is required."})
            return
        length_header = self.headers.get("Content-Length")
        if not re.fullmatch(r"[0-9]{1,10}", length_header):
            self.close_connection = True
            self.send_json(400, {"ok": False, "message": "Invalid Content-Length."})
            return
        length = int(length_header)
        if length > 16384:
            self.close_connection = True
            self.send_json(413, {"ok": False, "message": "Request is too large."})
            return
        try:
            lead = json.loads(self.rfile.read(length).decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
            lead = validate_lead(lead)
            try:
                service_slugs = load_service_slugs(self.server.services_path)
            except (OSError, KeyError, TypeError, ValueError):
                self.send_json(503, {
                    "ok": False,
                    "message": "Service catalog unavailable; lead was not stored.",
                })
                return
            if lead["service"] not in service_slugs:
                raise ValueError("Unknown service")
            now = utc_now()
            cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(timespec="seconds").replace("+00:00", "Z")
            receipt = secrets.token_urlsafe(32)
            receipt_hash = hashlib.sha256(receipt.encode("ascii")).hexdigest()
            values = tuple(lead[field] for field in FORM_FIELDS[:-1]) + (1,)
            with closing(sqlite3.connect(self.server.db_path)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                with connection:
                    previous = connection.execute(
                        "SELECT id, status, created_at FROM leads WHERE "
                        + " AND ".join(f"{field} = ?" for field in FORM_FIELDS)
                        + " AND created_at >= ? ORDER BY id DESC LIMIT 1",
                        (*values, cutoff),
                    ).fetchone()
                    if previous:
                        lead_id, lead_status, created_at = previous
                        connection.execute(
                            "UPDATE leads SET receipt_hash = ?, updated_at = ? WHERE id = ?",
                            (receipt_hash, now, lead_id),
                        )
                    else:
                        cursor = connection.execute(
                            """
                            INSERT INTO leads (
                                receipt_hash, name, email, phone, description, service,
                                budget, zip, timeline, owner, consent, status,
                                created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
                            """,
                            (receipt_hash, *values, now, now),
                        )
                        lead_id = cursor.lastrowid
                        lead_status = "new"
                        created_at = now
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
            self.send_json(400, {"ok": False, "message": "Invalid lead submission."})
            return
        except sqlite3.Error:
            self.send_json(503, {"ok": False, "message": "Local storage unavailable; lead was not saved."})
            return

        self.send_json(200 if previous else 201, {
            "ok": True,
            "id": lead_id,
            "receipt": receipt,
            "status": lead_status,
            "created_at": created_at,
            "updated_at": now,
            "message": (
                "Duplicate submission already stored locally; it has not been sent or distributed."
                if previous else
                "Lead stored locally for this demo; it has not been sent or distributed."
            ),
        })

    def list_directory(self, path):
        self.send_error(404, "Not found")
        return None

    def send_head(self):
        try:
            decoded = unquote(urlsplit(self.path).path, errors="strict")
            if "\\" in decoded or any(part in (".", "..") for part in decoded.split("/")):
                raise ValueError
            root = Path(self.server.static_dir)
            target = (root / decoded.lstrip("/")).resolve()
            if not target.is_relative_to(root):
                raise ValueError
            if target.is_dir():
                for index_name in ("index.html", "index.htm"):
                    index = (target / index_name).resolve()
                    if not index.is_relative_to(root):
                        raise ValueError
        except (OSError, ValueError, UnicodeError):
            self.send_error(404, "Not found")
            return None
        return super().send_head()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/api/leads", "/api/leads/"):
            self.send_json(404, {"ok": False, "message": "Lead not found."})
            return
        if not path.startswith("/api/leads/"):
            super().do_GET()
            return
        try:
            lead_id = int(path.removeprefix("/api/leads/"))
            if not 1 <= lead_id <= 2**63 - 1:
                raise ValueError
            query = parse_qs(urlsplit(self.path).query)
            if set(query) != {"receipt"} or len(query["receipt"]) != 1:
                raise ValueError
            receipt = query["receipt"][0]
            receipt_hash = hashlib.sha256(receipt.encode("ascii")).hexdigest()
            with closing(sqlite3.connect(self.server.db_path)) as connection:
                row = connection.execute(
                    "SELECT receipt_hash, status, created_at, updated_at "
                    "FROM leads WHERE id = ?",
                    (lead_id,),
                ).fetchone()
            if row is None or not hmac.compare_digest(row[0], receipt_hash):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError, UnicodeEncodeError):
            self.send_json(404, {"ok": False, "message": "Lead not found."})
            return
        except sqlite3.Error:
            self.send_json(503, {"ok": False, "message": "Local storage unavailable."})
            return
        self.send_json(200, {
            "ok": True,
            "id": lead_id,
            "status": row[1],
            "created_at": row[2],
            "updated_at": row[3],
            "message": "Local lead status only; no delivery or distribution is implied.",
        })


def create_server(host="127.0.0.1", port=8000, static_dir=None, db_path=None, services_path=None):
    if host != "127.0.0.1":
        raise ValueError("The demo server can only bind 127.0.0.1")
    return LeadHTTPServer(
        (host, port),
        LeadRequestHandler,
        static_dir or BASE_DIR / "dist",
        db_path or BASE_DIR / "data" / "leads.sqlite3",
        services_path or BASE_DIR / "data" / "services.json",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--root", type=Path, default=BASE_DIR,
                        help="Project root containing dist/ and data/ (default: server directory)")
    args = parser.parse_args()
    root = args.root.resolve()
    with create_server(
        port=args.port,
        static_dir=root / "dist",
        db_path=root / "data" / "leads.sqlite3",
        services_path=root / "data" / "services.json",
    ) as httpd:
        print(f"Local preview: http://127.0.0.1:{httpd.server_port}/", flush=True)
        print("Lead submissions remain on this computer; nothing is sent.", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
