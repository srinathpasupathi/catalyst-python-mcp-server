"""The tools, called with the official MCP client over HTTP, on the real Catalyst SDK."""
import asyncio
import time

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from fake_catalyst import request_headers


@pytest.fixture
def session(server, fake, headers):
    """Runs an async function with a connected client."""

    def run(work, mode="auto", **extra):
        async def main():
            async with httpx2.AsyncClient(headers={**headers, **extra}, timeout=30) as http:
                transport = streamable_http_client(f"{server.url}/mcp", http_client=http)
                async with Client(transport, mode=mode) as client:
                    return await work(client)

        return asyncio.run(main())

    return run


@pytest.fixture
def call(session):
    def run(name, **arguments):
        answer = session(lambda client: client.call_tool(name, arguments))
        return answer.content[0].text if answer.is_error else answer.structured_content

    return run


def numbers(answer):
    return [part["part_no"] for part in answer["parts"]]


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_new_and_older_clients_see_the_three_tools(session, mode):
    # "legacy" does the initialize handshake of protocol versions before 2026-07-28.
    tools = session(lambda client: client.list_tools(), mode).tools
    assert [tool.name for tool in tools] == ["search_parts", "get_part", "record_stock_count"]
    assert [tool.annotations.read_only_hint for tool in tools] == [True, True, False]
    assert all("ctx" not in tool.input_schema["properties"] for tool in tools)
    answer = session(lambda client: client.call_tool("get_part", {"part_no": "BRG-6204"}), mode)
    assert answer.structured_content["name"] == "Ball bearing 6204, 20 mm"


def test_search_by_name_and_by_number(call):
    assert numbers(call("search_parts", query="stainless BOLT")) == ["BLT-M8X30", "BLT-M8X50"]
    assert numbers(call("search_parts", query="bolt m8x50")) == ["BLT-M8X50"]
    assert numbers(call("search_parts", query="g-62")) == ["BRG-6204"]
    assert call("search_parts", query="gasket") == {"parts": [], "more": False}


def test_search_treats_both_ways_to_write_an_accent_the_same(call):
    assert numbers(call("search_parts", query="für")) == ["HSE-10"]
    assert numbers(call("search_parts", query="fu\u0308r")) == ["HSE-10"]


def test_search_says_when_there_is_more(call):
    first = call("search_parts", query="bolt", limit=1)
    assert numbers(first) == ["BLT-M8X30"] and first["more"] is True
    assert call("search_parts", query="bolt", limit=2)["more"] is False


def test_six_words_stay_within_five_conditions(call):
    assert numbers(call("search_parts", query="hex bolt m8x30 stainless one two")) == ["BLT-M8X30"]


@pytest.mark.parametrize("query", ["' OR '1'='1", "*", "%", "x' OR part_no LIKE '*", "--"])
def test_quotes_and_wildcards_in_a_search_do_nothing(call, query):
    answer = call("search_parts", query=query)
    if isinstance(answer, str):
        assert answer.endswith("Search for at least one letter or number.")
    else:
        assert answer["parts"] == []


def test_get_part_ignores_upper_and_lower_case(call):
    assert call("get_part", part_no=" brg-6204 ") == {
        "part_no": "BRG-6204", "name": "Ball bearing 6204, 20 mm", "location": "A-03",
        "counted": 14, "counted_at": None,
    }


def test_a_part_that_does_not_exist(call, fake):
    assert "There is no part NOPE-1" in call("get_part", part_no="NOPE-1")
    assert "Nothing was saved" in call("record_stock_count", part_no="NOPE-1", counted=3)
    assert all(method == "POST" for method, _, _ in fake.sent)


def test_two_spellings_of_one_number_are_reported_not_guessed(call, fake):
    fake.add("brg-6204", "Typed in by hand")
    assert "Two rows" in call("get_part", part_no="BRG-6204")
    assert "Two rows" in call("record_stock_count", part_no="BRG-6204", counted=3)
    assert [row["counted_qty"] for row in fake.rows if row["part_no"].upper() == "BRG-6204"] == [14, None]


def test_a_count_is_saved(call, fake):
    before = int(time.time())
    answer = call("record_stock_count", part_no="brg-6204", counted=9)
    assert answer["saved"] is True and answer["previous_count"] == 14
    assert answer["part"]["counted"] == 9 and answer["part"]["counted_at"].endswith("+00:00")
    assert "note" not in answer
    assert fake.rows[0]["counted_qty"] == 9 and fake.rows[0]["counted_at"] // 1000 >= before
    assert fake.rows[1]["counted_qty"] is None
    assert fake.rows[0]["count_token"] not in str(answer)


def test_zero_and_never_counted_are_different(call):
    assert call("get_part", part_no="BLT-M8X50")["counted"] == 0
    assert call("get_part", part_no="BLT-M8X30")["counted"] is None
    assert call("record_stock_count", part_no="BLT-M8X30", counted=0)["part"]["counted"] == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {"part_no": "BRG-6204"},
        {"part_no": "BRG-6204", "counted": -1},
        {"part_no": "BRG-6204", "counted": 1_000_001},
        {"part_no": "BRG-6204", "counted": 2.5},
        {"part_no": "BRG-6204", "counted": "7"},
        {"part_no": "BRG-6204", "counted": True},
        {"part_no": "", "counted": 7},
        {"part_no": "X" * 41, "counted": 7},
        {"part_no": "BRG-6204' OR '1'='1", "counted": 7},
        {"part_no": "BRG\n6204", "counted": 7},
        {"part_no": "ＢＲＧ-6204", "counted": 7},
        # upper() makes "SS" of this letter, which could be the number of another part.
        {"part_no": "ß", "counted": 7},
    ],
)
def test_bad_input_never_reaches_catalyst(call, fake, arguments):
    assert isinstance(call("record_stock_count", **arguments), str)
    assert fake.sent == []


@pytest.mark.parametrize("arguments", [{"query": ""}, {"query": "x" * 101}, {"query": "x", "limit": 0}, {"query": "x", "limit": 51}])
def test_bad_searches_never_reach_catalyst(call, fake, arguments):
    assert isinstance(call("search_parts", **arguments), str)
    assert fake.sent == []


def test_a_lost_answer_to_a_saved_count_is_still_a_success(call, fake):
    fake.lose_answer_to_update = True
    answer = call("record_stock_count", part_no="BRG-6204", counted=9)
    assert answer["saved"] is True and answer["part"]["counted"] == 9
    assert [method for method, _, _ in fake.sent].count("PATCH") == 1


def test_a_count_that_was_replaced_at_once_is_not_shown_as_ours(call, fake):
    fake.after_update = lambda: fake.rows[0].update(counted_qty=20, count_token="another")
    answer = call("record_stock_count", part_no="BRG-6204", counted=9)
    assert answer["part"]["counted"] == 20
    assert "Somebody else" in answer["note"]


def test_storage_errors_are_short_and_the_log_has_no_details(call, fake, server):
    fake.refuse_with = (429, "TOO_MANY_REQUESTS")
    assert "busy" in call("get_part", part_no="BRG-6204")
    # A missing table answers like this. It must not look like a missing part.
    fake.refuse_with = (404, "INVALID_ID")
    assert call("get_part", part_no="BRG-6204").endswith("The parts table is not available right now.")
    log = server.log()
    assert "TOO_MANY_REQUESTS (status 429)" in log and "INVALID_ID (status 404)" in log
    assert "secret-reply" not in log


def test_twenty_requests_at_once_keep_their_own_credentials(session, fake):
    async def one(client):
        return await client.call_tool("get_part", {"part_no": "BRG-6204"})

    async def many():
        return await asyncio.gather(
            *(asyncio.to_thread(session, one, "auto", **request_headers(f"token-{n}")) for n in range(20))
        )

    answers = asyncio.run(many())
    assert all(answer.structured_content["counted"] == 14 for answer in answers)
    assert sorted(auth for _, _, auth in fake.sent) == sorted(f"Zoho-oauthtoken token-{n}" for n in range(20))
