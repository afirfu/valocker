"""Workshop commit vault: index in SQLite/Supabase, stills as files."""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from store import (
    ROOT,
    _db_lock,
    _sb_request,
    _sb_root,
    connect,
    use_supabase,
)

STILLS_DIR = ROOT / "data" / "stills"
REFS_DIR = ROOT / "data" / "refs"
BUCKET = "workshop"
VALID_WEAPON = {
    "Classic",
    "Shorty",
    "Frenzy",
    "Ghost",
    "Bandit",
    "Sheriff",
    "Stinger",
    "Spectre",
    "Bucky",
    "Judge",
    "Melee",
    "Bulldog",
    "Guardian",
    "Warden",
    "Phantom",
    "Vandal",
    "Marshal",
    "Outlaw",
    "Operator",
    "Ares",
    "Odin",
}

_DATA_URL = re.compile(r"^data:(image/(?:jpeg|png|webp));base64,(.+)$", re.I | re.S)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return secrets.token_urlsafe(16)


def ensure_workshop_sqlite() -> None:
    STILLS_DIR.mkdir(parents=True, exist_ok=True)
    with _db_lock:
        conn = connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workshop_commits (
                    id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    weapon TEXT NOT NULL,
                    parent_id TEXT,
                    name TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL DEFAULT '',
                    still_path TEXT NOT NULL DEFAULT '',
                    form TEXT NOT NULL DEFAULT '',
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
            publish_cols = {row[1] for row in conn.execute("PRAGMA table_info(workshop_publishes)").fetchall()}
            if publish_cols and "username" not in publish_cols:
                conn.execute("ALTER TABLE workshop_publishes ADD COLUMN username TEXT NOT NULL DEFAULT ''")
            commit_cols = {row[1] for row in conn.execute("PRAGMA table_info(workshop_commits)").fetchall()}
            if commit_cols and "form" not in commit_cols:
                conn.execute("ALTER TABLE workshop_commits ADD COLUMN form TEXT NOT NULL DEFAULT ''")
            conn.commit()
        finally:
            conn.close()


def decode_still(src: str) -> tuple[bytes, str]:
    raw = str(src or "").strip()
    match = _DATA_URL.match(raw)
    if match:
        return base64.b64decode(match.group(2)), match.group(1).lower()
    if raw.startswith("https://") or raw.startswith("http://"):
        req = urllib.request.Request(raw, method="GET")
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        if not body or len(body) > 4_000_000:
            raise ValueError("Still is empty")
        if ctype not in {"image/jpeg", "image/png", "image/webp"}:
            ctype = "image/jpeg"
        return body, ctype
    raise ValueError("Still is missing")


def _ext(ctype: str) -> str:
    if ctype == "image/png":
        return "png"
    if ctype == "image/webp":
        return "webp"
    return "jpg"


def _write_local_still(commit_id: str, payload: bytes, ctype: str) -> str:
    STILLS_DIR.mkdir(parents=True, exist_ok=True)
    path = STILLS_DIR / f"{commit_id}.{_ext(ctype)}"
    path.write_bytes(payload)
    return f"/api/workshop/still/{commit_id}"


def _write_local_ref(commit_id: str, slot: str, index: int, payload: bytes, ctype: str) -> str:
    folder = REFS_DIR / commit_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slot}-{index}.{_ext(ctype)}"
    path.write_bytes(payload)
    return f"/api/workshop/ref/{commit_id}/{slot}/{index}"


def _upload_supabase_object(object_path: str, payload: bytes, ctype: str) -> str | None:
    root = _sb_root()
    key = os.environ["SUPABASE_SECRET_KEY"]
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": ctype,
        "x-upsert": "true",
    }
    req = urllib.request.Request(
        f"{root}/storage/v1/object/{BUCKET}/{object_path}",
        data=payload,
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as error:
        if error.code in {400, 404}:
            _ensure_bucket(root, key)
            req = urllib.request.Request(
                f"{root}/storage/v1/object/{BUCKET}/{object_path}",
                data=payload,
                method="POST",
                headers=headers,
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    resp.read()
            except urllib.error.HTTPError:
                return None
        else:
            return None
    return f"{root}/storage/v1/object/public/{BUCKET}/{object_path}"


def _upload_supabase_still(commit_id: str, payload: bytes, ctype: str) -> str | None:
    return _upload_supabase_object(f"stills/{commit_id}.{_ext(ctype)}", payload, ctype)


def _ensure_bucket(root: str, key: str) -> None:
    body = json.dumps({"id": BUCKET, "name": BUCKET, "public": True}).encode("utf-8")
    req = urllib.request.Request(
        f"{root}/storage/v1/bucket",
        data=body,
        method="POST",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
    except urllib.error.HTTPError:
        return


def store_still(commit_id: str, src: str) -> str:
    payload, ctype = decode_still(src)
    if use_supabase():
        remote = _upload_supabase_still(commit_id, payload, ctype)
        if remote:
            return remote
    return _write_local_still(commit_id, payload, ctype)


def store_ref(commit_id: str, slot: str, index: int, src: str) -> str:
    slot = re.sub(r"[^a-z0-9_-]", "", str(slot or "").lower())[:24] or "ref"
    index = max(0, int(index))
    raw = str(src or "").strip()
    if raw.startswith("https://") or raw.startswith("http://") or raw.startswith("/api/workshop/"):
        return raw
    payload, ctype = decode_still(raw if raw.startswith("data:") else f"data:image/png;base64,{raw}")
    object_path = f"refs/{commit_id}/{slot}-{index}.{_ext(ctype)}"
    if use_supabase():
        remote = _upload_supabase_object(object_path, payload, ctype)
        if remote:
            return remote
    return _write_local_ref(commit_id, slot, index, payload, ctype)


def _parse_form(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _store_slot_refs(commit_id: str, slot: str, refs: Any) -> list[str]:
    urls: list[str] = []
    if not isinstance(refs, list):
        return urls
    for index, item in enumerate(refs[:6]):
        src = ""
        if isinstance(item, str):
            src = item
        elif isinstance(item, dict):
            src = str(item.get("src") or "").strip()
            if not src and item.get("data"):
                mime = str(item.get("mime") or "image/png")
                src = f"data:{mime};base64,{item.get('data')}"
        if not src:
            continue
        try:
            urls.append(store_ref(commit_id, slot, index, src))
        except (ValueError, OSError, urllib.error.URLError):
            continue
    return urls


def pack_form(commit_id: str, form: Any) -> str:
    data = _parse_form(form) if not isinstance(form, dict) else form
    concept = data.get("concept") if isinstance(data.get("concept"), dict) else {}
    parts_in = data.get("parts") if isinstance(data.get("parts"), dict) else {}
    packed_parts: dict[str, Any] = {}
    for part_id, slot in parts_in.items():
        if not isinstance(slot, dict):
            continue
        packed_parts[str(part_id)[:24]] = {
            "text": str(slot.get("text") or "")[:800],
            "refs": _store_slot_refs(commit_id, str(part_id), slot.get("refs")),
            "strength": slot.get("strength") if slot.get("strength") is not None else slot.get("i2iStrength"),
        }
    packed = {
        "strength": data.get("strength") if data.get("strength") is not None else concept.get("strength"),
        "concept": {
            "text": str(concept.get("text") or "")[:2000],
            "refs": _store_slot_refs(commit_id, "concept", concept.get("refs")),
            "strength": concept.get("strength") if concept.get("strength") is not None else data.get("strength"),
        },
        "parts": packed_parts,
    }
    return json.dumps(packed, separators=(",", ":"))


def read_local_still(commit_id: str) -> tuple[bytes, str] | None:
    if not re.fullmatch(r"[\w-]+", commit_id):
        return None
    for ext, ctype in (("jpg", "image/jpeg"), ("png", "image/png"), ("webp", "image/webp")):
        path = STILLS_DIR / f"{commit_id}.{ext}"
        if path.is_file():
            return path.read_bytes(), ctype
    return None


def read_local_ref(commit_id: str, slot: str, index: int) -> tuple[bytes, str] | None:
    if not re.fullmatch(r"[\w-]+", commit_id):
        return None
    slot = re.sub(r"[^a-z0-9_-]", "", str(slot or "").lower())[:24]
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    if not slot or index < 0:
        return None
    folder = REFS_DIR / commit_id
    for ext, ctype in (("png", "image/png"), ("jpg", "image/jpeg"), ("webp", "image/webp")):
        path = folder / f"{slot}-{index}.{ext}"
        if path.is_file():
            return path.read_bytes(), ctype
    return None


def _row(commit: dict) -> dict[str, Any]:
    form = _parse_form(commit.get("form"))
    return {
        "id": str(commit.get("id") or ""),
        "weapon": str(commit.get("weapon") or ""),
        "parent_id": str(commit.get("parent_id") or "") or None,
        "name": str(commit.get("name") or ""),
        "notes": str(commit.get("notes") or ""),
        "prompt": str(commit.get("prompt") or ""),
        "src": str(commit.get("still_path") or ""),
        "form": form,
        "created_at": str(commit.get("created_at") or ""),
    }


def save_commit(
    user_id: int,
    weapon: str,
    name: str,
    notes: str,
    prompt: str,
    still_src: str,
    parent_id: str | None,
    form: Any = None,
) -> dict[str, Any]:
    if weapon not in VALID_WEAPON:
        raise ValueError("Unknown weapon")
    commit_id = _new_id()
    parent = (parent_id or "").strip() or None
    if parent:
        existing = get_commit(user_id, parent)
        if not existing or existing["weapon"] != weapon:
            parent = None
    path = store_still(commit_id, still_src)
    form_json = pack_form(commit_id, form)
    record = {
        "id": commit_id,
        "user_id": user_id,
        "weapon": weapon,
        "parent_id": parent,
        "name": str(name or "")[:32],
        "notes": str(notes or "")[:2000],
        "prompt": str(prompt or "")[:1500],
        "still_path": path,
        "form": form_json,
        "created_at": _now(),
    }
    if use_supabase():
        try:
            _sb_request("POST", "workshop_commits", body=record, extra={"Prefer": "return=minimal"})
            return _row(record)
        except ValueError:
            slim = dict(record)
            slim.pop("form", None)
            try:
                _sb_request("POST", "workshop_commits", body=slim, extra={"Prefer": "return=minimal"})
                return _row(record)
            except ValueError:
                pass
    ensure_workshop_sqlite()
    with _db_lock:
        conn = connect()
        try:
            conn.execute(
                """
                INSERT INTO workshop_commits
                (id, user_id, weapon, parent_id, name, notes, prompt, still_path, form, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    user_id,
                    weapon,
                    parent,
                    record["name"],
                    record["notes"],
                    record["prompt"],
                    path,
                    form_json,
                    record["created_at"],
                ),
            )
            conn.commit()
        finally:
            conn.close()
    return _row(record)


def list_commits(user_id: int, weapon: str, bundle: str = "") -> list[dict[str, Any]]:
    if weapon not in VALID_WEAPON:
        return []
    bundle = str(bundle or "").strip()
    rows: list[dict] = []
    if use_supabase():
        try:
            query = f"user_id=eq.{user_id}&weapon=eq.{urllib.parse.quote(weapon)}&select=*&order=created_at.asc"
            if bundle:
                query = f"user_id=eq.{user_id}&weapon=eq.{urllib.parse.quote(weapon)}&name=eq.{urllib.parse.quote(bundle)}&select=*&order=created_at.asc"
            rows = _sb_request("GET", "workshop_commits", query)
        except ValueError:
            rows = []
    if not rows:
        ensure_workshop_sqlite()
        with _db_lock:
            conn = connect()
            try:
                if bundle:
                    found = conn.execute(
                        """
                        SELECT * FROM workshop_commits
                        WHERE user_id = ? AND weapon = ? AND name = ?
                        ORDER BY created_at ASC
                        """,
                        (user_id, weapon, bundle),
                    ).fetchall()
                else:
                    found = conn.execute(
                        """
                        SELECT * FROM workshop_commits
                        WHERE user_id = ? AND weapon = ?
                        ORDER BY created_at ASC
                        """,
                        (user_id, weapon),
                    ).fetchall()
                rows = [dict(row) for row in found]
            finally:
                conn.close()
    return [_row(row) for row in rows]


def list_all_commits(user_id: int) -> list[dict[str, Any]]:
    rows: list[dict] = []
    if use_supabase():
        try:
            rows = _sb_request(
                "GET",
                "workshop_commits",
                f"user_id=eq.{user_id}&select=*&order=created_at.asc",
            )
        except ValueError:
            rows = []
    if not rows:
        ensure_workshop_sqlite()
        with _db_lock:
            conn = connect()
            try:
                found = conn.execute(
                    """
                    SELECT * FROM workshop_commits
                    WHERE user_id = ?
                    ORDER BY created_at ASC
                    """,
                    (user_id,),
                ).fetchall()
                rows = [dict(row) for row in found]
            finally:
                conn.close()
    return [_row(row) for row in rows]


def replace_still(user_id: int, commit_id: str, still_src: str) -> dict[str, Any]:
    commit = get_commit(user_id, commit_id)
    if not commit:
        raise ValueError("Version is not ready")
    path = store_still(commit_id, still_src)
    if use_supabase():
        try:
            extra = {"Prefer": "return=minimal"}
            _sb_request(
                "PATCH",
                "workshop_commits",
                f"id=eq.{urllib.parse.quote(commit_id)}&user_id=eq.{user_id}",
                body={"still_path": path},
                extra=extra,
            )
            _sb_request(
                "PATCH",
                "workshop_publishes",
                f"commit_id=eq.{urllib.parse.quote(commit_id)}&user_id=eq.{user_id}",
                body={"still_path": path},
                extra=extra,
            )
            commit["src"] = path
            return commit
        except ValueError:
            pass
    ensure_workshop_sqlite()
    with _db_lock:
        conn = connect()
        try:
            conn.execute(
                "UPDATE workshop_commits SET still_path = ? WHERE id = ? AND user_id = ?",
                (path, commit_id, user_id),
            )
            conn.execute(
                "UPDATE workshop_publishes SET still_path = ? WHERE commit_id = ? AND user_id = ?",
                (path, commit_id, user_id),
            )
            conn.commit()
        finally:
            conn.close()
    commit["src"] = path
    return commit


def list_bundles(user_id: int) -> list[str]:
    names: list[str] = []
    if use_supabase():
        try:
            rows = _sb_request(
                "GET",
                "workshop_commits",
                f"user_id=eq.{user_id}&select=name,created_at&order=created_at.asc",
            )
            names = [str(row.get("name") or "").strip() for row in rows]
        except ValueError:
            names = []
    if not names:
        ensure_workshop_sqlite()
        with _db_lock:
            conn = connect()
            try:
                found = conn.execute(
                    """
                    SELECT name FROM workshop_commits
                    WHERE user_id = ? AND name != ''
                    ORDER BY created_at ASC
                    """,
                    (user_id,),
                ).fetchall()
                names = [str(row["name"] or "").strip() for row in found]
            finally:
                conn.close()
    seen: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.append(name)
    return seen


def latest_bundle_still(user_id: int, bundle: str, exclude_weapon: str = "") -> str:
    bundle = str(bundle or "").strip()
    if not bundle:
        return ""
    rows: list[dict] = []
    if use_supabase():
        try:
            rows = _sb_request(
                "GET",
                "workshop_commits",
                f"user_id=eq.{user_id}&name=eq.{urllib.parse.quote(bundle)}&select=weapon,still_path,created_at&order=created_at.desc",
            )
        except ValueError:
            rows = []
    if not rows:
        ensure_workshop_sqlite()
        with _db_lock:
            conn = connect()
            try:
                found = conn.execute(
                    """
                    SELECT weapon, still_path FROM workshop_commits
                    WHERE user_id = ? AND name = ?
                    ORDER BY created_at DESC
                    """,
                    (user_id, bundle),
                ).fetchall()
                rows = [dict(row) for row in found]
            finally:
                conn.close()
    skip = str(exclude_weapon or "").strip()
    for row in rows:
        if skip and str(row.get("weapon") or "") == skip:
            continue
        src = str(row.get("still_path") or "").strip()
        if src:
            return src
    return ""


def get_commit(user_id: int, commit_id: str) -> dict[str, Any] | None:
    commit_id = str(commit_id or "").strip()
    if not commit_id:
        return None
    if use_supabase():
        try:
            rows = _sb_request(
                "GET",
                "workshop_commits",
                f"id=eq.{urllib.parse.quote(commit_id)}&user_id=eq.{user_id}&select=*",
            )
            if rows:
                return _row(rows[0])
        except ValueError:
            pass
    ensure_workshop_sqlite()
    with _db_lock:
        conn = connect()
        try:
            row = conn.execute(
                "SELECT * FROM workshop_commits WHERE id = ? AND user_id = ?",
                (commit_id, user_id),
            ).fetchone()
            return _row(dict(row)) if row else None
        finally:
            conn.close()


def publish_commit(user_id: int, weapon: str, commit_id: str, username: str = "") -> dict[str, Any]:
    commit = get_commit(user_id, commit_id)
    if not commit or commit["weapon"] != weapon:
        raise ValueError("Version is not ready")
    if not commit["src"]:
        raise ValueError("Generate a still first")
    record = {
        "user_id": user_id,
        "weapon": weapon,
        "commit_id": commit["id"],
        "still_path": commit["src"],
        "username": str(username or "")[:32],
        "created_at": _now(),
    }
    if use_supabase():
        try:
            _sb_request("POST", "workshop_publishes", body=record, extra={"Prefer": "return=minimal,resolution=ignore-duplicates"})
            return {"ok": True, "weapon": weapon, "id": commit["id"], "src": commit["src"]}
        except ValueError:
            pass
    ensure_workshop_sqlite()
    with _db_lock:
        conn = connect()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO workshop_publishes
                (user_id, weapon, commit_id, still_path, username, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, weapon, commit["id"], commit["src"], record["username"], record["created_at"]),
            )
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "weapon": weapon, "id": commit["id"], "src": commit["src"]}


def _bundle_names_for_commits(commit_ids: list[str]) -> dict[str, str]:
    ids = [str(item).strip() for item in commit_ids if str(item).strip()]
    names: dict[str, str] = {}
    if not ids:
        return names
    if use_supabase():
        try:
            joined = ",".join(f'"{item}"' for item in ids)
            rows = _sb_request("GET", "workshop_commits", f"id=in.({joined})&select=id,name")
            for row in rows or []:
                commit_id = str(row.get("id") or "").strip()
                if commit_id:
                    names[commit_id] = str(row.get("name") or "").strip()
        except ValueError:
            pass
    missing = [item for item in ids if item not in names]
    if not missing:
        return names
    ensure_workshop_sqlite()
    with _db_lock:
        conn = connect()
        try:
            marks = ",".join("?" for _ in missing)
            found = conn.execute(
                f"SELECT id, name FROM workshop_commits WHERE id IN ({marks})",
                missing,
            ).fetchall()
            for row in found:
                names[str(row["id"])] = str(row["name"] or "").strip()
        finally:
            conn.close()
    return names


def list_publishes() -> dict[str, list[dict[str, str]]]:
    rows: list[dict] = []
    if use_supabase():
        try:
            rows = _sb_request("GET", "workshop_publishes", "select=weapon,commit_id,still_path,username&order=created_at.asc")
        except ValueError:
            rows = []
    if not rows:
        ensure_workshop_sqlite()
        with _db_lock:
            conn = connect()
            try:
                found = conn.execute(
                    """
                    SELECT p.weapon, p.commit_id, p.still_path, p.username, c.name AS bundle
                    FROM workshop_publishes p
                    LEFT JOIN workshop_commits c ON c.id = p.commit_id
                    ORDER BY p.created_at ASC
                    """
                ).fetchall()
                rows = [dict(row) for row in found]
            finally:
                conn.close()
    names = _bundle_names_for_commits([str(row.get("commit_id") or "") for row in rows])
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        weapon = str(row.get("weapon") or "")
        src = str(row.get("still_path") or "")
        commit_id = str(row.get("commit_id") or "")
        if weapon not in VALID_WEAPON or not src:
            continue
        grouped.setdefault(weapon, []).append({
            "id": commit_id,
            "src": src,
            "username": str(row.get("username") or ""),
            "bundle": str(row.get("bundle") or names.get(commit_id) or ""),
        })
    return grouped
