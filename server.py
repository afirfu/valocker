#!/usr/bin/env python3
"""VaLocker local app server: static files, SQLite users, sessions, and picks."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from export_docx import build_locker_docx, sanitize_groups
from generate import GenerateError, generate_status, repair_stills, run_generate
from kill_audio import resolve_kill_audio
from workshop_vault import (
    latest_bundle_still,
    list_bundles,
    list_commits,
    list_publishes,
    publish_commit,
    read_local_ref,
    read_local_still,
    save_commit,
)
from store import (
    _db_lock,
    check_recover,
    connect,
    create_session,
    create_user,
    delete_session,
    empty_overwrite_blocked,
    find_user,
    load_agent,
    load_crosshair,
    load_layout,
    load_locker,
    save_agent,
    save_crosshair,
    save_layout,
    save_locker,
    sanitize_agent,
    sanitize_crosshair,
    recover_reset_user,
    sanitize_layout,
    start_recover,
    update_password,
    use_supabase,
    user_exists,
    user_from_session,
)

ROOT = Path(__file__).resolve().parent
COOKIE_NAME = "valocker_session"
SESSION_DAYS = 30
PBKDF2_ROUNDS = 200_000
HOST = "127.0.0.1"
PORT = 4173
OWNER_USERNAME = "zapirpi"
OWNER_PASSWORD = "956230"
LEGACY_ACCOUNT = "uratadhi#NESON"
LEGACY_RIOT = "AhmadDrizzy"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    exists = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
        (table,),
    ).fetchone()
    if not exists:
        return set()
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS picks (
            user_id INTEGER NOT NULL,
            pick_key TEXT NOT NULL,
            skin_name TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, pick_key),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS labels (
            user_id INTEGER NOT NULL,
            pick_key TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT '',
            slant INTEGER NOT NULL DEFAULT 0,
            bold INTEGER NOT NULL DEFAULT 0,
            underline INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, pick_key),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS layouts (
            user_id INTEGER PRIMARY KEY,
            payload TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS crosshairs (
            user_id INTEGER PRIMARY KEY,
            payload TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS avatars (
            user_id INTEGER PRIMARY KEY,
            agent TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS generate_log (
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS workshop_commits (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            weapon TEXT NOT NULL,
            parent_id TEXT,
            name TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            prompt TEXT NOT NULL DEFAULT '',
            still_path TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workshop_publishes (
            user_id INTEGER NOT NULL,
            weapon TEXT NOT NULL,
            commit_id TEXT NOT NULL,
            still_path TEXT NOT NULL DEFAULT '',
            username TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY (user_id, weapon, commit_id)
        );
        """
    )
    cols = table_columns(conn, "labels")
    if cols and "underline" not in cols:
        conn.execute("ALTER TABLE labels ADD COLUMN underline INTEGER NOT NULL DEFAULT 0")


def legacy_owner_picks(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    cols = table_columns(conn, "users")
    if "account" not in cols or "riot_username" not in cols:
        return []
    row = conn.execute(
        """
        SELECT id FROM users
        WHERE lower(account) = lower(?) AND lower(riot_username) = lower(?)
        """,
        (LEGACY_ACCOUNT, LEGACY_RIOT),
    ).fetchone()
    if not row:
        return []
    picks = conn.execute(
        "SELECT pick_key, skin_name, updated_at FROM picks WHERE user_id = ?",
        (row["id"],),
    ).fetchall()
    return [(pick["pick_key"], pick["skin_name"], pick["updated_at"]) for pick in picks]


def rebuild_auth_tables(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        """
        DROP TABLE IF EXISTS sessions;
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS picks;
        DROP TABLE IF EXISTS labels;
        DROP TABLE IF EXISTS layouts;
        DROP TABLE IF EXISTS crosshairs;
        """
    )
    conn.execute("PRAGMA foreign_keys = ON")
    ensure_schema(conn)


def seed_owner(inherited_picks: list[tuple[str, str, str]] | None = None) -> None:
    salt, digest = hash_password(OWNER_PASSWORD)
    existing = find_user(OWNER_USERNAME)
    if existing:
        user_id = int(existing["id"])
    else:
        user_id = create_user(OWNER_USERNAME, salt, digest, iso(utc_now()))
    if inherited_picks:
        save_locker(user_id, [(key, name) for key, name, _updated in inherited_picks], [], iso(utc_now()), False)


def init_db() -> None:
    inherited: list[tuple[str, str, str]] = []
    if not use_supabase():
        with _db_lock:
            conn = connect()
            try:
                cols = table_columns(conn, "users")
                if cols and "username" not in cols:
                    inherited = legacy_owner_picks(conn)
                    rebuild_auth_tables(conn)
                else:
                    ensure_schema(conn)
                conn.commit()
            finally:
                conn.close()
    seed_owner(inherited)


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return salt.hex(), digest.hex()


def normalize_username(username: str) -> str:
    return username.strip()


def user_public(row) -> dict:
    return {"username": row["username"]}


def cookie_token(raw: str | None) -> str | None:
    if not raw:
        return None
    cookie = SimpleCookie()
    cookie.load(raw)
    morsel = cookie.get(COOKIE_NAME)
    return morsel.value if morsel else None


def current_user_from_cookie(raw: str | None):
    token = cookie_token(raw)
    if not token:
        return None
    return user_from_session(token, iso(utc_now()))


def create_session_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    create_session(user_id, token, iso(utc_now() + timedelta(days=SESSION_DAYS)))
    return token


class VaLockerHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "public"), **kwargs)

    def log_message(self, format: str, *args) -> None:
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s - %s\n" % (self.address_string(), format % args))

    def cors_origin(self) -> str | None:
        origin = self.headers.get("Origin")
        if not origin:
            return None
        parsed = urlparse(origin)
        if parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}:
            return origin
        return None

    def apply_cors(self) -> None:
        origin = self.cors_origin()
        if not origin:
            return
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Vary", "Origin")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, payload: dict, status: int = HTTPStatus.OK, extra_headers: list[tuple[str, str]] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.apply_cors()
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, payload: bytes, content_type: str, filename: str, status: int = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.apply_cors()
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON object required")
        return data

    def session_cookie_header(self, token: str | None, clear: bool = False) -> str:
        secure = "; Secure" if os.environ.get("VERCEL") else ""
        if clear or not token:
            return f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0{secure}"
        max_age = SESSION_DAYS * 24 * 60 * 60
        return f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}{secure}"

    def current_token(self) -> str | None:
        return cookie_token(self.headers.get("Cookie"))

    def current_user(self):
        return current_user_from_cookie(self.headers.get("Cookie"))

    def create_session(self, user_id: int) -> str:
        return create_session_token(user_id)

    def redirect_localhost(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].strip().lower()
        if host != "localhost":
            return False
        self.send_response(HTTPStatus.TEMPORARY_REDIRECT)
        self.send_header("Location", f"http://127.0.0.1:{PORT}{self.path}")
        self.end_headers()
        return True

    def do_OPTIONS(self) -> None:
        if self.redirect_localhost():
            return
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/"):
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown API route")
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self.apply_cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if self.redirect_localhost():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/session":
            user = self.current_user()
            if not user:
                self.send_json({"user": None})
                return
            self.send_json({"user": user_public(user)})
            return
        if parsed.path == "/api/identity":
            qs = parse_qs(parsed.query)
            username = normalize_username((qs.get("username") or [""])[0])
            if not username:
                self.send_json({"exists": False})
                return
            self.send_json({"exists": user_exists(username)})
            return
        if parsed.path == "/api/picks":
            user = self.current_user()
            if not user:
                self.send_json({"error": "Not logged in"}, HTTPStatus.UNAUTHORIZED)
                return
            picks, labels = load_locker(user["id"])
            self.send_json({
                "picks": picks,
                "labels": labels,
                "layout": load_layout(user["id"]),
                "crosshair": load_crosshair(user["id"]),
                "agent": load_agent(user["id"]),
            })
            return
        if parsed.path == "/api/kill-audio":
            qs = parse_qs(parsed.query)
            family = (qs.get("family") or [""])[0]
            self.send_json({"urls": resolve_kill_audio(family)})
            return
        if parsed.path == "/api/generate":
            self.handle_generate_status()
            return
        if parsed.path == "/api/workshop/commits":
            self.handle_workshop_commits()
            return
        if parsed.path == "/api/explore":
            self.send_json({"publishes": list_publishes()})
            return
        if parsed.path.startswith("/api/workshop/still/"):
            self.handle_workshop_still(parsed.path.rsplit("/", 1)[-1])
            return
        if parsed.path.startswith("/api/workshop/ref/"):
            parts = [part for part in parsed.path.split("/") if part]
            if len(parts) >= 5:
                self.handle_workshop_ref(parts[3], parts[4], parts[5] if len(parts) > 5 else "0")
                return
        super().do_GET()

    def do_POST(self) -> None:
        if self.redirect_localhost():
            return
        parsed = urlparse(self.path)
        routes = {
            "/api/register": self.handle_register,
            "/api/login": self.handle_login,
            "/api/logout": self.handle_logout,
            "/api/picks": self.handle_save_pick,
            "/api/export": self.handle_export,
            "/api/recover/start": self.handle_recover_start,
            "/api/recover/check": self.handle_recover_check,
            "/api/recover/reset": self.handle_recover_reset,
            "/api/generate": self.handle_generate,
            "/api/workshop/publish": self.handle_workshop_publish,
            "/api/workshop/repair": self.handle_workshop_repair,
        }
        handler = routes.get(parsed.path)
        if not handler:
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown API route")
            return
        try:
            handler()
        except GenerateError as error:
            self.send_json({"error": str(error)}, error.status)
        except ValueError as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except json.JSONDecodeError:
            self.send_json({"error": "Invalid JSON"}, HTTPStatus.BAD_REQUEST)

    def handle_register(self) -> None:
        body = self.read_json()
        username = normalize_username(str(body.get("username") or ""))
        password = str(body.get("password") or "")
        if not username:
            raise ValueError("Username is required")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")

        salt, digest = hash_password(password)
        if user_exists(username):
            self.send_json({"error": "That username already exists"}, HTTPStatus.CONFLICT)
            return
        user_id = create_user(username, salt, digest, iso(utc_now()))
        token = self.create_session(user_id)
        self.send_json(
            {"user": {"username": username}},
            extra_headers=[("Set-Cookie", self.session_cookie_header(token))],
        )

    def handle_login(self) -> None:
        body = self.read_json()
        username = normalize_username(str(body.get("username") or ""))
        password = str(body.get("password") or "")
        user = find_user(username)
        if not user:
            self.send_json({"error": "Username or password is wrong"}, HTTPStatus.UNAUTHORIZED)
            return
        _, digest = hash_password(password, user["password_salt"])
        if not secrets.compare_digest(digest, user["password_hash"]):
            self.send_json({"error": "Username or password is wrong"}, HTTPStatus.UNAUTHORIZED)
            return
        token = self.create_session(user["id"])
        self.send_json(
            {"user": user_public(user)},
            extra_headers=[("Set-Cookie", self.session_cookie_header(token))],
        )

    def handle_recover_start(self) -> None:
        if self.current_user():
            raise ValueError("Already logged in")
        body = self.read_json()
        username = normalize_username(str(body.get("username") or ""))
        slots = body.get("slots")
        if not username:
            raise ValueError("Username is required")
        if not isinstance(slots, list):
            raise ValueError("Locker is not ready")
        self.send_json(start_recover(username, slots))

    def handle_recover_check(self) -> None:
        if self.current_user():
            raise ValueError("Already logged in")
        body = self.read_json()
        token = str(body.get("token") or "")
        guesses = body.get("picks")
        if not isinstance(guesses, dict):
            guesses = {}
        self.send_json(check_recover(token, guesses))

    def handle_recover_reset(self) -> None:
        if self.current_user():
            raise ValueError("Already logged in")
        body = self.read_json()
        token = str(body.get("token") or "")
        password = str(body.get("password") or "")
        data = recover_reset_user(token)
        if not data:
            raise ValueError("Reset is not ready")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")
        salt, digest = hash_password(password)
        update_password(int(data["u"]), salt, digest)
        self.send_json({"ok": True})

    def require_owner(self):
        user = self.current_user()
        if not user:
            self.send_json({"error": "Not logged in"}, HTTPStatus.UNAUTHORIZED)
            return None
        if str(user["username"]).strip().lower() != OWNER_USERNAME:
            self.send_json({"error": "Owner only"}, HTTPStatus.FORBIDDEN)
            return None
        return user

    def handle_generate_status(self) -> None:
        user = self.require_owner()
        if not user:
            return
        self.send_json(generate_status(int(user["id"])))

    def handle_generate(self) -> None:
        user = self.require_owner()
        if not user:
            return
        body = self.read_json()
        result = run_generate(int(user["id"]), body)
        commit = save_commit(
            int(user["id"]),
            str(body.get("weapon") or ""),
            str(body.get("name") or ""),
            str((body.get("concept") or {}).get("text") or ""),
            str(result.get("prompt") or ""),
            str(result.get("src") or ""),
            str(body.get("parent_id") or ""),
            body.get("form"),
        )
        result["commit"] = commit
        result["src"] = commit["src"] or result.get("src")
        self.send_json(result)

    def handle_workshop_commits(self) -> None:
        user = self.require_owner()
        if not user:
            return
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        weapon = (qs.get("weapon") or [""])[0]
        bundle = (qs.get("bundle") or [""])[0]
        user_id = int(user["id"])
        commits = list_commits(user_id, weapon, bundle)
        self.send_json({
            "commits": commits,
            "bundles": list_bundles(user_id),
            "bundle_src": "" if commits else latest_bundle_still(user_id, bundle, weapon),
        })

    def handle_workshop_publish(self) -> None:
        user = self.require_owner()
        if not user:
            return
        body = self.read_json()
        self.send_json(
            publish_commit(
                int(user["id"]),
                str(body.get("weapon") or ""),
                str(body.get("commit_id") or ""),
                str(user["username"] or ""),
            )
        )

    def handle_workshop_repair(self) -> None:
        user = self.require_owner()
        if not user:
            return
        self.send_json(repair_stills(int(user["id"])))

    def handle_workshop_ref(self, commit_id: str, slot: str, index: str) -> None:
        found = read_local_ref(commit_id, slot, index)
        if not found:
            self.send_json({"error": "Ref is gone"}, HTTPStatus.NOT_FOUND)
            return
        payload, ctype = found
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.apply_cors()
        self.end_headers()
        self.wfile.write(payload)

    def handle_workshop_still(self, commit_id: str) -> None:
        found = read_local_still(commit_id)
        if not found:
            self.send_json({"error": "Still is gone"}, HTTPStatus.NOT_FOUND)
            return
        payload, ctype = found
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.apply_cors()
        self.end_headers()
        self.wfile.write(payload)

    def handle_logout(self) -> None:
        token = self.current_token()
        if token:
            delete_session(token)
        self.send_json({"ok": True}, extra_headers=[("Set-Cookie", self.session_cookie_header(None, clear=True))])

    def handle_save_pick(self) -> None:
        user = self.current_user()
        if not user:
            self.send_json({"error": "Not logged in"}, HTTPStatus.UNAUTHORIZED)
            return
        body = self.read_json()
        picks = body.get("picks")
        if not isinstance(picks, dict) and "crosshair" not in body and "layout" not in body and "agent" not in body:
            raise ValueError("Picks are required")
        if isinstance(picks, dict):
            cleaned = []
            for key, name in picks.items():
                pick_key = str(key).strip()
                skin_name = str(name or "").strip()
                if not pick_key or ":" not in pick_key or not skin_name:
                    continue
                cleaned.append((pick_key, skin_name))
            pick_keys = {pick_key for pick_key, _skin_name in cleaned}
            label_items = []
            raw_labels = body.get("labels")
            if isinstance(raw_labels, dict):
                allowed = {
                    "warpath",
                    "beastly",
                    "archetype",
                    "derivation",
                    "minimal",
                    "technological",
                    "whimsical",
                    "cartoonish",
                }
                for key, raw in raw_labels.items():
                    pick_key = str(key).strip()
                    if pick_key not in pick_keys or not isinstance(raw, dict):
                        continue
                    color = str(raw.get("color") or "").strip().lower()
                    if color not in allowed:
                        color = ""
                    slant = 1 if raw.get("slant") else 0
                    bold = 1 if raw.get("bold") else 0
                    underline = 1 if raw.get("underline") else 0
                    if not color and not slant and not bold and not underline:
                        continue
                    label_items.append((pick_key, color, slant, bold, underline))
            if empty_overwrite_blocked(user["id"], cleaned):
                self.send_json(
                    {"error": "Can't overwrite a saved locker with an empty one"},
                    HTTPStatus.CONFLICT,
                )
                return
            save_locker(user["id"], cleaned, label_items, iso(utc_now()), isinstance(raw_labels, dict))
        if "layout" in body:
            save_layout(user["id"], sanitize_layout(body.get("layout")))
        if "crosshair" in body:
            save_crosshair(user["id"], sanitize_crosshair(body.get("crosshair")))
        if "agent" in body:
            save_agent(user["id"], sanitize_agent(body.get("agent")))
        self.send_json({"ok": True})

    def handle_export(self) -> None:
        user = self.current_user()
        if not user:
            self.send_json({"error": "Not logged in"}, HTTPStatus.UNAUTHORIZED)
            return
        body = self.read_json()
        groups = sanitize_groups(body.get("groups"))
        username = str(user["username"])
        payload = build_locker_docx(username, groups)
        safe = "".join(ch for ch in username if ch.isalnum() or ch in "-_") or "valocker"
        self.send_bytes(
            payload,
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            f"{safe}-valocker.docx",
        )


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), VaLockerHandler)
    backend = "Supabase" if use_supabase() else "local SQLite"
    print(f"VaLocker running at http://{HOST}:{PORT}/index.html ({backend})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped")
        server.server_close()


if __name__ == "__main__":
    main()
