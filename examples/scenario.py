"""Generate the same paired stress trace on every platform."""

from pathlib import Path

from axon_replay.adapters import Observation, Peer, capture
from axon_replay.trace import canonical


def fixture():
    batches = []
    for round_id in range(1, 25):
        rows = []
        # Scenarios exercise a slower high-quality peer, steady reference,
        # bursty latency, a long tail, occasional errors and fast lower quality.
        for uid, quality, min_ms, spread in [
            (17, .968, 381, 562), (43, .846, 191, 253), (58, .912, 258, 482),
            (71, .875, 325, 684), (83, .806, 201, 414), (92, .615, 92, 216),
        ]:
            peer = Peer.from_hotkey(1, 0, 1000 + round_id, uid, f"test-only-{uid}")
            if (uid, round_id) in {(71, 7), (71, 20), (58, 13), (83, 11)}:
                rows.append(Observation.failed(peer, timeout=True))
                continue
            if (uid, round_id) in {(83, 5), (71, 16)}:
                rows.append(Observation.failed(peer))
                continue
            latency = min_ms + ((round_id * 127 + uid * 19 + round_id**2 * 3) % spread)
            quality_delta = ((round_id * 13 + uid) % 41 - 20) / 1000
            rows.append(Observation.success(peer, latency * 1000, quality + quality_delta))
        batches.append((round_id, rows))
    return capture(batches, budget_ms=1500, source="synthetic")


if __name__ == "__main__":
    Path("examples/paired.json").write_bytes(canonical(fixture()) + b"\n")
