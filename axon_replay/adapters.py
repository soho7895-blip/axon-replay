"""Keep the validator's scorer. Read its final quality and timing, never payloads."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256

from .trace import SCHEMA, integer, validate


@dataclass(frozen=True)
class Peer:
    netuid: int
    mechid: int
    block: int
    uid: int
    fingerprint: str

    @classmethod
    def from_hotkey(cls, netuid: int, mechid: int, block: int, uid: int, hotkey: str):
        """For validators with a local UID map, including older SDK clients."""
        if not isinstance(hotkey, str) or not hotkey.strip():
            raise ValueError("missing hotkey")
        fingerprint = sha256(f"axon-replay/v1/{netuid}/{hotkey}".encode()).hexdigest()[:32]
        return cls(netuid, mechid, block, uid, fingerprint)

    @classmethod
    def from_metagraph(cls, graph, uid: int):
        """Bittensor 11 typed Metagraph. Bind the identity at dispatch time."""
        neuron = graph.neuron(uid)
        if neuron.uid != uid:
            raise ValueError("metagraph UID mismatch")
        return cls.from_hotkey(graph.netuid, graph.mechid, graph.block, uid, neuron.hotkey)


@dataclass(frozen=True)
class Observation:
    peer: Peer
    state: str
    us: int | None
    ppm: int

    @classmethod
    def failed(cls, peer: Peer, *, timeout: bool = False):
        return cls(peer, "timeout" if timeout else "error", None, 0)

    @classmethod
    def success(cls, peer: Peer, elapsed_us: int, quality: float):
        q = Decimal(str(quality))
        if not q.is_finite() or not 0 <= q <= 1:
            raise ValueError("quality must be finite and between 0 and 1")
        return cls(peer, "ok", integer(elapsed_us, "elapsed_us", 0, 86_400_000_000),
                   int((q * 1_000_000).to_integral_value()))

    @classmethod
    def from_httpx(cls, peer: Peer, response, quality: float):
        """For a completed non-streaming HTTPX response in a v11 validator."""
        if not 200 <= response.status_code < 300:
            return cls.failed(peer)
        duration = response.elapsed
        us = ((duration.days * 86400 + duration.seconds) * 1_000_000 + duration.microseconds)
        return cls.success(peer, us, quality)

    @classmethod
    def from_synapse(cls, peer: Peer, synapse, quality: float):
        """For legacy Dendrite(..., deserialize=False). Client timing is in seconds."""
        client = synapse.dendrite
        status = str(client.status_code)
        if status != "200":
            return cls.failed(peer, timeout=status == "408")
        remote = getattr(getattr(synapse, "axon", None), "hotkey", None)
        if remote and Peer.from_hotkey(peer.netuid, peer.mechid, peer.block, peer.uid, remote) != peer:
            raise ValueError("response hotkey differs from dispatch identity")
        if client.process_time is None:
            raise ValueError("successful Synapse has no client timing")
        seconds = Decimal(str(client.process_time))
        if not seconds.is_finite() or not 0 <= seconds <= 86400:
            raise ValueError("invalid client timing")
        us = int((seconds * 1_000_000).to_integral_value(rounding=ROUND_CEILING))
        return cls.success(peer, us, quality)


def capture(batches, *, budget_ms: int, source: str = "validator") -> dict:
    """Convert (round_id, observations) pairs to an allow-listed JSON object."""
    trace = dict(schema=SCHEMA, source=source, budget_ms=budget_ms, rounds=[])
    for round_id, observations in batches:
        attempts = []
        block = None
        for obs in observations:
            peer = obs.peer
            if (trace.setdefault("netuid", peer.netuid) != peer.netuid or
                    trace.setdefault("mechid", peer.mechid) != peer.mechid):
                raise ValueError("mixed subnets or mechanisms")
            if block is not None and block != peer.block:
                raise ValueError("one round must share a metagraph block")
            block = peer.block
            attempts.append(dict(uid=peer.uid, peer=peer.fingerprint, state=obs.state,
                                 us=obs.us, ppm=obs.ppm))
        trace["rounds"].append(dict(id=round_id, block=block,
                                    attempts=sorted(attempts, key=lambda row: row["uid"])))
    validate(trace)
    return trace
