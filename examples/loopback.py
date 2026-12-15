"""Measure real HTTPX timings against three artificial services on localhost."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time

from axon_replay.adapters import Observation, Peer, capture
from axon_replay.trace import canonical


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        uid, trial = map(int, self.path[1:].split("/"))
        time.sleep(({3: 12, 7: 45, 11: 75}[uid] + trial % 4 * 3) / 1000)
        self.send_response(503 if uid == 7 and trial == 2 else 200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


def measure():
    import httpx
    batches = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(trust_env=False, timeout=1.0) as client:
                for trial in range(1, 9):
                    batch = []
                    for uid, q in [(3, .62), (7, .82), (11, .94)]:
                        peer = Peer.from_hotkey(1, 0, 1000 + trial, uid, f"localhost-{uid}")
                        try:
                            response = client.get(f"http://127.0.0.1:{server.server_port}/{uid}/{trial}")
                            obs = Observation.from_httpx(peer, response, q)
                        except httpx.TimeoutException:
                            obs = Observation.failed(peer, timeout=True)
                        batch.append(obs)
                    batches.append((trial, batch))
        finally:
            server.shutdown()
            thread.join()
    return capture(batches, budget_ms=1000, source="loopback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.write_bytes(canonical(measure()) + b"\n")
