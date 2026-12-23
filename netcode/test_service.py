import json
import random
import socket
import tempfile
import time
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from service import Ledger, serve


class Tests(unittest.TestCase):
    def setUp(self):
        self.store = Ledger(":memory:")
        self.addCleanup(self.store.db.close)

    def test_late_repairs_gap(self):
        self.store.ingest(b"a,2,50")
        self.assertEqual(self.store.report("a")["missing"], 2)
        self.store.ingest(b"a,0,10")
        self.assertEqual(self.store.report("a")["missing"], 1)
        self.assertEqual(self.store.report("a")["late"], 1)

    def test_retry_keeps_first_sample(self):
        for packet in [b"a,0,17", b"a,0,900"]:
            self.store.ingest(packet)
        self.assertEqual(self.store.report("a"), dict(session="a", unique=1,
                         missing=0, duplicates=1, late=0, p95_ms=17))

    def test_invalid(self):
        for data in [b"", b"\xff", b"x,-1,0", b"/,2,1", b"x,0,100000", b"a,1,2,3"]:
            self.store.ingest(data)
        self.assertEqual(self.store.invalid(), 6)
        self.assertIsNone(self.store.report("a"))

    def test_isolation(self):
        for name in ["a", "b"]:
            self.store.ingest(f"{name},0,30".encode())
        self.assertEqual(self.store.report("a")["duplicates"], 0)

    def test_shuffled_stream(self):
        stream = list(range(1000)) * 2
        random.Random(7).shuffle(stream)
        for i in stream:
            self.store.ingest(f"test,{i},{i}".encode())
        result = self.store.report("test")
        self.assertEqual([result[k] for k in ("unique", "duplicates", "missing", "p95_ms")],
                         [1000, 1000, 0, 949])

    def test_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            for count in [0, 1]:
                db = Ledger(folder + "/test.db")
                db.ingest(b"a,0,10")
                self.assertEqual(db.report("a")["duplicates"], count)
                db.db.close()

    def test_udp_to_http(self):
        with serve(":memory:", 0, 0) as (udp, base), socket.socket(
                socket.AF_INET, socket.SOCK_DGRAM) as client:
            with self.assertRaises(HTTPError) as err:
                urlopen(base + "/sessions/s", timeout=2)
            self.assertEqual(err.exception.code, 404)
            client.sendto(b"s,0,35", udp)
            client.sendto(b"bad", udp)
            for _ in range(50):
                with urlopen(base + "/health", timeout=2) as response:
                    if json.load(response)["invalid_packets"]:
                        break
                time.sleep(0.01)
            else:
                self.fail("UDP processing timed out")
            with urlopen(base + "/sessions/s", timeout=2) as response:
                self.assertEqual(json.load(response)["p95_ms"], 35)
