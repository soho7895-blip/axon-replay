"""An allow-listed, paired trace. All durations use integer units."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

SCHEMA = "axon-replay/v1"
MAX_BYTES = 16 * 1024 * 1024
MAX_ATTEMPTS = 50_000


def integer(value, name: str, low: int = 0, high: int = 65_535) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")
    return value


def _fields(obj, fields: str, where: str) -> None:
    if type(obj) is not dict or obj.keys() != set(fields.split()):
        raise ValueError(f"{where} must contain exactly {fields}")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_trace(path: Path) -> dict:
    with path.open("rb") as stream:
        body = stream.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError("trace exceeds 16 MiB")
    data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
    validate(data)
    return data


def canonical(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data: dict) -> str:
    return hashlib.sha256(canonical(data)).hexdigest()


def validate(trace: dict) -> None:
    _fields(trace, "schema source netuid mechid budget_ms rounds", "trace")
    if trace["schema"] != SCHEMA or trace["source"] not in ("synthetic", "loopback", "validator"):
        raise ValueError("unsupported schema or trace source")
    integer(trace["netuid"], "netuid")
    integer(trace["mechid"], "mechid", 0, 255)
    integer(trace["budget_ms"], "budget_ms", 1, 3_600_000)
    rounds = trace["rounds"]
    if type(rounds) is not list or not 1 <= len(rounds) <= 4096:
        raise ValueError("expected 1..4096 rounds")
    cohort = None
    last_block, last_round = -1, -1
    count = 0
    for batch in rounds:
        _fields(batch, "id block attempts", "round")
        last_round = integer(batch["id"], "round id", last_round + 1, 2**53 - 1)
        last_block = integer(batch["block"], "block", last_block, 2**53 - 1)
        attempts = batch["attempts"]
        if type(attempts) is not list or not 2 <= len(attempts) <= 512:
            raise ValueError("each round needs 2..512 miners")
        count += len(attempts)
        if count > MAX_ATTEMPTS:
            raise ValueError(f"at most {MAX_ATTEMPTS} attempts per trace")
        seen = {}
        for row in attempts:
            _fields(row, "uid peer state us ppm", f"attempt in round {last_round}")
            uid = integer(row["uid"], "uid")
            peer = row["peer"]
            if type(peer) is not str or len(peer) != 32 or any(c not in "0123456789abcdef" for c in peer):
                raise ValueError("peer must be a 128-bit lowercase hex fingerprint")
            if uid in seen:
                raise ValueError(f"duplicate UID {uid} in round {last_round}")
            seen[uid] = peer
            state = row["state"]
            if state not in ("ok", "error", "timeout"):
                raise ValueError("unknown response state")
            integer(row["ppm"], "quality ppm", 0, 1_000_000 if state == "ok" else 0)
            if state == "ok":
                integer(row["us"], "response microseconds", 0, 86_400_000_000)
            elif row["us"] is not None:
                raise ValueError("failed or censored requests must carry null us")
        if len(set(seen.values())) != len(seen):
            raise ValueError("one peer appears under multiple UIDs")
        if cohort is None:
            cohort = seen
        elif cohort != seen:
            raise ValueError(f"cohort or hotkey changed in round {last_round}; split the trace at the change")
