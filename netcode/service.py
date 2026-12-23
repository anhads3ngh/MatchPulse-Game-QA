"""Loopback-only match telemetry lab. Run with Python 3.11+."""
import json
import re
import socketserver
import sqlite3
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
NAME = r"[a-zA-Z0-9_-]{1,48}"


class Ledger:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS packets(
                session TEXT, seq INTEGER, rtt INTEGER, late INTEGER,
                copies INTEGER DEFAULT 1, PRIMARY KEY(session, seq)
            );
            CREATE TABLE IF NOT EXISTS errors(reason TEXT PRIMARY KEY, n INTEGER);
        """)

    def ingest(self, data):
        try:
            session, seq, rtt = data.decode("ascii").split(",")
            if not (re.fullmatch(NAME, session) and re.fullmatch("[0-9]{1,7}", seq)
                    and re.fullmatch("[0-9]{1,5}", rtt)):
                raise ValueError
            seq, rtt = int(seq), int(rtt)
        except ValueError:
            with self.lock, self.db:
                self.db.execute("""INSERT INTO errors VALUES('invalid',1)
                    ON CONFLICT(reason) DO UPDATE SET n=n+1""")
            return

        with self.lock, self.db:
            high = self.db.execute(
                "SELECT MAX(seq) FROM packets WHERE session=?", (session,)
            ).fetchone()[0]
            late = int(high is not None and seq < high)
            self.db.execute("""INSERT INTO packets(session,seq,rtt,late) VALUES(?,?,?,?)
                ON CONFLICT(session,seq) DO UPDATE SET copies=copies+1""",
                (session, seq, rtt, late))

    def report(self, session):
        with self.lock:
            rows = self.db.execute("""SELECT seq,rtt,late,copies FROM packets
                WHERE session=? ORDER BY rtt""", (session,)).fetchall()
        if not rows:
            return None
        n = len(rows)
        return dict(session=session, unique=n, duplicates=sum(r[3]-1 for r in rows),
                    missing=max(r[0] for r in rows)+1-n, late=sum(r[2] for r in rows),
                    p95_ms=rows[(95*n-1)//100][1])

    def invalid(self):
        with self.lock:
            return self.db.execute("SELECT coalesce(sum(n),0) FROM errors").fetchone()[0]


@contextmanager
def serve(path="matches.db", udp=9701, http=9702):
    ledger = Ledger(path)

    class Receiver(socketserver.BaseRequestHandler):
        def handle(self):
            ledger.ingest(self.request[0])

    class API(BaseHTTPRequestHandler):
        def do_GET(self):
            match = re.fullmatch("/sessions/(" + NAME + ")", self.path)
            result = ledger.report(match[1]) if match else None
            if self.path == "/health":
                result = {"invalid_packets": ledger.invalid()}
            body = json.dumps(result or {"error": "not found"}).encode()
            self.send_response(200 if result else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    try:
        with socketserver.UDPServer((HOST, udp), Receiver) as rx, \
                ThreadingHTTPServer((HOST, http), API) as api:
            for server in (rx, api):
                threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
            try:
                yield rx.server_address, "http://%s:%d" % api.server_address
            finally:
                rx.shutdown()
                api.shutdown()
    finally:
        ledger.db.close()


if __name__ == "__main__":
    with serve() as endpoints:
        print("Listening on", endpoints)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
