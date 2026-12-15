"""Optional interoperability check against the installed Bittensor SDK."""

import argparse
import importlib.metadata
import json
import random
from hashlib import sha256
from pathlib import Path

from axon_replay.adapters import Peer
from axon_replay.engine import quantize
from axon_replay.trace import canonical


def verify(graph):
    """Only expose counts and a digest of public UID-to-peer bindings."""
    pairs = sorted((n.uid, Peer.from_metagraph(graph, n.uid).fingerprint) for n in graph)
    if not pairs or len(set(u for u, _ in pairs)) != len(pairs):
        raise ValueError("empty or duplicate metagraph")
    if len(set(id_ for _, id_ in pairs)) != len(pairs):
        raise ValueError("non-unique hotkeys")
    return dict(netuid=graph.netuid, mechid=graph.mechid, block=graph.block,
                verified_bindings=len(pairs), uid_map_sha256=sha256(canonical(pairs)).hexdigest())


def parity(normalize):
    cases = [[0, 0], [1], [1, 2], [0, 1, 1], [1, 10**9], [131070, 1, 3, 5]]
    rng = random.Random(191)
    for _ in range(1000):
        cases.append([rng.randrange(0, 4096 * 1_000_000 + 1) for _ in range(rng.randrange(2, 257))])
    for i, scores in enumerate(cases):
        uids = list(range(len(scores)))
        ids, values = normalize(uids, scores)
        if quantize(dict(zip(uids, scores))) != dict(zip(ids, values)):
            raise AssertionError(f"SDK quantization mismatch in vector {i}")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=int, metavar="NETUID", help="also read a public Finney metagraph")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    import bittensor as bt
    result = dict(sdk_version=importlib.metadata.version("bittensor"),
                  matched_vectors=parity(bt.intents.normalize))
    if args.live is not None:
        # Public, read-only metagraph. No miner requests or calls to the wallet API.
        client = bt.Subtensor(network="finney")
        result["finney"] = verify(client.subnets.metagraph(netuid=args.live))
    body = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.write_bytes((body + "\n").encode())
    print(body)


if __name__ == "__main__":
    main()
