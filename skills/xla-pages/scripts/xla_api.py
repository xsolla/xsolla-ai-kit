#!/usr/bin/env python3
"""The XLA Pages API, called directly: game records with their attributes, tags, media and
payment methods. Shop Builder pages stay with the CLI (xla_common.py).

Standard library only. Every script runs under `python3 -I`.

Read from the API's own OpenAPI document and from live reads on 2026-12-01:
- routes have no `/v1` prefix (the docs page is at `/v1/docs`, the document at `/openapi.json`);
- `/pub/*` is anonymous; `/integration/*` takes the bearer token `xsolla auth get-token` prints,
  which lasts about a day;
- an Integration list has no filter by slug or project, and one token sees every project's rows;
- a game in `draft`, `legal_hold` or `banned` is hidden from `/pub`; every other status is public,
  `retired` and `delisted` included;
- `DELETE /integration/games/{id}` sets `retired`: the row and its slug stay, and it turns public.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://xla-pages.xsolla.com"
PAGE_SIZE = 50  # the API's maximum; a larger size is a 400, not clamped
MAX_PAGES = 400
TIMEOUT = 30
RETRIES = 4

STATUSES = ("draft", "unclaimed", "announced", "early_access", "released", "end_of_life",
            "legal_hold", "banned", "delisted", "retired")
HIDDEN_STATUSES = frozenset({"draft", "legal_hold", "banned"})
ROLES = ("game", "provider", "crypto", "influencer")
MEDIA_TYPES = ("icon", "cover", "media")

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ATTRIBUTE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PROVIDER_MODE_RE = re.compile(r"^[a-z0-9][a-z0-9 ._-]{0,99}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")

# Every request a script may make. Anything else is refused before the network is touched.
# Left out on purpose: every DELETE (a game's only retires it and makes it public), multipart
# upload, tag and media edits, webhooks.
_ROUTES = (
    ("GET", "/ping"),
    ("GET", "/integration/games"),
    ("GET", "/integration/games/{id}"),
    ("POST", "/integration/games"),
    ("PUT", "/integration/games/{id}"),
    ("POST", "/integration/games/{id}/attributes"),
    ("PUT", "/integration/games/{id}/attributes/{key}"),
    ("PUT", "/integration/games/{id}/payment-methods"),
    ("PUT", "/integration/games/{id}/role"),
    ("GET", "/integration/tags"),
    ("POST", "/integration/tags"),
    ("GET", "/integration/media"),
    ("POST", "/integration/files/from-url"),
    ("GET", "/pub/catalog/games"),
    ("GET", "/pub/games/{slug}/core-attributes"),
)
ALLOWED = tuple((method, re.compile(re.sub(r"\{[a-z]+\}", "[^/]+", path))) for method, path in _ROUTES)

_token: str | None = None
_token_expires = 0.0


class ApiError(RuntimeError):
    """The API refused or failed, or a request outside the list was asked for."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- token


def execute_token() -> str:
    """`xsolla auth get-token`. Tests replace this function."""
    try:
        result = subprocess.run(
            ["xsolla", "auth", "get-token"], capture_output=True, text=True, encoding="utf-8", check=False
        )
    except OSError:
        raise ApiError("the Xsolla CLI is not installed; the API token comes from `xsolla auth get-token`") from None
    if result.returncode:
        raise ApiError("xsolla auth get-token failed; ask the user to run `xsolla auth login` in their own terminal")
    return (result.stdout or "").strip()


def token_expiry(value: str) -> float | None:
    """The `exp` of a JWT, or None when the value is not one. Nothing is verified here."""
    parts = value.split(".")
    if len(parts) != 3:
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except ValueError:  # bad base64, bad UTF-8 or bad JSON
        return None
    exp = payload.get("exp") if isinstance(payload, dict) else None
    return float(exp) if isinstance(exp, (int, float)) and not isinstance(exp, bool) else None


def token() -> str:
    """The CLI's token, read once and never printed, logged or written to a file."""
    global _token, _token_expires
    if _token is None:
        value = execute_token()
        expires = token_expiry(value)
        if expires is None:
            raise ApiError("xsolla auth get-token did not print a token; ask the user to run `xsolla auth login`")
        _token, _token_expires = value, expires
    if _token_expires <= time.time() + 60:
        _token = None
        raise ApiError("the CLI's token has expired; ask the user to run `xsolla auth login` in their own terminal")
    return _token


def forget_token() -> None:
    global _token
    _token = None


# --------------------------------------------------------------------------- requests


def send(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, object, dict]:
    """One HTTP request: (status, parsed body, response headers). Tests replace this function."""
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, _parse(response.read()), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, _parse(exc.read()), dict(exc.headers or {})
    except (OSError, ValueError) as exc:
        raise ApiError(f"the XLA Pages API did not answer {method} {urllib.parse.urlsplit(url).path}: {exc}") from None


def _parse(raw: bytes) -> object:
    try:
        return json.loads(raw) if raw and raw.strip() else None
    except ValueError:
        return None


def pause(seconds: float) -> None:
    """Wait out a rate limit. Tests replace this function."""
    time.sleep(seconds)


def allowed(method: str, path: str) -> bool:
    return any(method == known and pattern.fullmatch(path) for known, pattern in ALLOWED)


def is_public(path: str) -> bool:
    return path == "/ping" or path.startswith("/pub/")


def _reason(answer: object) -> str:
    """The reason in an RFC 7807 error body, without echoing anything else back."""
    if not isinstance(answer, dict):
        return ""
    parts = [str(answer[key]) for key in ("detail", "title") if answer.get(key)][:1]
    for item in answer.get("errors") or []:
        if isinstance(item, dict) and item.get("message"):
            parts.append(f"{item.get('location', '')} {item['message']}".strip())
    return "; ".join(parts)[:500]


def call(method: str, path: str, *, params: dict | None = None, body: object = None,
         expect: tuple[int, ...] = (200,)) -> object:
    """Make one listed request and return its parsed body. A status outside `expect` raises."""
    if not allowed(method, path):
        raise ApiError(f"{method} {path} is not a request this skill makes")
    url = API_URL + path + ("?" + urllib.parse.urlencode(params) if params else "")
    headers = {"Accept": "application/json"}
    if not is_public(path):
        headers["Authorization"] = "Bearer " + token()
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    for attempt in range(RETRIES):
        status, answer, response_headers = send(method, url, headers, data)
        if status != 429 or attempt == RETRIES - 1:
            break
        # A 429 means the request was not processed, so sending it again is safe for a write too.
        pause(_retry_after(response_headers))
    if status not in expect:
        hint = {401: " (the token was refused; ask the user to run `xsolla auth login`)",
                403: " (this account may not use the Integration surface)"}.get(status, "")
        raise ApiError(f"{method} {path} answered {status}{hint}: {_reason(answer) or 'no reason given'}", status)
    return answer


def _retry_after(headers: dict) -> float:
    lowered = {str(key).lower(): value for key, value in headers.items()}
    for name in ("retry-after", "x-ratelimit-reset"):
        try:
            return min(max(float(lowered[name]), 1.0), 60.0)
        except (KeyError, TypeError, ValueError):
            continue
    return 2.0


def seg(value: object) -> str:
    """One path segment, quoted."""
    return urllib.parse.quote(str(value), safe="")


def listing(path: str, params: dict | None = None) -> list:
    """Every row of a paged list. Integration lists carry `pagination`; `/pub` ones end on a short page."""
    rows: list = []
    for page in range(1, MAX_PAGES + 1):
        answer = call("GET", path, params={**(params or {}), "page": page, "size": PAGE_SIZE})
        data = (answer.get("data") if isinstance(answer, dict) else None) or []
        if not isinstance(data, list):
            raise ApiError(f"GET {path} returned an unexpected shape")
        rows += data
        pagination = answer.get("pagination") if isinstance(answer, dict) else None
        last = page >= int(pagination.get("total_pages") or 1) if isinstance(pagination, dict) else len(data) < PAGE_SIZE
        if last:
            return rows
    raise ApiError(f"GET {path} has more than {MAX_PAGES} pages")


# --------------------------------------------------------------------------- readers


def preflight() -> None:
    """The two checks before anything else: the host answers, and the token opens the Integration surface."""
    call("GET", "/ping")
    call("GET", "/integration/games", params={"size": 1})


def list_games() -> list[dict]:
    """Every game row of every project: id, slug, status, project_id. The caller filters by project."""
    return listing("/integration/games")


def own_game(state: dict, project_id: str) -> dict:
    """Refuse a game whose stored record belongs to another project.

    The API doesn't scope by project: one token reads and writes every project's games, and the
    lists carry no project filter. The scripts pick their games by the list row's `project_id`,
    so a bug in that pick would land on another project's game. This check reads the project from
    the game's own record, and every caller runs it before it writes to the game.
    """
    if state.get("project_id") != str(project_id):
        raise ApiError(f"game {state.get('id')} ({state.get('slug')}) belongs to project {state.get('project_id')}, "
                       f"not {project_id}; nothing was written to it")
    return state


def read_game(game_id: str, tags: bool = False, media: bool = False) -> dict:
    """One game as stored: status, attributes, extra_data and, when asked for, its genres and media."""
    answer = call("GET", f"/integration/games/{seg(game_id)}")
    game = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(game, dict) or "slug" not in game:
        raise ApiError("GET /integration/games/{id} returned an unexpected shape")
    state = {
        "id": str(game.get("id")),
        "slug": game["slug"],
        "status": game.get("status"),
        "project_id": None if game.get("project_id") is None else str(game["project_id"]),
        "attributes": game.get("attributes") or [],
        "extra_data": game.get("extra_data") or {},
        "genres": None,
        "media": None,
    }
    if tags:
        rows = listing("/integration/tags", {"game_id": state["id"], "tag_type": "genre"})
        state["genres"] = sorted(str(row.get("tag_value")) for row in rows)
    if media:
        rows = listing("/integration/media", {"game_id": state["id"]})
        state["media"] = sorted(([str(row.get("media_type")), row.get("media_order") or 0] for row in rows),
                                key=lambda slot: (slot[0], slot[1]))
    return state


def plain_attributes(state: dict) -> dict:
    """{key: value} of the attributes that are neither localized nor owned by an integration client."""
    return {item["key"]: item.get("value") for item in state["attributes"]
            if isinstance(item, dict) and not item.get("locale") and not item.get("owner_client_id")}


def special_attribute_keys(state: dict) -> set:
    """Keys that exist in a localized or client-owned form, which the scripts leave alone."""
    return {item["key"] for item in state["attributes"]
            if isinstance(item, dict) and (item.get("locale") or item.get("owner_client_id"))}


def payment_methods(value: object) -> list[dict]:
    """A payment-method list in one comparable form: id, payment_method_id and countries, in order."""
    out = []
    for entry in value if isinstance(value, list) else []:
        if isinstance(entry, dict):
            out.append({"id": entry.get("id"), "payment_method_id": entry.get("payment_method_id"),
                        "countries": list(entry.get("countries") or [])})
    return out


def is_visible(status: object) -> bool:
    return status in STATUSES and status not in HIDDEN_STATUSES


def pub_game(slug: str) -> dict | None:
    """What the public surface serves for a slug, or None when it serves nothing (404)."""
    try:
        answer = call("GET", f"/pub/games/{seg(slug)}/core-attributes")
    except ApiError as exc:
        if exc.status == 404:
            return None
        raise
    data = answer.get("data") if isinstance(answer, dict) else None
    return data if isinstance(data, dict) else None


def pub_slugs(project_id: str, mode: str | None = None) -> set:
    """The slugs one public listing returns. `mode` is sent as given."""
    params = {"publisher_project_id": project_id, **({"mode": mode} if mode else {})}
    return {str(tile.get("slug")) for tile in listing("/pub/catalog/games", params) if isinstance(tile, dict)}
