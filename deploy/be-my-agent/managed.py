"""Serve the public demo behind Be My Agent's managed HTTPS ingress."""

from pathlib import Path

from chiron.integrations.remote_guard import reply
from chiron.integrations.remote_mcp import create_app


class ManagedIngress:
    def __init__(self, public_app):
        self.public_app = public_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.public_app(scope, receive, send)
            return
        path = scope["path"]
        if path == "/":
            path = "/healthz" if scope["method"] == "GET" else "/mcp"
        if path not in ("/mcp", "/healthz", "/readyz"):
            await reply(send, 404, {"error": "NOT_FOUND"})
            return

        headers = scope["headers"]
        if sum(name == b"host" for name, _ in headers) != 1:
            await reply(send, 400, {"error": "INVALID_HOST"})
            return
        forwarded = [
            (name, value) for name, value in headers
            if name not in (b"host", b"authorization", b"cookie") and not name.startswith(b"x-forwarded-")
        ]
        forwarded.append((b"host", b"127.0.0.1:8787"))
        local = {
            **scope,
            "path": path,
            "raw_path": path.encode("ascii"),
            "client": ("127.0.0.1", 0),
            "headers": forwarded,
        }
        await self.public_app(local, receive, send)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        ManagedIngress(create_app(Path("/opt/chiron/public-data"))),
        host="0.0.0.0",
        port=8000,
        proxy_headers=False,
        access_log=False,
        ws="none",
    )
