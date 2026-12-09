"""A stateful stand-in for the XLA Pages API, with invented values. It replaces `xla_api.send`.

It follows the API's published contract where the scripts depend on it: PUT replaces a game and
leaves `attributes` and `extra_data` alone when they are left out; the payment-methods and role
routes change one key of `extra_data`; one icon, one cover and one image per `media_order`; a
duplicate tag or attribute is a 409; `/pub` hides draft, legal_hold and banned; a game flagged
`extra_data.provider` is in the provider:true listing and in no other, except role: and slug:.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import time
import urllib.parse

PROJECT = "100200"
OTHER_PROJECT = "999000"
MERCHANT = 4242
STATUSES = ("draft", "unclaimed", "announced", "early_access", "released", "end_of_life",
            "legal_hold", "banned", "delisted", "retired")
HIDDEN = {"draft", "legal_hold", "banned"}
ROLES = ("game", "provider", "crypto", "influencer")
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def make_token(expires_in: int = 3600) -> str:
    def part(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return ".".join((part({"alg": "RS256"}), part({"exp": int(time.time()) + expires_in, "sub": "tester"}), "signature"))


TOKEN = make_token()


class StandInApi:
    def __init__(self) -> None:
        self.games: dict[str, dict] = {}
        self.tags: list[dict] = []
        self.media: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[tuple[str, str, object]] = []
        self.fail: tuple[str, str] | None = None  # (method, part of the path): answer 500 once
        self.throttle = 0  # answer 429 to this many requests
        self.broken_filters = False  # a payment filter that matches everything
        self.counter = 0
        quest = self.add("acme-quest", "released", PROJECT,
                         {"title": "Acme Quest", "short_description": "A quest."},
                         {"platforms": ["Windows"], "storefront": [{"mode": "buy"}], "project_id": "555001",
                          "payment_methods": [{"id": "acmepay", "payment_method_id": 7001, "countries": []}]})
        self.games[quest]["attributes"].append({"key": "tagline", "value": "Go.", "locale": "en-US", "owner_client_id": None})
        self.tags.append({"id": self.new_id(), "game_id": quest, "tag_type": "genre", "tag_value": "Puzzle"})
        for kind, order in (("cover", None), ("icon", None), ("media", 1)):
            self.media.append({"id": self.new_id(), "game_id": quest, "media_type": kind, "media_order": order,
                               "url": f"https://cdn.example.test/{kind}-{order or 0}.png"})
        self.add("acme-coin", "released", PROJECT, {"title": "Acme Coin"}, {"provider": True, "storefront": []})
        self.add("old-draft", "draft", PROJECT, {"title": "Old Draft"}, {})
        self.add("foreign-game", "released", OTHER_PROJECT, {"title": "Foreign"}, {})

    # ----------------------------------------------------------------- state

    def new_id(self) -> str:
        self.counter += 1
        return f"00000000-0000-4000-8000-{self.counter:012d}"

    def add(self, slug: str, status: str, project: str, attributes: dict, extra: dict) -> str:
        game_id = self.new_id()
        self.games[game_id] = {
            "id": game_id, "slug": slug, "status": status, "project_id": project,
            "attributes": [{"key": k, "value": v, "locale": None, "owner_client_id": None} for k, v in attributes.items()],
            "extra_data": copy.deepcopy(extra), "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
        }
        return game_id

    def game(self, slug: str) -> dict | None:
        return next((g for g in self.games.values() if g["slug"] == slug), None)

    def plain(self, slug: str) -> dict:
        return {a["key"]: a["value"] for a in self.game(slug)["attributes"] if not a["locale"] and not a["owner_client_id"]}

    def writes(self) -> list[tuple[str, str]]:
        return [call for call in self.calls if call[0] != "GET"]

    # ----------------------------------------------------------------- transport

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, object, dict]:
        parts = urllib.parse.urlsplit(url)
        path, query = parts.path, {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
        payload = json.loads(body) if body else None
        self.calls.append((method, path))
        self.bodies.append((method, path, payload))
        if self.throttle:
            self.throttle -= 1
            return 429, {"title": "Too Many Requests", "status": 429}, {"Retry-After": "1"}
        if path.startswith("/integration/") and headers.get("Authorization") != "Bearer " + TOKEN:
            return 401, {"title": "Unauthorized", "status": 401, "detail": "missing or invalid bearer token"}, {}
        if self.fail and self.fail[0] == method and self.fail[1] in path:
            self.fail = None
            return 500, {"title": "Internal Server Error", "status": 500}, {}
        status, answer = self.route(method, path, query, payload)
        return status, answer, {}

    @staticmethod
    def error(status: int, detail: str) -> tuple[int, dict]:
        return status, {"title": "Error", "status": status, "detail": detail}

    def page(self, rows: list, query: dict, paginate: bool = True) -> tuple[int, dict]:
        page, size = int(query.get("page", 1)), int(query.get("size", 20) or 20)
        if size > 50:
            return self.error(400, "size above 50")
        answer: dict = {"data": copy.deepcopy(rows[(page - 1) * size: page * size])}
        if paginate:
            answer["pagination"] = {"page": page, "size": size, "total_items": len(rows),
                                    "total_pages": max(1, -(-len(rows) // size))}
        return 200, answer

    def route(self, method: str, path: str, query: dict, body: object) -> tuple[int, dict | None]:
        if (method, path) == ("GET", "/ping"):
            return 200, {"message": "pong"}
        if (method, path) == ("GET", "/integration/games"):
            return self.page([{k: g[k] for k in ("id", "slug", "status", "project_id", "created_at", "updated_at")}
                              for g in self.games.values()], query)
        if (method, path) == ("POST", "/integration/games"):
            return self.write_game(None, body)
        if (method, path) == ("GET", "/integration/tags"):
            return self.page([t for t in self.tags if query.get("game_id") in (None, t["game_id"])
                              and query.get("tag_type") in (None, t["tag_type"])], query)
        if (method, path) == ("POST", "/integration/tags"):
            return self.add_tag(body)
        if (method, path) == ("GET", "/integration/media"):
            return self.page([m for m in self.media if query.get("game_id") in (None, m["game_id"])], query)
        if (method, path) == ("POST", "/integration/files/from-url"):
            return self.add_media(body)
        if (method, path) == ("GET", "/pub/catalog/games"):
            return self.catalog(query)
        if match := re.fullmatch(r"/pub/games/([^/]+)/core-attributes", path):
            return self.core_attributes(urllib.parse.unquote(match.group(1))) if method == "GET" else self.error(405, "method")
        if match := re.fullmatch(r"/integration/games/([^/]+)(/.*)?", path):
            game = self.games.get(match.group(1))
            if not game:
                return self.error(404, "game not found")
            rest = match.group(2) or ""
            if rest == "" and method == "GET":
                return 200, {"data": copy.deepcopy(game)}
            if rest == "" and method == "PUT":
                return self.write_game(game, body)
            if rest == "/attributes" and method == "POST":
                return self.add_attribute(game, body)
            if (key := re.fullmatch(r"/attributes/([^/]+)", rest)) and method == "PUT":
                return self.set_attribute(game, urllib.parse.unquote(key.group(1)), body)
            if rest == "/payment-methods" and method == "PUT":
                game["extra_data"]["payment_methods"] = copy.deepcopy(body["payment_methods"])
                return 200, {"data": copy.deepcopy(body["payment_methods"])}
            if rest == "/role" and method == "PUT":
                if body.get("role") not in ROLES:
                    return self.error(422, "role outside the vocabulary")
                game["extra_data"]["role"] = body["role"]
                return 200, {"data": body["role"]}
        return self.error(404, "no such route")

    # ----------------------------------------------------------------- integration

    def write_game(self, game: dict | None, body: object) -> tuple[int, dict]:
        if not isinstance(body, dict) or any(not body.get(key) for key in ("slug", "status", "project_id")):
            return self.error(422, "slug, status and project_id are required")
        if not SLUG.fullmatch(body["slug"]) or body["status"] not in STATUSES:
            return self.error(422, "slug or status is invalid")
        for key in ("attributes", "extra_data"):
            if key in body and body[key] is None:
                return self.error(400, f"{key} is null; send the empty form to clear it")
        owner = self.game(body["slug"])
        if owner and owner is not game:
            return self.error(409, "slug is taken")
        if game is None:
            game = self.games[self.add(body["slug"], body["status"], body["project_id"], {}, {})]
            created = True
        else:
            game.update({"slug": body["slug"], "status": body["status"], "project_id": body["project_id"]})
            created = False
        if "attributes" in body:
            game["attributes"] = [{"key": a["key"], "value": a["value"], "locale": a.get("locale"),
                                   "owner_client_id": a.get("owner_client_id")} for a in body["attributes"]]
        if "extra_data" in body:
            game["extra_data"] = copy.deepcopy(body["extra_data"])
        game["updated_at"] = f"2026-01-02T00:00:{self.counter % 60:02d}Z"
        return (201 if created else 200), {"data": copy.deepcopy(game)}

    def add_attribute(self, game: dict, body: dict) -> tuple[int, dict]:
        if any(a["key"] == body["key"] and not a["locale"] and not a["owner_client_id"] for a in game["attributes"]):
            return self.error(409, "attribute exists")
        item = {"key": body["key"], "value": body["value"], "locale": None, "owner_client_id": None}
        game["attributes"].append(item)
        return 201, {"data": copy.deepcopy(item)}

    def set_attribute(self, game: dict, key: str, body: dict) -> tuple[int, dict]:
        for item in game["attributes"]:
            if item["key"] == key and not item["locale"] and not item["owner_client_id"]:
                item["value"] = body["value"]
                return 200, {"data": copy.deepcopy(item)}
        return self.error(404, "attribute not found")

    def add_tag(self, body: dict) -> tuple[int, dict]:
        if body["game_id"] not in self.games:
            return self.error(404, "game not found")
        if any(all(t[k] == body[k] for k in ("game_id", "tag_type", "tag_value")) for t in self.tags):
            return self.error(409, "tag exists")
        tag = {"id": self.new_id(), **{k: body[k] for k in ("game_id", "tag_type", "tag_value")}}
        self.tags.append(tag)
        return 201, {"data": copy.deepcopy(tag)}

    def add_media(self, body: dict) -> tuple[int, dict]:
        if body["game_id"] not in self.games:
            return self.error(404, "game not found")
        if not str(body.get("source_url", "")).startswith("https://"):
            return self.error(400, "source_url must be https")
        order = body.get("media_order") if body["media_type"] == "media" else None
        if any(m["game_id"] == body["game_id"] and m["media_type"] == body["media_type"] and m["media_order"] == order
               for m in self.media):
            return self.error(409, "the slot is taken")
        row = {"id": self.new_id(), "game_id": body["game_id"], "media_type": body["media_type"], "media_order": order,
               "url": f"https://cdn.example.test/{self.counter}.png"}
        self.media.append(row)
        return 201, {"uid": row["id"], "url": row["url"], "game_id": row["game_id"], "media_type": row["media_type"],
                     "source_url": body["source_url"]}

    # ----------------------------------------------------------------- public

    def catalog(self, query: dict) -> tuple[int, dict]:
        project, mode = query.get("publisher_project_id"), query.get("mode")
        if not project:
            return self.error(422, "publisher_project_id is required")
        tiles = []
        for game in self.games.values():
            extra = game["extra_data"]
            if game["project_id"] != project or game["status"] in HIDDEN:
                continue
            flagged = extra.get("provider") is True
            methods = [m for m in extra.get("payment_methods") or [] if isinstance(m.get("payment_method_id"), int)]
            if mode is None:
                keep = not flagged
            elif mode == "provider:true":
                keep = flagged
            elif mode.startswith("slug:"):
                keep = game["slug"] == mode[5:]
            elif mode.startswith("role:"):
                keep = extra.get("role", "game") == mode[5:]
            elif mode.startswith("payment:"):
                keep = not flagged and (self.broken_filters or any(str(m["payment_method_id"]) == mode[8:] for m in methods))
            elif mode.startswith("provider_name:"):
                keep = not flagged and any(str(m["id"]).strip().lower() == mode[14:] for m in methods)
            elif mode in ("buy", "top_up"):
                keep = not flagged and any(s.get("mode") == mode for s in extra.get("storefront") or [])
            else:
                return self.error(422, "mode is invalid")
            if keep:
                tiles.append({"slug": game["slug"], "title": self.plain(game["slug"]).get("title", "")})
        return self.page(tiles, query, paginate=False)

    def core_attributes(self, slug: str) -> tuple[int, dict]:
        game = self.game(slug)
        if not game or game["status"] in HIDDEN:
            return self.error(404, "game not found")
        plain = self.plain(slug)
        return 200, {"data": {"game_id": game["id"], "slug": slug, "title": plain.get("title", ""),
                              "payment_methods": copy.deepcopy(game["extra_data"].get("payment_methods") or []),
                              "attributes": plain, "extra_data": copy.deepcopy(game["extra_data"])}}
