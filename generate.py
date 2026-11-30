"""Owner-only workshop stills: Gemini compiles notes, Fal Flux paints."""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from io import BytesIO
from typing import Any

from PIL import Image

from store import generate_usage, refund_generate, reserve_generate
from workshop_vault import list_all_commits, read_local_ref, read_local_still, replace_still

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
FAL_QUEUE = "https://queue.fal.run/{model}"
DEFAULT_GEMINI = "gemini-3.5-flash"
DEFAULT_FAL = "fal-ai/flux/dev"
DEFAULT_CAP = 8
STILL_W = 1280
STILL_H = 720
MAX_REFS = 4
MAX_REF_CHARS = 400_000
REMBG_TRIES = 2
DEFAULT_STRENGTH = 0.62
_REF_PATH = re.compile(r"/api/workshop/ref/([\w-]+)/([a-z0-9_-]+)/(\d+)(?:/)?$", re.I)

PART_KITS = {
    "sidearm": [("slide", "Slide"), ("frame", "Frame"), ("mag", "Mag")],
    "smg": [("muzzle", "Muzzle"), ("barrel", "Barrel"), ("receiver", "Receiver"), ("mag", "Mag"), ("stock", "Stock")],
    "shotgun": [("barrel", "Barrel"), ("receiver", "Receiver"), ("forend", "Forend"), ("stock", "Stock")],
    "rifle": [("muzzle", "Muzzle"), ("barrel", "Barrel"), ("receiver", "Receiver"), ("mag", "Mag"), ("stock", "Stock"), ("grip", "Grip")],
    "sniper": [("muzzle", "Muzzle"), ("barrel", "Barrel"), ("receiver", "Receiver"), ("mag", "Mag"), ("stock", "Stock")],
    "lmg": [("barrel", "Barrel"), ("receiver", "Receiver"), ("mag", "Mag"), ("stock", "Stock"), ("bipod", "Bipod")],
    "melee": [("blade", "Blade"), ("handle", "Handle")],
}

WEAPON_CLASS = {
    "Classic": "sidearm",
    "Shorty": "sidearm",
    "Frenzy": "sidearm",
    "Ghost": "sidearm",
    "Bandit": "sidearm",
    "Sheriff": "sidearm",
    "Stinger": "smg",
    "Spectre": "smg",
    "Bucky": "shotgun",
    "Judge": "shotgun",
    "Melee": "melee",
    "Bulldog": "rifle",
    "Guardian": "rifle",
    "Warden": "rifle",
    "Phantom": "rifle",
    "Vandal": "rifle",
    "Marshal": "sniper",
    "Outlaw": "sniper",
    "Operator": "sniper",
    "Ares": "lmg",
    "Odin": "lmg",
}

COMPOSE_SYSTEM = """You compile one image prompt for a fictional competitive-FPS weapon cosmetic, like a Valorant skin still.
Use ONLY the user's notes and attached reference photos. Do not invent colors, ornaments, lore, materials, or parts they did not write or show.
If a field is empty, skip it. If a photo is attached, describe only what is visible.
Hard constraints you must include in the prompt:
- true side profile, muzzle pointing LEFT (barrel on the left, stock on the right)
- isolated gun only, flat solid light-grey studio backdrop, no floor shadow spill
- keep the named class parts; no extra attachments
- no character, no blood, no real firearm brand
If this is a revision of an existing still, apply ONLY the new notes and refs; unmentioned parts stay as in the parent still.
If the parent is a structure template (blocky gray gun silhouette), paint the cosmetic onto that outline. Do not change the silhouette, add barrels, or invent extra parts.
Each part lists an i2i strength 0-100%: 0 means keep that part as in the parent still, 100 means restyle it from notes and refs. Honor those rates.
No markdown. No preface. Prompt only."""

COMPOSE_REVISION = """This request revises an existing still (the image-to-image parent).
Apply ONLY the user's new notes and attached refs.
Honor each part's i2i strength: low keeps that part, high restyles it.
Do not restyle, recolor, or add parts they did not mention."""


class GenerateError(Exception):
    def __init__(self, message: str, status: int = 400, refund: bool = False):
        super().__init__(message)
        self.status = status
        self.refund = refund


def daily_cap() -> int:
    try:
        return max(1, int(os.environ.get("GENERATE_DAILY_CAP") or DEFAULT_CAP))
    except ValueError:
        return DEFAULT_CAP


def keys_ready() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip() and os.environ.get("FAL_KEY", "").strip())


def generate_status(user_id: int) -> dict[str, Any]:
    cap = daily_cap()
    used = generate_usage(user_id)
    return {
        "ready": keys_ready(),
        "used": used,
        "cap": cap,
        "remaining": max(0, cap - used),
    }


def require_keys() -> None:
    if not keys_ready():
        raise GenerateError("Add GEMINI_API_KEY and FAL_KEY to .env", 503)


def _clip(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _http_json(method: str, url: str, headers: dict[str, str], body: Any = None, timeout: int = 30) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise GenerateError(_public_error(detail, error.code), 502) from error
    except urllib.error.URLError as error:
        raise GenerateError("Generate service is unreachable", 502) from error


def _public_error(detail: str, code: int) -> str:
    try:
        payload = json.loads(detail)
    except json.JSONDecodeError:
        payload = {}
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:180]
        if isinstance(err, str) and err.strip():
            return err.strip()[:180]
        if payload.get("message"):
            return str(payload["message"])[:180]
        if payload.get("detail"):
            return str(payload["detail"])[:180]
    return f"Generate failed ({code})"


def sanitize_blueprint(body: dict) -> dict:
    weapon = _clip(body.get("weapon"), 32)
    klass = WEAPON_CLASS.get(weapon)
    if not klass:
        raise GenerateError("Unknown weapon")
    kit = PART_KITS[klass]
    raw_parts = body.get("parts")
    if not isinstance(raw_parts, dict):
        raw_parts = {}
    concept = body.get("concept")
    if not isinstance(concept, dict):
        concept = {}
    parts = []
    for part_id, label in kit:
        slot = raw_parts.get(part_id)
        if not isinstance(slot, dict):
            slot = {}
        parts.append({
            "id": part_id,
            "label": label,
            "text": _clip(slot.get("text"), 800),
            "refs": _sanitize_refs(slot.get("refs")),
            "strength": clamp_strength(slot.get("strength") if slot.get("strength") is not None else slot.get("i2iStrength")),
        })
    return {
        "weapon": weapon,
        "klass": klass,
        "name": _clip(body.get("name"), 32) or "Draft1",
        "concept": {
            "text": _clip(concept.get("text"), 2000),
            "refs": _sanitize_refs(concept.get("refs")),
            "strength": clamp_strength(
                concept.get("strength") if concept.get("strength") is not None else body.get("strength")
            ),
        },
        "parts": parts,
    }


def _ref_from_bytes(payload: bytes, ctype: str) -> dict[str, str] | None:
    if not payload:
        return None
    mime = str(ctype or "image/png").split(";", 1)[0].strip().lower()
    if mime not in {"image/jpeg", "image/png", "image/webp"}:
        mime = "image/png"
    data = base64.b64encode(payload).decode("ascii")
    if not data or len(data) > MAX_REF_CHARS:
        return None
    return {"mime": mime, "data": data}


def _load_ref_pointer(src: str) -> dict[str, str] | None:
    raw = str(src or "").strip()
    if not raw:
        return None
    if raw.startswith("data:image/"):
        match = re.match(r"^data:(image/(?:jpeg|png|webp));base64,([\s\S]+)$", raw, re.I)
        if not match:
            return None
        data = "".join(match.group(2).split())
        if not data or len(data) > MAX_REF_CHARS:
            return None
        return {"mime": match.group(1).lower(), "data": data}
    path = _REF_PATH.search(raw)
    if path:
        found = read_local_ref(path.group(1), path.group(2), int(path.group(3)))
        if found:
            return _ref_from_bytes(*found)
    if raw.startswith("https://") or raw.startswith("http://"):
        try:
            req = urllib.request.Request(raw, method="GET")
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = resp.read()
                ctype = str(resp.headers.get("Content-Type") or "image/png")
        except (OSError, urllib.error.URLError):
            return None
        if payload and len(payload) <= 4_000_000:
            return _ref_from_bytes(payload, ctype)
    return None


def _sanitize_refs(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    cleaned = []
    for item in raw:
        if len(cleaned) >= MAX_REFS:
            break
        if isinstance(item, str):
            loaded = _load_ref_pointer(item)
            if loaded:
                cleaned.append(loaded)
            continue
        if not isinstance(item, dict):
            continue
        mime = str(item.get("mime") or "").strip().lower()
        data = "".join(str(item.get("data") or "").split())
        if mime in {"image/jpeg", "image/png", "image/webp"} and data and len(data) <= MAX_REF_CHARS:
            cleaned.append({"mime": mime, "data": data})
            continue
        loaded = _load_ref_pointer(str(item.get("src") or item.get("url") or ""))
        if loaded:
            cleaned.append(loaded)
    return cleaned


def blueprint_has_notes(blueprint: dict) -> bool:
    if blueprint["concept"]["text"] or blueprint["concept"]["refs"]:
        return True
    return any(part["text"] or part["refs"] for part in blueprint["parts"])


def blueprint_text(blueprint: dict) -> str:
    lines = [
        f"Weapon: {blueprint['weapon']}",
        f"Class: {blueprint['klass']}",
        f"Name: {blueprint['name']}",
        f"Overall notes: {blueprint['concept']['text'] or '(empty)'}",
        f"Overall refs: {len(blueprint['concept']['refs'])}",
        f"Overall i2i strength: {int(round(float(blueprint['concept'].get('strength') or DEFAULT_STRENGTH) * 100))}%",
    ]
    for part in blueprint["parts"]:
        lines.append(f"{part['label']} notes: {part['text'] or '(empty)'}")
        lines.append(f"{part['label']} refs: {len(part['refs'])}")
        lines.append(
            f"{part['label']} i2i strength: {int(round(float(part.get('strength') or DEFAULT_STRENGTH) * 100))}%"
        )
    return "\n".join(lines)


def collect_refs(blueprint: dict) -> list[dict[str, str]]:
    refs = list(blueprint["concept"]["refs"])
    for part in blueprint["parts"]:
        for ref in part["refs"]:
            if len(refs) >= MAX_REFS:
                return refs
            refs.append(ref)
    return refs[:MAX_REFS]


def compose_prompt(blueprint: dict, revision: bool = False) -> str:
    model = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI).strip()
    key = os.environ["GEMINI_API_KEY"].strip()
    lead = COMPOSE_REVISION + "\n\n" if revision else ""
    parts: list[dict[str, Any]] = [{"text": lead + blueprint_text(blueprint)}]
    for ref in collect_refs(blueprint):
        parts.append({"inline_data": {"mime_type": ref["mime"], "data": ref["data"]}})
    payload = _http_json(
        "POST",
        GEMINI_URL.format(model=model),
        {"Content-Type": "application/json", "x-goog-api-key": key},
        {
            "systemInstruction": {"parts": [{"text": COMPOSE_SYSTEM}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 512,
                "thinkingConfig": {"thinkingBudget": 0},
            },
        },
        timeout=25,
    )
    text = _gemini_text(payload)
    if not text:
        raise GenerateError("Composer returned an empty prompt", 502)
    return text


def _gemini_text(payload: dict) -> str:
    for candidate in payload.get("candidates") or []:
        content = candidate.get("content") or {}
        for part in content.get("parts") or []:
            text = str(part.get("text") or "").strip()
            if text:
                return text[:1500]
    return ""


def _fal_headers() -> dict[str, str]:
    return {
        "Authorization": f"Key {os.environ['FAL_KEY'].strip()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _fal_image_url(payload: dict) -> str:
    images = payload.get("images")
    if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, dict) and first.get("url"):
            return str(first["url"]).strip()
        if isinstance(first, str) and first.strip():
            return first.strip()
    image = payload.get("image")
    if isinstance(image, dict) and image.get("url"):
        return str(image["url"]).strip()
    if isinstance(image, str) and image.strip():
        return image.strip()
    return ""


def resolve_base_src(src: str) -> str:
    raw = str(src or "").strip()
    if raw.startswith("data:image/"):
        return raw
    if "/api/workshop/still/" in raw:
        commit_id = raw.rstrip("/").rsplit("/", 1)[-1]
        found = read_local_still(commit_id)
        if found:
            payload, ctype = found
            return f"data:{ctype};base64,{base64.b64encode(payload).decode('ascii')}"
    if raw.startswith("https://") or raw.startswith("http://"):
        return raw
    return ""


def submit_fal(model: str, body: dict) -> dict:
    payload = _http_json("POST", FAL_QUEUE.format(model=model), _fal_headers(), body, timeout=25)
    ready = _fal_image_url(payload)
    if ready:
        return {"done": ready, "model": model}
    request_id = str(payload.get("request_id") or "").strip()
    if not request_id:
        raise GenerateError("Painter did not start", 502, refund=True)
    payload["model"] = model
    return payload


def clamp_strength(raw: Any) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = DEFAULT_STRENGTH
    if value > 1:
        value = value / 100.0
    return max(0.0, min(1.0, round(value, 2)))


def submit_flux(prompt: str, base_src: str = "", strength: float = DEFAULT_STRENGTH) -> dict:
    source = resolve_base_src(base_src)
    if source:
        return submit_fal(
            "fal-ai/flux/dev/image-to-image",
            {
                "prompt": prompt,
                "image_url": source,
                "strength": clamp_strength(strength),
                "num_images": 1,
                "output_format": "png",
                "enable_safety_checker": True,
            },
        )
    model = (os.environ.get("FAL_MODEL") or DEFAULT_FAL).strip()
    return submit_fal(
        model,
        {
            "prompt": prompt,
            "image_size": {"width": STILL_W, "height": STILL_H},
            "num_images": 1,
            "output_format": "png",
            "enable_safety_checker": True,
        },
    )


def poll_flux(job: dict) -> str:
    if job.get("done"):
        return str(job["done"])
    model = str(job.get("model") or os.environ.get("FAL_MODEL") or DEFAULT_FAL).strip()
    request_id = str(job.get("request_id") or "").strip()
    status_url = str(job.get("status_url") or "").strip()
    response_url = str(job.get("response_url") or "").strip()
    if not status_url.startswith("https://"):
        status_url = f"https://queue.fal.run/{model}/requests/{request_id}/status"
    if not response_url.startswith("https://"):
        response_url = f"https://queue.fal.run/{model}/requests/{request_id}"
    headers = _fal_headers()
    deadline = time.time() + 22
    delay = 0.5
    while time.time() < deadline:
        time.sleep(delay)
        result = _http_json("GET", status_url, headers, timeout=15)
        status = str(result.get("status") or "")
        if status == "COMPLETED":
            done = _http_json("GET", response_url, headers, timeout=20)
            sample = _fal_image_url(done)
            if not sample:
                raise GenerateError("Painter returned no still")
            return sample
        if status in {"FAILED", "ERROR", "CANCELLED"}:
            raise GenerateError("Painter failed")
        delay = min(delay * 1.4, 2.0)
    raise GenerateError("Painter timed out")


def _fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
    if not raw or len(raw) > 4_000_000:
        raise GenerateError("Still is empty", 502, refund=True)
    return raw


def _load_rgba(raw: bytes) -> Image.Image:
    image = Image.open(BytesIO(raw))
    return image.convert("RGBA")


def has_cutout(image: Image.Image) -> bool:
    alpha = image.getchannel("A")
    hist = alpha.histogram()
    clear = sum(hist[:16])
    return clear > (image.size[0] * image.size[1] * 0.04)


def faces_right(image: Image.Image) -> bool:
    alpha = image.getchannel("A")
    bbox = alpha.getbbox()
    if not bbox:
        return False
    crop = alpha.crop(bbox)
    width, height = crop.size
    band = max(1, int(width * 0.18))
    left = sum(crop.crop((0, 0, band, height)).getdata())
    right = sum(crop.crop((width - band, 0, width, height)).getdata())
    return right < left * 0.88


def encode_png(image: Image.Image) -> str:
    buf = BytesIO()
    image.save(buf, format="PNG", optimize=True)
    return f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def punch_still(sample: str) -> Image.Image:
    last_error: Exception | None = None
    for _ in range(REMBG_TRIES):
        try:
            job = submit_fal("fal-ai/imageutils/rembg", {"image_url": sample})
            punched = poll_flux(job)
            image = _load_rgba(_fetch_bytes(punched))
            if has_cutout(image):
                return image
        except GenerateError as error:
            last_error = error
    raise GenerateError("Cutout failed", 502, refund=True) from last_error


def face_left(image: Image.Image) -> Image.Image:
    if faces_right(image):
        return image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return image


def prep_still(sample: str) -> str:
    return encode_png(face_left(punch_still(sample)))


def _raw_from_src(src: str) -> bytes:
    raw = str(src or "").strip()
    if raw.startswith("data:image/"):
        return base64.b64decode(raw.split(",", 1)[1])
    resolved = resolve_base_src(raw) or raw
    if resolved.startswith("data:image/"):
        return base64.b64decode(resolved.split(",", 1)[1])
    if resolved.startswith("http"):
        return _fetch_bytes(resolved)
    raise GenerateError("Still is missing", 400)


def prep_existing_still(src: str) -> str:
    source = resolve_base_src(src) or str(src or "").strip()
    if not source:
        raise GenerateError("Still is missing", 400)
    try:
        return prep_still(source)
    except GenerateError:
        image = _load_rgba(_raw_from_src(src))
        if not has_cutout(image):
            raise GenerateError("Cutout failed", 502)
        return encode_png(face_left(image))


def still_src(sample: str) -> str:
    req = urllib.request.Request(sample, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return sample
    if not raw or len(raw) > 4_000_000:
        return sample
    if ctype not in {"image/jpeg", "image/png", "image/webp"}:
        ctype = "image/png"
    return f"data:{ctype};base64,{base64.b64encode(raw).decode('ascii')}"


def run_generate(user_id: int, body: dict) -> dict[str, Any]:
    blueprint = sanitize_blueprint(body)
    if not blueprint_has_notes(blueprint):
        raise GenerateError("Write a concept in chat first")
    require_keys()
    cap = daily_cap()
    used = generate_usage(user_id)
    if used >= cap:
        raise GenerateError(f"Daily generate cap reached ({cap})", 429)
    base_src = str(body.get("base_src") or "")
    prompt = compose_prompt(blueprint, revision=bool(resolve_base_src(base_src)))
    try:
        used, cap = reserve_generate(user_id, cap)
    except ValueError as error:
        raise GenerateError(str(error), 429) from error
    try:
        job = submit_flux(prompt, base_src, body.get("strength") if body.get("strength") is not None else blueprint["concept"].get("strength"))
        sample = poll_flux(job)
        src = prep_still(sample)
    except GenerateError as error:
        refund_generate(user_id)
        raise error
    return {
        "src": src,
        "prompt": prompt,
        "used": used,
        "cap": cap,
        "remaining": max(0, cap - used),
    }


def repair_stills(user_id: int) -> dict[str, Any]:
    require_keys()
    repaired = 0
    skipped = 0
    failed = 0
    for commit in list_all_commits(user_id):
        src = str(commit.get("src") or "").strip()
        if not src:
            skipped += 1
            continue
        try:
            next_src = prep_existing_still(src)
            replace_still(user_id, commit["id"], next_src)
            repaired += 1
        except (GenerateError, ValueError, OSError, urllib.error.URLError):
            failed += 1
    return {"ok": True, "repaired": repaired, "skipped": skipped, "failed": failed}
