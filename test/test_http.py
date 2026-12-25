"""What happens before a request reaches the MCP server, with plain HTTP."""
import hashlib
import json
import pathlib
from importlib.metadata import distributions

import httpx2
import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from conftest import TOKEN

ROOT = pathlib.Path(__file__).parent.parent
GET_PART = {
    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
    "params": {"name": "get_part", "arguments": {"part_no": "BRG-6204"}},
}


def post(server, headers, **more):
    more = more or {"json": GET_PART}
    return httpx2.post(f"{server.url}/mcp", headers=headers, timeout=30, **more)


def test_the_plain_request_from_the_readme(server, fake, headers):
    answer = post(server, headers)
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in answer.headers
    assert answer.json()["result"]["structuredContent"]["part_no"] == "BRG-6204"


@pytest.mark.parametrize(
    "value",
    [
        None, "", "Bearer", "Bearer wrong", f"Bearer {TOKEN}x", f"Bearer {TOKEN[:-1]}",
        f"Basic {TOKEN}", TOKEN,
        # The hash from the settings is not a way in.
        f"Bearer {hashlib.sha256(TOKEN.encode()).hexdigest()}",
    ],
)
def test_the_token_is_needed(server, fake, headers, value):
    headers.pop("Authorization")
    if value is not None:
        headers["Authorization"] = value
    answer = post(server, headers)
    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == "Bearer"
    assert fake.sent == []


@pytest.mark.parametrize("setting", ["", "replace-me", TOKEN])
def test_without_a_real_hash_nobody_gets_in(start, fake, headers, setting):
    server = start(MCP_TOKEN_SHA256=setting)
    for token in (setting or "none", TOKEN):
        headers["Authorization"] = f"Bearer {token}"
        assert post(server, headers).status_code == 503
    assert fake.sent == []
    assert "MCP_TOKEN_SHA256 is not a SHA-256 hash" in server.log()
    assert TOKEN not in server.log()


def test_a_foreign_origin_is_refused_even_with_the_token(server, fake, headers):
    for origin in ("https://evil.example.com", "null", server.url):
        assert post(server, {**headers, "Origin": origin}).status_code == 403
    assert fake.sent == []


def test_allowed_origin_and_host(start, fake, headers):
    server = start(ALLOWED_ORIGINS="https://app.example.com", ALLOWED_HOSTS="mcp.example.com")
    # AppSail passes the host with :443.
    good = {**headers, "Host": "mcp.example.com:443", "Origin": "https://app.example.com"}
    assert post(server, good).status_code == 200
    assert post(server, {**good, "Host": "mcp.example.com"}).status_code == 200
    assert post(server, {**good, "Host": "evil.example.com:443"}).status_code == 421
    assert post(server, {**good, "Host": "mcp.example.com.evil.example.com"}).status_code == 421
    assert post(server, {**good, "Origin": "https://app.example.com.evil.example.com"}).status_code == 403


def test_any_host_works_when_none_is_set(server, fake, headers):
    assert post(server, {**headers, "Host": "name-from-appsail.example.com:443"}).status_code == 200


def test_there_are_no_streams_and_no_sessions(server, fake, headers):
    for method in ("GET", "DELETE", "PUT"):
        answer = httpx2.request(method, f"{server.url}/mcp", headers=headers, timeout=5)
        assert (answer.status_code, answer.headers["allow"]) == (405, "POST")


def test_the_body_limit_holds_without_content_length(server, fake, headers):
    headers["Content-Type"] = "application/json"
    body = json.dumps(GET_PART).encode()
    limit = 64 * 1024
    for size, status in ((limit, 200), (limit + 1, 413)):
        parts = iter([body, b" " * (size - len(body))])
        assert post(server, headers, content=parts).status_code == status


def test_broken_json_is_a_400(server, fake, headers):
    headers["Content-Type"] = "application/json"
    assert post(server, headers, content=b"{").status_code == 400


def test_open_paths(server, fake):
    assert httpx2.get(f"{server.url}/health").json() == {"status": "ok"}
    assert httpx2.get(f"{server.url}/").status_code == 404
    assert httpx2.get(f"{server.url}/mcp/").status_code == 404
    assert fake.sent == []


def test_no_token_or_header_in_the_log(server, fake, headers):
    post(server, headers)
    post(server, {**headers, "Authorization": "Bearer wrong-but-private"})
    post(server, headers, content=b"private-body")
    log = server.log()
    for secret in (TOKEN, "wrong-but-private", "admin-token", "user-token", "private-body"):
        assert secret not in log


def test_every_source_file_is_in_the_build():
    # build.py copies only the files it lists.
    sources = {p.name for p in (ROOT / "mcp_app").glob("*.py")} - {"build.py"}
    listed = (ROOT / "mcp_app" / "build.py").read_text().split("SOURCES = [")[1].split("]")[0]
    assert sources == set(json.loads(f"[{listed}]"))


def test_every_package_has_an_exact_version():
    lines = (ROOT / "mcp_app" / "requirements.txt").read_text().splitlines()
    packages = [line for line in lines if line and not line.startswith("#")]
    assert all(line.count("==") == 1 for line in packages)
    assert {"mcp==2.4.1", "zcatalyst_sdk==1.6.0"} <= set(packages)


def test_only_the_known_requirement_is_not_met():
    # --no-deps switches off pip's own check. A missing or wrong package has to fail here.
    installed = {canonicalize_name(d.metadata["Name"]): d for d in distributions()}
    unmet = set()
    for name, package in installed.items():
        for text in package.requires or []:
            needed = Requirement(text)
            if needed.marker and not needed.marker.evaluate({"extra": ""}):
                continue
            found = installed.get(canonicalize_name(needed.name))
            if not found or not needed.specifier.contains(found.version, prereleases=True):
                unmet.add((name, canonicalize_name(needed.name)))
    assert unmet == {("zcatalyst-sdk", "typing-extensions")}


def test_every_module_of_the_catalyst_sdk_can_be_imported():
    # It runs with a newer typing-extensions than it asks for.
    import importlib
    import pkgutil

    import zcatalyst_sdk

    for module in pkgutil.walk_packages(zcatalyst_sdk.__path__, "zcatalyst_sdk."):
        importlib.import_module(module.name)
