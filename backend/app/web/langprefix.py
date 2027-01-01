"""The Kazakh version of every page lives under /kk/ (ADR-0026); Google advises against a language parameter.

The prefix is taken off before anything else looks at the address, so routes, security checks and the map's own rules
see one path. The page learns its language from scope["state"]["lang"].
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode

from starlette.responses import RedirectResponse

NOT_PAGES = ("/api/", "/static/", "/media/", "/lang/", "/kk/")


class LangPrefix:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            if path == "/kk":
                return await RedirectResponse("/kk/", 301)(scope, receive, send)
            if path.startswith("/kk/") and not path[3:].startswith(NOT_PAGES):
                raw = scope.get("raw_path")
                scope = {**scope, "path": path[3:], "state": {**scope.get("state", {}), "lang": "kk"}}
                if raw and raw.startswith(b"/kk/"):
                    scope["raw_path"] = raw[3:]
            elif scope["method"] in ("GET", "HEAD") and b"hl=kk" in scope["query_string"] and not path.startswith(NOT_PAGES):
                # the old address of the Kazakh version
                query = parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True)
                if ("hl", "kk") in query and not path.startswith("//"):
                    from urllib.parse import quote

                    rest = urlencode([(k, v) for k, v in query if k != "hl"])
                    to = "/kk" + quote(path) + (f"?{rest}" if rest else "")
                    return await RedirectResponse(to, 301)(scope, receive, send)
        await self.app(scope, receive, send)
