"""Vercel entrypoint: Flask app that serves VaLocker pages and the same API."""

from __future__ import annotations

import os
import secrets
from http import HTTPStatus
from io import BytesIO

from flask import Flask, Response, jsonify, request, send_from_directory

from export_docx import build_locker_docx, sanitize_groups
from generate import GenerateError, generate_status, repair_stills, run_generate
from workshop_vault import latest_bundle_still, list_bundles, list_commits, list_publishes, publish_commit, read_local_ref, read_local_still, save_commit
from kill_audio import resolve_kill_audio
from server import (
    COOKIE_NAME,
    OWNER_USERNAME,
    ROOT,
    SESSION_DAYS,
    create_session_token,
    current_user_from_cookie,
    hash_password,
    init_db,
    iso,
    normalize_username,
    utc_now,
    user_public,
)
from store import (
    check_recover,
    create_user,
    delete_session,
    find_user,
    empty_overwrite_blocked,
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
    user_exists,
)

app = Flask(__name__)
init_db()


def cookie_secure() -> bool:
    return bool(os.environ.get("VERCEL"))


def set_session_cookie(response: Response, token: str | None, *, clear: bool = False) -> Response:
    if clear or not token:
        response.set_cookie(
            COOKIE_NAME,
            "",
            max_age=0,
            httponly=True,
            samesite="Lax",
            secure=cookie_secure(),
            path="/",
        )
        return response
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="Lax",
        secure=cookie_secure(),
        path="/",
    )
    return response


def current_user():
    return current_user_from_cookie(request.headers.get("Cookie"))


PUBLIC = ROOT / "public"


@app.get("/")
@app.get("/index.html")
def home():
    return send_from_directory(PUBLIC, "index.html")


@app.get("/app.js")
def app_js():
    return send_from_directory(PUBLIC, "app.js")


@app.get("/built.html")
def built_plus():
    return send_from_directory(PUBLIC, "built.html")


@app.get("/chrome.css")
def chrome_css():
    return send_from_directory(PUBLIC, "chrome.css")


@app.get("/theme.js")
def theme_js():
    return send_from_directory(PUBLIC, "theme.js")


@app.get("/profile.js")
def profile_js():
    return send_from_directory(PUBLIC, "profile.js")


@app.get("/crosshair.js")
def crosshair_js():
    return send_from_directory(PUBLIC, "crosshair.js")


@app.get("/built.js")
def built_js():
    return send_from_directory(PUBLIC, "built.js")


@app.get("/gt-templates.js")
def gt_templates_js():
    return send_from_directory(PUBLIC, "gt-templates.js")


@app.get("/api/session")
def api_session():
    user = current_user()
    return jsonify({"user": user_public(user) if user else None})


@app.get("/api/identity")
def api_identity():
    username = normalize_username(request.args.get("username") or "")
    if not username:
        return jsonify({"exists": False})
    return jsonify({"exists": user_exists(username)})


@app.get("/api/kill-audio")
def api_kill_audio():
    family = request.args.get("family") or ""
    return jsonify({"urls": resolve_kill_audio(family)})


@app.get("/api/picks")
def api_get_picks():
    user = current_user()
    if not user:
        return jsonify({"error": "Not logged in"}), HTTPStatus.UNAUTHORIZED
    picks, labels = load_locker(user["id"])
    return jsonify({
        "picks": picks,
        "labels": labels,
        "layout": load_layout(user["id"]),
        "crosshair": load_crosshair(user["id"]),
        "agent": load_agent(user["id"]),
    })


@app.post("/api/register")
def api_register():
    body = request.get_json(silent=True) or {}
    username = normalize_username(str(body.get("username") or ""))
    password = str(body.get("password") or "")
    if not username:
        return jsonify({"error": "Username is required"}), HTTPStatus.BAD_REQUEST
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), HTTPStatus.BAD_REQUEST
    salt, digest = hash_password(password)
    if user_exists(username):
        return jsonify({"error": "That username already exists"}), HTTPStatus.CONFLICT
    user_id = create_user(username, salt, digest, iso(utc_now()))
    token = create_session_token(user_id)
    response = jsonify({"user": {"username": username}})
    return set_session_cookie(response, token)


@app.post("/api/login")
def api_login():
    body = request.get_json(silent=True) or {}
    username = normalize_username(str(body.get("username") or ""))
    password = str(body.get("password") or "")
    user = find_user(username)
    if not user:
        return jsonify({"error": "Username or password is wrong"}), HTTPStatus.UNAUTHORIZED
    _, digest = hash_password(password, user["password_salt"])
    if not secrets.compare_digest(digest, user["password_hash"]):
        return jsonify({"error": "Username or password is wrong"}), HTTPStatus.UNAUTHORIZED
    token = create_session_token(user["id"])
    response = jsonify({"user": user_public(user)})
    return set_session_cookie(response, token)


@app.post("/api/recover/start")
def api_recover_start():
    if current_user():
        return jsonify({"error": "Already logged in"}), HTTPStatus.BAD_REQUEST
    body = request.get_json(silent=True) or {}
    username = normalize_username(str(body.get("username") or ""))
    slots = body.get("slots")
    if not username:
        return jsonify({"error": "Username is required"}), HTTPStatus.BAD_REQUEST
    if not isinstance(slots, list):
        return jsonify({"error": "Locker is not ready"}), HTTPStatus.BAD_REQUEST
    try:
        return jsonify(start_recover(username, slots))
    except ValueError as error:
        return jsonify({"error": str(error)}), HTTPStatus.BAD_REQUEST


@app.post("/api/recover/check")
def api_recover_check():
    if current_user():
        return jsonify({"error": "Already logged in"}), HTTPStatus.BAD_REQUEST
    body = request.get_json(silent=True) or {}
    token = str(body.get("token") or "")
    guesses = body.get("picks")
    if not isinstance(guesses, dict):
        guesses = {}
    try:
        return jsonify(check_recover(token, guesses))
    except ValueError as error:
        return jsonify({"error": str(error)}), HTTPStatus.BAD_REQUEST


@app.post("/api/recover/reset")
def api_recover_reset():
    if current_user():
        return jsonify({"error": "Already logged in"}), HTTPStatus.BAD_REQUEST
    body = request.get_json(silent=True) or {}
    token = str(body.get("token") or "")
    password = str(body.get("password") or "")
    data = recover_reset_user(token)
    if not data:
        return jsonify({"error": "Reset is not ready"}), HTTPStatus.BAD_REQUEST
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), HTTPStatus.BAD_REQUEST
    salt, digest = hash_password(password)
    update_password(int(data["u"]), salt, digest)
    return jsonify({"ok": True})


def require_owner():
    user = current_user()
    if not user:
        return None, (jsonify({"error": "Not logged in"}), HTTPStatus.UNAUTHORIZED)
    if str(user["username"]).strip().lower() != OWNER_USERNAME:
        return None, (jsonify({"error": "Owner only"}), HTTPStatus.FORBIDDEN)
    return user, None


@app.get("/api/generate")
def api_generate_status():
    user, error = require_owner()
    if error:
        return error
    return jsonify(generate_status(int(user["id"])))


@app.post("/api/generate")
def api_generate():
    user, error = require_owner()
    if error:
        return error
    body = request.get_json(silent=True) or {}
    try:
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
        return jsonify(result)
    except GenerateError as err:
        return jsonify({"error": str(err)}), err.status
    except ValueError as err:
        return jsonify({"error": str(err)}), HTTPStatus.BAD_REQUEST


@app.get("/api/workshop/commits")
def api_workshop_commits():
    user, error = require_owner()
    if error:
        return error
    user_id = int(user["id"])
    weapon = request.args.get("weapon") or ""
    bundle = request.args.get("bundle") or ""
    commits = list_commits(user_id, weapon, bundle)
    return jsonify({
        "commits": commits,
        "bundles": list_bundles(user_id),
        "bundle_src": "" if commits else latest_bundle_still(user_id, bundle, weapon),
    })


@app.post("/api/workshop/repair")
def api_workshop_repair():
    user, error = require_owner()
    if error:
        return error
    try:
        return jsonify(repair_stills(int(user["id"])))
    except GenerateError as err:
        return jsonify({"error": str(err)}), err.status


@app.post("/api/workshop/publish")
def api_workshop_publish():
    user, error = require_owner()
    if error:
        return error
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(
            publish_commit(
                int(user["id"]),
                str(body.get("weapon") or ""),
                str(body.get("commit_id") or ""),
                str(user["username"] or ""),
            )
        )
    except ValueError as err:
        return jsonify({"error": str(err)}), HTTPStatus.BAD_REQUEST


@app.get("/api/explore")
def api_explore():
    return jsonify({"publishes": list_publishes()})


@app.get("/api/workshop/still/<commit_id>")
def api_workshop_still(commit_id: str):
    found = read_local_still(commit_id)
    if not found:
        return jsonify({"error": "Still is gone"}), HTTPStatus.NOT_FOUND
    payload, ctype = found
    return Response(payload, mimetype=ctype, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/workshop/ref/<commit_id>/<slot>/<int:index>")
def api_workshop_ref(commit_id: str, slot: str, index: int):
    found = read_local_ref(commit_id, slot, index)
    if not found:
        return jsonify({"error": "Ref is gone"}), HTTPStatus.NOT_FOUND
    payload, ctype = found
    return Response(payload, mimetype=ctype, headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/logout")
def api_logout():
    from http.cookies import SimpleCookie

    cookie = SimpleCookie()
    raw = request.headers.get("Cookie")
    if raw:
        cookie.load(raw)
        morsel = cookie.get(COOKIE_NAME)
        if morsel:
            delete_session(morsel.value)
    response = jsonify({"ok": True})
    return set_session_cookie(response, None, clear=True)


@app.post("/api/picks")
def api_save_picks():
    user = current_user()
    if not user:
        return jsonify({"error": "Not logged in"}), HTTPStatus.UNAUTHORIZED
    body = request.get_json(silent=True) or {}
    picks = body.get("picks")
    if not isinstance(picks, dict) and "crosshair" not in body and "layout" not in body and "agent" not in body:
        return jsonify({"error": "Picks are required"}), HTTPStatus.BAD_REQUEST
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
            return jsonify({"error": "Can't overwrite a saved locker with an empty one"}), HTTPStatus.CONFLICT
        save_locker(user["id"], cleaned, label_items, iso(utc_now()), isinstance(raw_labels, dict))
    if "layout" in body:
        save_layout(user["id"], sanitize_layout(body.get("layout")))
    if "crosshair" in body:
        save_crosshair(user["id"], sanitize_crosshair(body.get("crosshair")))
    if "agent" in body:
        save_agent(user["id"], sanitize_agent(body.get("agent")))
    return jsonify({"ok": True})


@app.post("/api/export")
def api_export():
    user = current_user()
    if not user:
        return jsonify({"error": "Not logged in"}), HTTPStatus.UNAUTHORIZED
    body = request.get_json(silent=True) or {}
    try:
        groups = sanitize_groups(body.get("groups"))
    except ValueError as error:
        return jsonify({"error": str(error)}), HTTPStatus.BAD_REQUEST
    username = str(user["username"])
    payload = build_locker_docx(username, groups)
    safe = "".join(ch for ch in username if ch.isalnum() or ch in "-_") or "valocker"
    return Response(
        BytesIO(payload).getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{safe}-valocker.docx"'},
    )
