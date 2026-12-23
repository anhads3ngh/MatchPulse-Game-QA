"""Reproduce an apparent drop, a retry and a late arrival on real loopback sockets."""
import json
import socket
import time
from urllib.request import urlopen

from service import serve


def replay():
    with serve(":memory:", 0, 0) as (udp, base), socket.socket(
            socket.AF_INET, socket.SOCK_DGRAM) as client:
        for seq, latency in [(0, 18), (2, 42), (2, 900), (1, 25), (4, 31)]:
            client.sendto(f"arena,{seq},{latency}".encode(), udp)
            time.sleep(0.03)
            with urlopen(base + "/sessions/arena", timeout=2) as response:
                print(f"seq={seq}", json.load(response))


if __name__ == "__main__":
    replay()
