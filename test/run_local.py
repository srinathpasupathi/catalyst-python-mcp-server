"""Try the server without Catalyst, at http://127.0.0.1:9000/mcp.

It has four sample parts. Counts are kept in memory and lost on exit.
The token is: local-token
"""
import hashlib
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "mcp_app"))

from fake_catalyst import FakeCatalyst, request_headers  # noqa: E402

fake = FakeCatalyst()
os.environ["X_ZOHO_CATALYST_CONSOLE_URL"] = fake.url
fake.add("BRG-6204", "Ball bearing 6204, 20 mm", "A-03", 14)
fake.add("BLT-M8X30", "Hex bolt M8x30, stainless", "B-11")
fake.add("BLT-M8X50", "Hex bolt M8x50, stainless", "B-12", 0)
fake.add("HSE-10", "Cooling hose, 10 mm")

import uvicorn  # noqa: E402

from app import create_app  # noqa: E402

app = create_app({"MCP_TOKEN_SHA256": hashlib.sha256(b"local-token").hexdigest()})
CATALYST = [(k.lower().encode(), v.encode()) for k, v in request_headers().items()]


async def with_catalyst_headers(scope, receive, send):
    if scope["type"] == "http":
        scope = {**scope, "headers": [*scope["headers"], *CATALYST]}
    await app(scope, receive, send)


uvicorn.run(with_catalyst_headers, host="127.0.0.1", port=9000, access_log=False)
