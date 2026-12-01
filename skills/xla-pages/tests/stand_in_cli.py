"""A stateful stand-in for `xsolla`: the Shop Builder behaviour the xla-pages scripts rely on.

It models what Xsolla CLI 1.10.0 did on a real XLA Pages site on 2026-11-30. All values are invented.
"""

from __future__ import annotations

import copy
import itertools
import json

MERCHANT, PROJECT, SLUG = 1001, 2002, "xla-pages-test"
PATHS, DATA = "ugc-d-paths-games-provider-v2", "ugc-d-data-game-provider-v2"
ROUTE = "#VC:conn-route-params:slug"

# The blocks service: {module: {version: (package, schema fields, default values)}}.
CATALOG = {
    "_xla-pages_hero": {"1.0.7": ("@xla-pages/hero",
                                  ["title", "description", "image", "purchaseSku", "partnerName", "providerSlug"],
                                  {"title": "Default title", "description": "", "image": "", "purchaseSku": "",
                                   "coBrand": {"visible": True}, "provider": "none", "partnerName": "", "providerSlug": ""})},
    "_xla-pages_top-up-packages": {"0.1.0": ("@xla-pages/top-up-packages", ["currencyName", "title"],
                                              {"currencyName": "", "title": "", "provider": "none"})},
    "_xla-pages_top-up": {"0.0.2": ("@xla-pages/top-up", ["gamesJson"], {"gamesJson": "", "providerId": "", "title": ""})},
    "_xla-pages_faq": {"0.0.2": ("@xla-pages/faq", ["faqJson"], {"faqJson": "", "title": "FAQ"})},
}
FLAGS = {
    "duplicate-page": ["--slug", "--page-id"],
    "update-page": ["--slug", "--page-id", "--name", "--path"],
    "add-data-connection": ["--slug", "--page-id", "--provider-id", "--input"],
    "update-block": ["--landing-id", "--data"],
    "update-page-seo": ["--slug", "--page-id", "--canonical-url"],
    "add-page": ["--slug", "--name", "--path", "--type", "--provider-id", "--provider-input"],
    "create-block": ["--slug", "--page-id", "--module", "--block-version"],
    "bind-block-field": ["--slug", "--block-id", "--connection-id", "--field", "--key"],
    "bind-page-seo": ["--slug", "--page-id", "--connection-id", "--field", "--key"],
}


class StandInError(Exception):
    pass


class StandInCli:
    def __init__(self) -> None:
        self.ids = (f"id{n:04d}" for n in itertools.count(1))
        self.calls: list[list[str]] = []
        self.flags = copy.deepcopy(FLAGS)
        self.fail_on: str | None = None  # a command name that fails once reached
        self.context = {"merchant_id": MERCHANT, "project_id": PROJECT}
        self.connections: dict[str, dict] = {"conn-route-params": self._conn("conn-route-params", "route-params-provider", {})}
        self.site = {"_id": "landing0001", "domain": SLUG, "merchantId": MERCHANT, "projectId": PROJECT,
                     "metadata": {}, "pages": []}
        shared = self._add_conn(DATA, {"publisherProjectId": "2002", "slug": ROUTE})
        catalog = self._add_conn("ugc-d-catalog-games-provider-v2", {"publisherProjectId": "2002", "mode": "top_up"})
        self._page("/payment/paysafecard", "Paysafecard", [
            self._block("_xla-pages_hero", "1.0.7", {"title": "Pay with Paysafecard", "description": "Prepaid.",
                                                     "image": "https://cdn.example/p.jpg",
                                                     "coBrand": {"visible": True, "partnerName": "Paysafecard"}}),
            self._block("_xla-pages_top-up", "0.0.2", {"gamesJson": f"#VC:{catalog}:gamesJson", "providerId": "paysafecard",
                                                      "title": "Top up with Paysafecard"}),
            self._block("_xla-pages_faq", "0.0.2", {"faqJson": "[]"}),
        ], canonical="https://x.la/payment/paysafecard")
        dynamic = self._page("/payment/paysafecard/:slug", "Cobrand Paysafecard", [], canonical="https://x.la/payment/paysafecard/:slug",
                             provider_input={"publisherProjectId": "2002", "mode": "payment:11"})
        own = dynamic["dataConnectionId"]
        for block in (
            self._block("_xla-pages_hero", "1.0.7", {"title": f"#VC:{shared}:title", "description": f"#VC:{shared}:shortDescription",
                                                     "image": f"#VC:{shared}:cover", "purchaseSku": f"#VC:{shared}:sku",
                                                     "coBrand": {"visible": True, "partnerName": "Paysafecard"},
                                                     "provider": "paysafecard"}, drop=("partnerName", "providerSlug")),
            self._block("_xla-pages_top-up-packages", "0.1.0", {"currencyName": f"#VC:{shared}:currencyName",
                                                                "title": f"#VC:{shared}:title", "provider": "paysafecard"}),
            self._block("_xla-pages_faq", "0.0.2", {"faqJson": f"#VC:{own}:faqJson"}),
        ):
            self._attach(dynamic, block)

    # ------------------------------------------------------------------ building blocks

    def _conn(self, cid: str, provider: str, provider_input: dict) -> dict:
        return {"id": cid, "dataProviderId": provider, "input": provider_input, "usedBy": []}

    def _add_conn(self, provider: str, provider_input: dict) -> str:
        cid = next(self.ids)
        self.connections[cid] = self._conn(cid, provider, provider_input)
        return cid

    def _block(self, module: str, version: str, fields: dict, drop: tuple = ()) -> dict:
        if version not in CATALOG.get(module, {}):
            raise StandInError(f"unknown version {version} of {module}")
        package, schema, defaults = CATALOG[module][version]
        values = {**copy.deepcopy(defaults), **fields, "translations": {"x": "L:" + next(self.ids)}}
        for key in drop:
            values.pop(key, None)
        return {"_id": next(self.ids), "module": "federated", "devName": package, "hidden": False, "components": [],
                "values": {"blockId": module, "version": version, "host": f"https://cdn.example/{module}/{version}/",
                           "schema": {"properties": {name: {"type": "string"} for name in schema}},
                           "internalBlockValues": values}}

    def _attach(self, page: dict, block: dict) -> None:
        page["blocks"].append(block)
        for value in block["values"]["internalBlockValues"].values():
            if isinstance(value, str) and value.startswith("#VC:"):
                self._use(value.split(":")[1], f"block:{block['_id']}")

    def _use(self, cid: str, usage: str) -> None:
        if cid not in self.connections:
            raise StandInError(f"unknown connection {cid}")
        if usage not in self.connections[cid]["usedBy"]:
            self.connections[cid]["usedBy"].append(usage)

    def _unuse(self, cid: str, usage: str) -> None:
        if cid in self.connections and usage in self.connections[cid]["usedBy"]:
            self.connections[cid]["usedBy"].remove(usage)

    def _page(self, path: str, name: str, blocks: list, canonical: str = "", provider_input: dict | None = None) -> dict:
        page = {"_id": next(self.ids), "name": name, "blocks": [], "metadata": {}, "seo": {"canonicalUrl": canonical}}
        usage = f"page:{page['_id']}"
        if ":" in path:
            match = [c for c in self.connections.values() if c["dataProviderId"] == PATHS and c["input"] == provider_input]
            cid = match[0]["id"] if match else self._add_conn(PATHS, provider_input)
            self._use(cid, usage)
            page.update(path={"type": "dynamic", "pathSegment": path, "connectionId": cid}, providerId=PATHS,
                        dataConnectionId=self._linked(provider_input, usage))
        else:
            page["path"] = {"type": "static", "pathSegment": path}
        for block in blocks:
            self._attach(page, block)
        self.site["pages"].append(page)
        return page

    def _linked(self, provider_input: dict, usage: str) -> str:
        cid = self._add_conn(DATA, {"publisherProjectId": provider_input.get("publisherProjectId"), "slug": ROUTE})
        self._use(cid, usage)
        self._use("conn-route-params", usage)
        return cid

    def page(self, path: str) -> dict | None:
        return next((p for p in self.site["pages"] if p["path"]["pathSegment"] == path), None)

    def _page_by_id(self, page_id: str) -> dict:
        page = next((p for p in self.site["pages"] if p["_id"] == page_id), None)
        if not page:
            raise StandInError(f"page {page_id} not found")
        return page

    def _block_by_id(self, block_id: str) -> dict:
        for page in self.site["pages"]:
            for block in page["blocks"]:
                if block["_id"] == block_id:
                    return block
        raise StandInError(f"block {block_id} not found")

    # ------------------------------------------------------------------ the CLI

    def writes(self) -> list[list[str]]:
        reads = {"get-structure", "get-localization", "list-data-connections", "list"}
        return [call for call in self.calls if call[1] not in reads]

    def help(self, command: tuple[str, ...]) -> str:
        name = command[-1]
        if name not in self.flags:
            return "Usage:\n  xsolla shopbuilder [command]\n"
        lines = [f"Usage:\n  xsolla shopbuilder {name} [flags]\n", "Flags:"]
        lines += [f"      {flag} string   A flag" for flag in self.flags[name]]
        return "\n".join(lines) + "\n\nGlobal Flags:\n      --json   Emit pure JSON\n"

    def __call__(self, args: list[str]) -> object:
        import xla_common as common

        self.calls.append(list(args))
        group, name, rest = args[0], args[1], args[2:]
        opts = dict(zip(rest[::2], rest[1::2]))
        try:
            if name == self.fail_on:
                raise StandInError("the service refused the request")
            if (group, name) == ("config", "list"):
                return {"ok": True, "data": dict(self.context)}
            if "--slug" in opts and opts["--slug"] != SLUG or "--landing-id" in opts and opts["--landing-id"] != self.site["_id"]:
                raise StandInError("site not found")
            handler = getattr(self, "_cmd_" + name.replace("-", "_"), None)
            if not handler:
                raise StandInError(f"unknown command {name}")
            return {"ok": True, "data": handler(opts)}
        except StandInError as exc:
            raise common.CliError(f"xsolla {group} {name} failed: {exc}") from None

    def _cmd_get_structure(self, opts: dict) -> dict:
        return copy.deepcopy(self.site)

    def _cmd_list_data_connections(self, opts: dict) -> list:
        return copy.deepcopy(list(self.connections.values()))

    def _cmd_get_localization(self, opts: dict) -> dict:
        return {}

    def _cmd_duplicate_page(self, opts: dict) -> dict:
        source = self._page_by_id(opts["--page-id"])
        page = copy.deepcopy(source)
        page.update(_id=next(self.ids), name=source["name"] + " duplicate", metadata={"duplicatedFrom": source["_id"]}, blocks=[])
        usage = f"page:{page['_id']}"
        page["path"] = {**source["path"], "pathSegment": source["path"]["pathSegment"].replace("/:", "-duplicate/:")
                        if ":" in source["path"]["pathSegment"] else source["path"]["pathSegment"] + "-duplicate"}
        if page["path"]["type"] == "dynamic":
            self._use(page["path"]["connectionId"], usage)
            page["dataConnectionId"] = self._linked(self.connections[source["dataConnectionId"]]["input"], usage)
        for block in source["blocks"]:
            clone = copy.deepcopy(block)
            clone["_id"] = next(self.ids)
            fields = clone["values"]["internalBlockValues"]
            for key, value in fields.items():
                if isinstance(value, str) and value.startswith(f"#VC:{source.get('dataConnectionId')}:"):
                    fields[key] = value.replace(source["dataConnectionId"], page["dataConnectionId"], 1)
            self._attach(page, clone)
        self.site["pages"].append(page)
        return {"page": copy.deepcopy(page), "connections": {}}

    def _cmd_update_page(self, opts: dict) -> dict:
        page = self._page_by_id(opts["--page-id"])
        if self.page(opts["--path"]) not in (None, page):
            raise StandInError("PAGE_PATH_IS_TAKEN")
        page["name"] = opts["--name"]
        page["path"]["pathSegment"] = opts["--path"]
        return copy.deepcopy(page)

    def _cmd_add_data_connection(self, opts: dict) -> dict:
        cid = self._add_conn(opts["--provider-id"], json.loads(opts["--input"]))
        self._use(cid, f"page:{self._page_by_id(opts['--page-id'])['_id']}")
        return copy.deepcopy(self.connections[cid])

    def _cmd_update_block(self, opts: dict) -> dict:
        for change in json.loads(opts["--data"]).values():
            target = self._page_by_id(change["id"]) if change["type"] == "page" else self._block_by_id(change["id"])
            for item in change["patches"]:
                if change["type"] == "page" and item["path"] == ["path", "connectionId"]:
                    self._repoint(target, item["value"])
                    continue
                node = target
                for part in item["path"][:-1]:
                    node = node[part]
                if item["op"] == "replace" and item["path"][-1] not in node:
                    raise StandInError("replace of a missing path")
                node[item["path"][-1]] = item["value"]
        return {}

    def _repoint(self, page: dict, new_id: str) -> None:
        """The server moves the page's usage and gives the page a fresh data connection. The old
        data connection stays while blocks are still bound to it."""
        usage, old = f"page:{page['_id']}", page["path"]["connectionId"]
        self._unuse(old, usage)
        self._use(new_id, usage)
        page["path"]["connectionId"] = new_id
        self._unuse(page["dataConnectionId"], usage)
        if not self.connections[page["dataConnectionId"]]["usedBy"]:
            del self.connections[page["dataConnectionId"]]
        page["dataConnectionId"] = self._linked(self.connections[new_id]["input"], usage)

    def _cmd_update_page_seo(self, opts: dict) -> dict:
        self._page_by_id(opts["--page-id"])["seo"]["canonicalUrl"] = opts["--canonical-url"]
        return {}

    def _cmd_add_page(self, opts: dict) -> dict:
        if self.page(opts["--path"]):
            raise StandInError("PAGE_PATH_IS_TAKEN")
        return copy.deepcopy(self._page(opts["--path"], opts["--name"], [], provider_input=json.loads(opts["--provider-input"])))

    def _cmd_create_block(self, opts: dict) -> dict:
        block = self._block(opts["--module"], opts["--block-version"], {})
        self._attach(self._page_by_id(opts["--page-id"]), block)
        return {"created": True, "blockId": block["_id"]}

    def _cmd_bind_block_field(self, opts: dict) -> dict:
        block = self._block_by_id(opts["--block-id"])
        if opts["--field"] not in block["values"]["schema"]["properties"]:
            raise StandInError(f"Field \"{opts['--field']}\" is not in the block schema")
        self._use(opts["--connection-id"], f"block:{block['_id']}")
        block["values"]["internalBlockValues"][opts["--field"]] = f"#VC:{opts['--connection-id']}:{opts['--key']}"
        return {}

    def _cmd_bind_page_seo(self, opts: dict) -> dict:
        self._page_by_id(opts["--page-id"]).setdefault("seoBindings", {})[opts["--field"]] = opts["--key"]
        return {}
