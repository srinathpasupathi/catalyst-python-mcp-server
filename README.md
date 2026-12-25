# Remote MCP server in Python on Catalyst by Zoho

A remote MCP server in Python that lets Claude Code, Codex or Cursor look up the parts in your stockroom and record stock counts, running on [Catalyst by Zoho](https://catalyst.zoho.com/) AppSail.
Use it as it is, or swap the three tools for your own.

I work on Catalyst at Zoho. This is my own example, not an official Zoho product.

**About Catalyst by Zoho:** it is an [agent-ready, full-stack cloud](https://catalyst.zoho.com/). One project brings front-end hosting, functions, app hosting, databases, file storage, sign-in, jobs, events and AI services. Coding agents can work with it through [agent skills](https://catalyst.zoho.com/catalyst-agent-skills.html), an [MCP server](https://docs.catalyst.zoho.com/en/ai-toolkit/catalyst-mcp-server/overview/) and a [CLI mode without prompts](https://docs.catalyst.zoho.com/en/ai-toolkit/ni-cli/motivation/).

## Status

Measured on 25 December 2026 in the Development environment (India data centre). The commands and outputs are in [RESULTS.md](RESULTS.md).

- **Run live:** the Linux packages built on a Mac, all three tools with the official MCP client (current protocol and the older handshake) and with the MCP Inspector, missing, wrong and right tokens, origin and host checks, input limits, quotes and wildcards, 20 counts at once for one part, and a new deploy in the middle of a client session. Claude Code connected to it.
- **Tested locally only:** a lost answer to a saved count, storage errors, and separate credentials for each request. The 61 automated tests use the real Catalyst Python SDK (1.6.0) against a small fake Data Store.
- **Not tested:** tool calls from inside Claude Code or Codex, Cursor, two instances at the same moment, the Production environment, Windows, and long uptime.

## How it works

```
Claude Code, Codex, Cursor, ...
   |  POST /mcp  (Streamable HTTP, bearer token)
   v
AppSail app "python-mcp-server" (Python 3.13)
   |  main.py    Uvicorn, the port
   |  app.py     token, origin, body limit
   |  tools.py   the three tools and their input limits
   |  store.py   the only file that calls Catalyst
   v
Data Store table "StockPart"
```

| Tool | What it does |
|---|---|
| `search_parts` | Finds parts by words in the name, or by a piece of the part number |
| `get_part` | One part: name, shelf, last count and when it was counted |
| `record_stock_count` | Saves how many are on the shelf now. Replaces the last count |

It is stateless: there are no sessions and no streams, so any AppSail instance can answer any request. It uses the official [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/), version 2.4.1.

## Quickest way

Clone this repo, open it in Claude Code, Codex or Cursor, and paste the prompt from [PROMPT.md](PROMPT.md).

## Deploy it yourself

You need a Catalyst project, the Catalyst CLI (`npm install -g zcatalyst-cli`, then `catalyst login`) and Python 3.13 with pip.

1. In the Catalyst console, open Data Store and create a table named `StockPart`. The names have to match exactly.

   | Column | Type | Settings |
   |---|---|---|
   | `part_no` | Var Char, 40 | **Is Unique**, Is Mandatory |
   | `part_name` | Var Char, 200 | Is Mandatory |
   | `shelf` | Var Char, 50 | |
   | `counted_qty` | BigInt | |
   | `counted_at` | BigInt | |
   | `count_token` | Var Char, 32 | |

   Under **Scopes and Permissions**, clear all permissions of App User. The server uses admin scope and does not need them.

2. Add a few parts in the table's [Data View](https://docs.catalyst.zoho.com/en/cloud-scale/help/data-store/records/). Fill in only the first three columns. **Write part numbers in capital letters.**

   | `part_no` | `part_name` | `shelf` |
   |---|---|---|
   | `BRG-6204` | Ball bearing 6204, 20 mm | A-03 |
   | `BLT-M8X30` | Hex bolt M8x30, stainless | B-11 |

   For a long list, see [bulk operations](https://docs.catalyst.zoho.com/en/cloud-scale/help/data-store/bulk-operations/).

3. Clone this repo and make a virtual environment in its folder.

   ```sh
   python3.13 -m venv .venv && . .venv/bin/activate
   pip install --no-deps -r requirements-dev.txt
   python -m pytest
   ```

   On Windows, the first line is `py -3.13 -m venv .venv` and then `.venv\Scripts\activate`. Keep `--no-deps`: [this is why](#two-packages-disagree).

4. Make a token. Keep the first line in your password manager. The server gets only the second line.

   ```sh
   python -c "import hashlib, secrets; t = secrets.token_hex(32); print('token', t); print('hash ', hashlib.sha256(t.encode()).hexdigest())"
   ```

5. Copy the config (`copy` on Windows) and set `MCP_TOKEN_SHA256` in it to the hash. Git ignores this file.

   ```sh
   cp mcp_app/app-config.example.json mcp_app/app-config.json
   ```

6. Link the folder to your project. Check afterwards that the content of `catalyst.json` is unchanged. The project ID is in the [General settings](https://docs.catalyst.zoho.com/en/getting-started/set-up-a-catalyst-project/general-settings/) of your project, and the org ID is part of the [console URL](https://docs.catalyst.zoho.com/en/getting-started/catalyst-organizations/).

   ```sh
   catalyst init --org YOUR_ORG_ID -p YOUR_PROJECT_ID -ni
   ```

7. Deploy, with the virtual environment still active. The CLI first runs `python build.py`, then uploads `mcp_app/build` and prints the URL of the app.

   ```sh
   catalyst deploy --only appsail:python-mcp-server
   ```

Settings, all under `env_variables` in `mcp_app/app-config.json`:

| Name | Needed | What it is for |
|---|---|---|
| `MCP_TOKEN_SHA256` | Yes | SHA-256 hash of the token. Without a valid hash the server refuses everyone with 503 |
| `ALLOWED_ORIGINS` | No | Comma-separated origins, such as `https://app.example.com`. Requests with any other `Origin` header get 403 |
| `ALLOWED_HOSTS` | No | Comma-separated host names without a port. If set, other hosts get 421 |

## Check that it works

```sh
export MCP_URL=https://YOUR_APP_URL/mcp
export STOCKROOM_TOKEN=your-token

# No token, so this prints 401
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$MCP_URL"

curl -s -X POST "$MCP_URL" \
  -H "Authorization: Bearer $STOCKROOM_TOKEN" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_parts","arguments":{"query":"bearing"}}}'
```

To try it on your own computer first, without Catalyst, run `python test/run_local.py`. It serves four sample parts at `http://127.0.0.1:9000/mcp`, and the token is `local-token`.

## Connect your agent

These follow the public docs of each client, read on 25 December 2026. Claude Code 2.1.292 connected to the live server with the command below. Codex 0.162.1 read the settings, but no call was made. Cursor was not tried.

**Claude Code** ([docs](https://code.claude.com/docs/en/mcp)):

```sh
claude mcp add --transport http stockroom https://YOUR_APP_URL/mcp --header "Authorization: Bearer your-token"
```

To share the setup with a team, commit this as `.mcp.json`. Each person sets `STOCKROOM_TOKEN` on their own computer. Claude Code asks before it uses a server from this file.

```json
{
  "mcpServers": {
    "stockroom": {
      "type": "http",
      "url": "https://YOUR_APP_URL/mcp",
      "headers": { "Authorization": "Bearer ${STOCKROOM_TOKEN}" }
    }
  }
}
```

**Codex** ([docs](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)), in `~/.codex/config.toml`:

```toml
[mcp_servers.stockroom]
url = "https://YOUR_APP_URL/mcp"
bearer_token_env_var = "STOCKROOM_TOKEN"
```

**Cursor** ([docs](https://cursor.com/docs/context/mcp)), in `.cursor/mcp.json` or `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "stockroom": {
      "url": "https://YOUR_APP_URL/mcp",
      "headers": { "Authorization": "Bearer ${env:STOCKROOM_TOKEN}" }
    }
  }
}
```

Clients that only support OAuth sign-in do not work with this server.

## Make it your own

Change the table in `store.py` and the tools in `tools.py`. A tool is a plain Python function with typed arguments:

```python
@server.tool(annotations=READ)
def get_part(ctx: Context, part_no: PartNo) -> dict[str, Any]:
    """Get one part by its exact part number."""
```

- The docstring is what the agent reads. Say when to use the tool, and what it does not do.
- Give every argument a limit of your own. The SDK checks it before your code runs.
- Raise `ToolError` for anything the agent can act on, such as "there is no part X".
- Leave out `async`. The SDK then runs the function in a worker thread, and a slow database call does not hold up the other requests.

## Packages for Linux, from a Mac or Windows PC

The CLI zips the build folder and uploads it. It does not run `pip`, so the packages have to be in the folder. Several of them contain compiled code (`pydantic_core`, `cryptography`, `rpds-py`), and a macOS or Windows copy of that does not load on AppSail. `mcp_app/build.py` asks pip for Linux files instead:

```sh
pip install --platform manylinux2014_x86_64 --implementation cp --python-version 3.13 \
  --only-binary=:all: --no-deps --requirement requirements.txt --target build
```

`--python-version` has to match `stack` in `app-config.json` (`python_3_13`).

### Two packages disagree

`mcp` 2.4.1 asks for `typing-extensions` 4.13 or later. `zcatalyst-sdk` 1.6.0 asks for 4.12.x. A plain `pip install mcp zcatalyst-sdk` therefore quietly gives you the older `mcp` 1.30.0, and asking for both versions fails.

This repo uses `typing-extensions` 4.16.0 and installs with `--no-deps`, so `requirements.txt` has to list every package, also the indirect ones.

**This combination is not supported by the Catalyst SDK.** Its package asks for 4.12.x, and `pip check` reports the mismatch. What speaks for it: the SDK imports one name from that package, `TypeAlias`, and on AppSail every module of the SDK could be imported and all three tools worked. That holds only for the exact versions in `requirements.txt`.

- Change a version only together with the tests. One of them fails if any other requirement is missing or not met, which pip no longer checks for you.
- Do not copy `--no-deps` into a project that does not need it.
- If you want only supported versions, use `mcp` 1.30.0, where the server class and some names are different. This repo was not tested with it.

## Things that can catch you out

- **The token is the only lock, and it opens everything.** The server uses admin scope, so anyone with the token can read all parts and overwrite counts. To change it, put a new hash in `app-config.json` and deploy again.
- **The server cannot see that a token is weak.** It has only the hash. Use the command above and do not make up a token yourself.
- **Without `transport_security`, the MCP SDK accepts only localhost.** On a real host name it answers 421 to every request. `app.py` sets it.
- **AppSail adds `:443` to the `Host` header.** A host check that compares the whole header refuses every request. `ALLOWED_HOSTS` accepts the name with and without a port. After a 421, the log shows the name that arrived.
- **The token has to arrive in `Authorization: Bearer`.** AppSail passes that header to the app. Catalyst functions do not accept it, so this server does not work as a function without another header.
- **The log shows some input.** It holds part numbers that were not found and origins that were refused, but not the token.
- **`ALLOWED_ORIGINS` is not enough for an MCP client that runs in a browser.** The server sends no CORS headers.
- **A count replaces the last one.** If two people count the same part at the same moment, the last one stays, and there is no history. For deliveries and sales you need one row per change, as in [catalyst-order-inventory](https://github.com/srinathpasupathi/catalyst-order-inventory).
- **Part numbers are stored in capital letters.** ZCQL `=` ignores upper and lower case, but a unique column does not, so `brg-6204` and `BRG-6204` can both be saved. The tools then refuse to guess and ask you to fix the table.
- **ZCQL uses `*` in `LIKE`, not `%`.** See the [WHERE docs](https://docs.catalyst.zoho.com/en/cloud-scale/help/zcql/where/).
- **Text in the table can carry prompt injection.** Whoever can edit a part name can write a sentence that tries to steer the agent. The server tells clients to treat names as data, but a model may not listen.
- **A request has 30 seconds by default.** See the [AppSail docs](https://docs.catalyst.zoho.com/en/serverless/help/appsail/appsail-basics/). It is the reason that `GET /mcp`, which would open a stream, answers 405.
- **Do not name a variable `API_KEY`.** AppSail refuses it as a reserved keyword.

| Status | Meaning |
|---|---|
| 200 | An answer. Tool errors come this way too, with `isError` |
| 401 | Missing or wrong token |
| 403, 421 | Origin or host not allowed |
| 405 | Not a POST |
| 413 | The body is larger than 64 KB, a limit of this app (`MAX_BODY_BYTES`) |
| 503 | `MCP_TOKEN_SHA256` is not set up |

When Data Store is busy, the agent gets a tool error that tells it to try again in a few seconds.

## When not to use this

- You need to know who counted what. Everyone with the token looks the same. Use OAuth and give each person an account.
- You need stock that goes up and down with orders. This only stores the last count.
- The server only has to work on your own computer. A local stdio server is simpler.

## Limits

Limits of Catalyst itself that this repo mentions are defaults or what one test project showed, not fixed ceilings. Catalyst support can raise soft limits on request: write to support@zohocatalyst.com with your project, the limit and the number you need. See [Catalyst limits and how to raise them](https://github.com/srinathpasupathi/catalyst-examples/blob/main/limits.md).

## Related examples

- [catalyst-agent-memory](https://github.com/srinathpasupathi/catalyst-agent-memory): give coding agents a memory that lasts between sessions
- [catalyst-mcp-server-starter](https://github.com/srinathpasupathi/catalyst-mcp-server-starter): host a remote MCP server
- [catalyst-ai-support-triage](https://github.com/srinathpasupathi/catalyst-ai-support-triage): sort support messages with Claude and fall back to a person
- [catalyst-docs-qa](https://github.com/srinathpasupathi/catalyst-docs-qa): answer questions from your own documents, with checked citations

All examples, sorted by what you want to build: [catalyst-examples](https://github.com/srinathpasupathi/catalyst-examples).

## License

[MIT](LICENSE)
