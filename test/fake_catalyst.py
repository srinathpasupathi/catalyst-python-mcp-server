"""A small local copy of the Data Store endpoints that the real SDK calls.

It answers only the queries used in store.py and fails on anything else. It is
not proof of how the real service behaves. It copies what the code relies on:
numbers come back as strings, `=` and LIKE ignore case, a unique column does
not, LIKE also ignores accents and has * as its only wildcard here, and by
default a SELECT has at most five conditions and 300 rows.
"""
import json
import re
import socketserver
import threading
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TABLE = "StockPart"
SIZES = {"part_no": 40, "part_name": 200, "shelf": 50, "count_token": 32}
NUMBERS = ("counted_qty", "counted_at")
SELECT = re.compile(rf"SELECT ([\w, ]+) FROM {TABLE} WHERE (.+) ORDER BY part_no ASC LIMIT (\d+)")
CONDITION = re.compile(r"(part_no|part_name) (=|LIKE) '([^']*)'")


def request_headers(token="admin-token"):
    """What AppSail adds to each request. The SDK reads the project and token here."""
    return {
        "X-ZC-ProjectId": "123",
        "X-ZC-Project-Key": "456",
        "X-ZC-Project-Domain": "example.invalid",
        "X-ZC-Environment": "Development",
        "X-ZC-Admin-Cred-Type": "token",
        "X-ZC-Admin-Cred-Token": token,
        "X-ZC-User-Cred-Type": "token",
        "X-ZC-User-Cred-Token": "user-token",
        "X-ZC-User-Type": "user",
    }


def plain(text):
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class FakeCatalyst(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.lock = threading.Lock()
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.reset()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def server_bind(self):
        # HTTPServer looks up the host name here, which can take many seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def reset(self):
        self.rows = []
        self.sent = []  # (method, path, Authorization header) of each call
        self.lose_answer_to_update = False
        self.refuse_with = None  # (status, error_code)
        self.after_update = lambda: None

    def add(self, part_no, part_name, shelf=None, counted_qty=None):
        assert all(row["part_no"] != part_no for row in self.rows), "part_no is unique"
        self.rows.append({
            "ROWID": str(9007199254741000 + len(self.rows)),
            "part_no": part_no, "part_name": part_name, "shelf": shelf,
            "counted_qty": counted_qty, "counted_at": None, "count_token": None,
        })

    def query(self, zcql):
        match = SELECT.fullmatch(zcql)
        assert match, f"unexpected ZCQL: {zcql}"
        columns, where, limit = match[1].split(", "), match[2].split(" AND "), int(match[3])
        assert len(where) <= 5 and 1 <= limit <= 300
        rows = self.rows
        for part in where:
            condition = CONDITION.fullmatch(part)
            assert condition, f"unexpected condition: {part}"
            column, operator, value = condition.groups()
            if operator == "=":
                rows = [r for r in rows if r[column].lower() == value.lower()]
            else:
                pattern = re.escape(plain(value)).replace(r"\*", ".*")
                rows = [r for r in rows if re.fullmatch(pattern, plain(r[column]), re.DOTALL)]
        rows = sorted(rows, key=lambda r: r["part_no"])[:limit]
        return [{TABLE: {c: None if r[c] is None else str(r[c]) for c in columns}} for r in rows]

    def update(self, changes):
        assert set(changes) == {"ROWID", "counted_qty", "counted_at", "count_token"}
        for column, value in changes.items():
            if column in SIZES:
                assert len(value) <= SIZES[column]
            if column in NUMBERS:
                assert type(value) is int
        with self.lock:
            for row in self.rows:
                if row["ROWID"] == changes["ROWID"]:
                    row.update(changes)
                    return [{k: v if v is None else str(v) for k, v in row.items()}]
        return []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        self._answer("POST", "/query", lambda body: self.server.query(body["query"]))

    def do_PATCH(self):
        self._answer("PATCH", f"/table/{TABLE}/row", lambda body: self.server.update(body[0]))

    def _answer(self, method, path, action):
        fake = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        fake.sent.append((method, self.path, self.headers["Authorization"]))
        if fake.refuse_with:
            status, code = fake.refuse_with
            return self._send(status, {"error_code": code, "message": "refused secret-reply"})
        if self.path != f"/baas/v1/project/123{path}":
            return self._send(404, {"error_code": "INVALID_ID", "message": self.path})
        try:
            data = action(body)
        except AssertionError as error:
            print("FAKE:", error)
            return self._send(400, {"error_code": "ZCQL QUERY ERROR", "message": str(error)})
        if method == "PATCH":
            fake.after_update()
            if fake.lose_answer_to_update:
                self.close_connection = True
                return None
        return self._send(200, data)

    def _send(self, status, data):
        text = json.dumps({"data": data}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)
