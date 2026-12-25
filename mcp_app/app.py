"""HTTP around the MCP server: health check, bearer token, transport settings."""
import hashlib
import hmac
import logging
import os
import re

from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from tools import create_mcp_server

MAX_BODY_BYTES = 64 * 1024

log = logging.getLogger("stockroom-mcp")


def create_app(env=os.environ):
    hosts = _list(env.get("ALLOWED_HOSTS"))
    mcp_app = create_mcp_server().streamable_http_app(
        # Every request stands alone. AppSail can run several instances and stop
        # idle ones, so a session kept in memory would get lost. The SDK then also
        # answers 405 to GET and DELETE, which open a stream or end a session.
        stateless_http=True,
        # One JSON answer per request instead of an event stream.
        json_response=True,
        # Counted while the body arrives. AppSail sends no Content-Length.
        max_request_body_size=MAX_BODY_BYTES,
        # Without this argument the SDK accepts only localhost and answers 421 on AppSail.
        transport_security=TransportSecuritySettings(
            # Browsers send Origin, MCP clients on a desktop do not. Anything not listed gets 403.
            allowed_origins=_list(env.get("ALLOWED_ORIGINS")),
            validate_host=bool(hosts),
            # AppSail adds :443 to the Host header. ":*" accepts the name with any port.
            allowed_hosts=[entry for host in hosts for entry in (host, f"{host}:*")],
        ),
    )
    return Guard(mcp_app, env.get("MCP_TOKEN_SHA256", ""))


class Guard:
    """Runs before the MCP server.

    The token check is the only thing between the internet and the table: the
    store uses admin scope, so it works for every request that gets past here.
    """

    def __init__(self, app, token_hash):
        self._app = app
        self._token_hash = token_hash.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", self._token_hash):
            self._token_hash = None
            log.error("MCP_TOKEN_SHA256 is not a SHA-256 hash. All MCP requests are refused.")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self._app(scope, receive, send)
        answer = self._refuse(scope["path"], Headers(scope=scope))
        return await (answer or self._app)(scope, receive, send)

    def _refuse(self, path, headers):
        if path == "/health":
            return JSONResponse({"status": "ok"})
        if path != "/mcp":
            return _error(404, "Not found")
        if not self._token_hash:
            return _error(503, "The server has no valid MCP_TOKEN_SHA256")
        scheme, _, token = headers.get("authorization", "").partition(" ")
        given = hashlib.sha256(token.strip().encode()).hexdigest()
        if scheme.lower() != "bearer" or not hmac.compare_digest(given, self._token_hash):
            return _error(401, "Missing or wrong bearer token", {"WWW-Authenticate": "Bearer"})
        return None


def _error(status, message, headers=None):
    body = {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": message}}
    return JSONResponse(body, status_code=status, headers=headers)


def _list(value):
    return [item.strip() for item in (value or "").split(",") if item.strip()]
