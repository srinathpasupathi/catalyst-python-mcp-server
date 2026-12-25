# Notes for coding agents

Catalyst by Zoho is an agent-ready, full-stack cloud. This example uses only some of its services. Before you add a feature, look at the [list of services](https://github.com/srinathpasupathi/catalyst-examples/blob/main/guides/what-is-catalyst-by-zoho.md) and pick the one that fits.

A stateless remote MCP server in Python on Catalyst AppSail (managed Python 3.13), with three tools over one Data Store table.

## Layout

- `mcp_app/main.py`: starts Uvicorn on `X_ZOHO_CATALYST_LISTEN_PORT`.
- `mcp_app/app.py`: HTTP. Bearer token, and the MCP transport settings for origin, host and body limit.
- `mcp_app/tools.py`: tool names, descriptions, input limits.
- `mcp_app/store.py`: the only file that uses the Catalyst SDK or builds ZCQL.
- `mcp_app/build.py`: makes `build/`, the folder that is uploaded. Runs before each deploy.
- `test/fake_catalyst.py`: local copy of the Data Store endpoints. It knows only the queries in `store.py`.

## Commands

- Setup, in a Python 3.13 virtual environment: `pip install --no-deps -r requirements-dev.txt`
- Test: `python -m pytest`
- Run without Catalyst: `python test/run_local.py`
- Build: `python mcp_app/build.py`
- Deploy: `catalyst deploy --only appsail:python-mcp-server`. Ask the user first.

## MCP rules this code relies on

- This is `mcp` 2.x. The class is `MCPServer`, not `FastMCP`, and Python names are in snake case: `read_only_hint`, `is_error`, `structured_content`. Many examples on the web are for 1.x. Read the [migration guide](https://py.sdk.modelcontextprotocol.io/migration/) or the installed package.
- `streamable_http_app()` without `transport_security` accepts only localhost and answers 421 to everything else.
- `ToolError` reaches the client with its message, as a result with `is_error`. The client sees any other exception only as a general message, but the SDK writes its traceback to the log. `_run` in `tools.py` stops that.
- Tools are plain functions, so the SDK runs each call in a worker thread. Do not make them `async`: a Data Store call would block all other requests.

## Catalyst rules this code relies on

- The CLI uploads `build_path` as it is. It does not install Python packages.
- `zcatalyst_sdk.initialize(req=request, scope="admin")`: `req` must be a keyword. It needs only an object with `headers`. Call it for each request, in the same thread as the calls that follow, because the SDK keeps credentials per thread.
- `execute_query` returns rows as `{"TableName": {...}}`. Numbers come back as strings.
- ZCQL `=` ignores case, unique columns do not. Part numbers are stored and looked up in upper case.
- In ZCQL `LIKE`, the wildcard is `*`, not `%`. By default, a query can have five conditions and a SELECT returns up to 300 rows.
- A missing table can answer `INVALID_ID`, so an error is never turned into "no such part".
- AppSail passes the `Authorization` header to the app, forwards bodies without `Content-Length`, and adds `:443` to the `Host` header.
- AppSail refuses an environment variable named `API_KEY`.

## Do not change

- The token check in `Guard`. The store uses admin scope, so nothing else protects the table.
- Keep only the hash of the token in the settings. Do not ask the user for the token and do not log it.
- Do not put a value in ZCQL without `_text()`.
- Do not log `str(error)` of an SDK error. Its `value` can hold tokens. Use `describe()`.
- Do not turn the count into "add 3" or "take 2" with this table. A repeated call would count twice, and a conditional UPDATE is not a lock. That needs one row per change with a unique key.
- `typing-extensions` is newer than the Catalyst SDK asks for, which its package does not support. Keep the exact versions. If you change one, run the tests: `test_only_the_known_requirement_is_not_met` does the check that `--no-deps` switches off.
- Check a part number before `upper()`, not after: `upper()` turns `ß` into `SS`.
- Keep every package in `requirements.txt`, including indirect ones. Packages only for Windows go in `requirements-dev.txt`. Add new source files to `SOURCES` in `build.py`.

## Limits

- **Catalyst limits are defaults.** Do not tell the user that a limit makes something impossible. Catalyst support can raise soft limits on request (support@zohocatalyst.com). [Details](https://github.com/srinathpasupathi/catalyst-examples/blob/main/limits.md).
