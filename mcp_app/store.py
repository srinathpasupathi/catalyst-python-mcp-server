"""The only file that talks to Catalyst."""
import logging
import secrets
import time
import unicodedata
from types import SimpleNamespace

import zcatalyst_sdk
from requests import RequestException
from zcatalyst_sdk.exceptions import CatalystError

log = logging.getLogger("stockroom-mcp")

TABLE = "StockPart"
COLUMNS = "ROWID, part_no, part_name, shelf, counted_qty, counted_at, count_token"


class StoreError(Exception):
    """The message is safe to show to the MCP client."""


class StoreBusy(StoreError):
    pass


def store_for_request(headers):
    # Pass the headers every time, so calls run with the credentials of this request.
    # `req` must be a keyword: the first argument is an app name.
    # Admin scope: MCP clients send our own token, so there is no Catalyst user whose
    # table permissions could apply. app.py has checked the token by now.
    try:
        request = SimpleNamespace(headers=headers)
        return PartStore(zcatalyst_sdk.initialize(req=request, scope="admin"))
    except CatalystError as error:
        log.error("Catalyst SDK did not start: %s", describe(error))
        raise StoreError("The parts table is not available right now.") from None


def describe(error):
    """Text for the log. str(error) also holds `value`, which can contain tokens."""
    if isinstance(error, CatalystError):
        return f"{error.code} (status {error.status_code})"
    return type(error).__name__


class PartStore:
    def __init__(self, app):
        self._app = app

    def find(self, part_no):
        """part_no has to be upper case and checked by read_part_no in tools.py."""
        rows = self._select(f"part_no = {_text(part_no)}", 2)
        if len(rows) > 1:
            # `=` ignores case, so this finds "ab-1" and "AB-1". Do not guess which one is meant.
            raise StoreError(f"Two rows have the part number {part_no}, in different upper and lower case. Fix the table first.")
        return rows[0] if rows else None

    def search(self, words, piece, count):
        # In ZCQL the LIKE wildcard is *, not %. Two small queries, because a query
        # can have five conditions by default.
        found = self._select(" AND ".join(f"part_name LIKE {_text(f'*{w}*')}" for w in words), count)
        if piece:
            found += self._select(f"part_no LIKE {_text(f'*{piece}*')}", count)
        unique = {part["row_id"]: part for part in found}
        return sorted(unique.values(), key=lambda part: part["part_no"])[:count]

    def record_count(self, part_no, counted):
        """Returns (part before, part after, whether the count shown is ours), or None.

        A count is a full number, so saving it twice does no harm and the last one wins.
        """
        before = self.find(part_no)
        if before is None:
            return None
        token = secrets.token_hex(16)
        row = {
            "ROWID": before["row_id"],
            "counted_qty": counted,
            "counted_at": int(time.time() * 1000),
            "count_token": token,
        }
        failed = None
        try:
            self._call(lambda: self._app.datastore().table(TABLE).update_row(row))
        except StoreError as error:
            failed = error
        # Read it back in both cases. The update may have worked although the answer got lost.
        after = self.find(part_no)
        if after and after["token"] == token:
            return before, after, True
        if failed:
            raise failed
        return (before, after, False) if after else None

    def _select(self, where, count):
        rows = self._call(
            lambda: self._app.zcql().execute_query(
                f"SELECT {COLUMNS} FROM {TABLE} WHERE {where} ORDER BY part_no ASC LIMIT {int(count)}"
            )
        )
        return [_to_part(row[TABLE]) for row in rows or []]

    def _call(self, action):
        try:
            return action()
        except (CatalystError, RequestException) as error:
            log.warning("Data Store call failed: %s", describe(error))
            if getattr(error, "status_code", None) == 429:
                raise StoreBusy("The parts table is busy. Try again in a few seconds.") from None
            # A missing table also gives INVALID_ID, so no error here means "no such part".
            raise StoreError("The parts table is not available right now.") from None


def _text(value):
    # ZCQL has no bound parameters. Only letters, digits, accents and . _ / - get into
    # a query, plus the * that search() adds at both ends.
    inner = value[1:-1] if value[:1] == value[-1:] == "*" else value
    if not inner or not all(unicodedata.category(c)[0] in "LNM" or c in "._/-" for c in inner):
        raise ValueError("not safe to use in a query")
    return f"'{value}'"


def _to_part(row):
    # Numbers come back from Data Store as strings, and empty columns as None.
    return {
        "row_id": str(row["ROWID"]),
        "part_no": row["part_no"],
        "name": row["part_name"],
        "location": row["shelf"] or None,
        "counted": _number(row["counted_qty"]),
        "counted_at": _number(row["counted_at"]),
        "token": row["count_token"],
    }


def _number(value):
    return None if value in (None, "") else int(value)
