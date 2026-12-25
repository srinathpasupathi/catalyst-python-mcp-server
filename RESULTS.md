# Test results

What happened when this server ran on a real Catalyst project, on 25 December 2026.
I work on Catalyst at Zoho. The tests were run with Claude Code.

## Setup

| | |
|---|---|
| Catalyst environment | Development, India data centre |
| App | AppSail, `python_3_13` (it ran Python 3.13.17 on x86_64), 512 MB |
| Deployed from | A Mac with an Arm processor, with Python 3.13 and Catalyst CLI 1.27.2 |
| Clients | `mcp` 2.4.1 for Python, MCP Inspector 2.20.0, Claude Code 2.1.292 |
| Data | Seven made-up parts |

One morning and one app, so treat the timings as examples, not as a guarantee. The app was deployed under another name than in this repo, over an earlier test app.

## Deploy

```
$ catalyst deploy --only appsail:<app>
> python build.py
✔ DEPLOYMENT SUCCESSFUL
$ curl <your URL>/health
{"status":"ok"}
```

The first answer took 2.6 seconds, the ones after it about 0.12 seconds. The build folder was 35 MB.

## Packages

The compiled parts of `pydantic_core`, `cryptography`, `rpds-py` and `cffi` were built for Linux by `build.py` on the Mac, and could be imported on AppSail. A temporary route, not in this repo, then imported every module of the Catalyst SDK next to the newer `typing-extensions`:

```
{"python":"3.13.17","machine":"x86_64","imported":60,"failed":[],"mcp":"2.4.1","zcatalyst_sdk":"1.6.0","typing_extensions":"4.16.0"}
```

## Tools

With the official Python client, once in protocol version 2026-07-28 and once with the older handshake (2025-11-25). The answers were the same.

| Call | Answer |
|---|---|
| `search_parts` "stainless BOLT" | `BLT-M8X30`, `BLT-M8X50` |
| `search_parts` "g-62" | `BRG-6204` |
| `search_parts` "für", with the accent as a separate character | `HSE-10` |
| `search_parts` "bolt", limit 1 | One part, `more` is true |
| `get_part` " brg-6204 " | `BRG-6204` |
| `get_part` "NOPE-1" | Error: There is no part NOPE-1 |
| `get_part` "DUP-1", saved as `DUP-1` and `dup-1` | Error: Two rows have the part number |
| `record_stock_count` 9, 1000000, then 14 | Saved each time, with the previous count |

The Inspector listed the three tools and called each one:

```sh
npx @modelcontextprotocol/inspector --cli "$MCP_URL" --transport http \
  --header "Authorization: Bearer $STOCKROOM_TOKEN" \
  --method tools/call --tool-name search_parts --tool-arg query=bearing
```

Claude Code, after `claude mcp add` as in the README:

```
$ claude mcp list
stockroom: <your URL>/mcp (HTTP) - ✔ Connected
```

## Requests

| Request | Answer |
|---|---|
| No token, wrong token, one character missing, `Bearer` alone | 401 from the app |
| Right token as `Basic`, without a scheme, or in `x-api-key` | 401 from the app |
| Right token in `Authorization: Bearer` | 200 |
| An origin that is not listed, `null`, or the app's own address | 403 |
| `ALLOWED_ORIGINS` set: the listed origin | 200 |
| `ALLOWED_ORIGINS` set: a longer name that starts the same, or `http` | 403 |
| `ALLOWED_HOSTS` set to the app's name, which arrived with `:443` | 200 |
| `ALLOWED_HOSTS` set to another name | 421 |
| `GET`, `DELETE`, `PUT` | 405 |
| Body of 65,536 bytes | 200 |
| Body of 65,537 bytes, and of 5 MB | 413 |
| Broken JSON, empty body, a list | 400 |
| A made-up `mcp-session-id` | 200, it is ignored |

## Wrong and hostile input

15 searches and 15 counts, such as `' OR '1'='1`, `x' OR part_no LIKE '*`, `*`, `%`, a NUL character, a line break in the part number, full-width letters, -1, 1000001, 2.5, `"7"` and `true`. None returned a part it should not, and none changed a row.

One was a bug: the part number `ß` was looked up as `SS`, because of how Python writes that letter in capitals. It is fixed, has a test, and was refused after the next deploy.

## 20 counts at once

20 overlapping calls with 20 different numbers for one part, three rounds, 2.2 to 2.4 seconds each. All 60 calls succeeded. After each round the table held one of the 20 numbers, and it was one that a caller had been told. Callers whose number was replaced at once got the note about it. Four calls for four different parts at the same time each changed only their own part.

## A new deploy in the middle of a session

One client stayed connected and asked for a part again and again, while a new version was deployed. It made 60 calls. The old process answered the first ones and a new process the rest, with no error and no new handshake.

Two instances at the same moment were not seen: 30 requests at once all went to one process.

## Log

The application log of the whole test was read. It had start and stop lines, refused origins and hosts, and short tool errors such as `There is no part NOPE-1`. It had no token, no request header with credentials and no request body.
