import contextlib
import copy
from datetime import timedelta
import io
import json
from pathlib import Path
import random
from types import SimpleNamespace as Object
import unittest

from axon_replay.__main__ import html_report, main
from axon_replay.adapters import Observation, Peer, capture
from axon_replay.engine import analyze, quantize
from axon_replay.trace import canonical, read_trace, validate
from examples.scenario import fixture

ROOT = Path(__file__).resolve().parents[1]


def run(trace, base=1200, trial=550, bp=500):
    return analyze(trace, baseline_ms=base, candidate_ms=trial, limit_bp=bp)


def frame(report, ms):
    return next(f for f in report["frames"] if f["ms"] == ms)


def tiny(rows, budget=10):
    trials = []
    for i, cells in enumerate(rows):
        trials.append((i, [
            Observation.success(Peer.from_hotkey(4, 0, i, uid, f"peer-{uid}"), us, q)
            for uid, (us, q) in enumerate(cells)]))
    return capture(trials, budget_ms=budget, source="synthetic")


class EngineTests(unittest.TestCase):
    def test_known_synthetic_regression(self):
        r = run(fixture())
        self.assertEqual([17], r["baseline_leaders"])
        self.assertEqual([43], r["candidate_leaders"])
        self.assertAlmostEqual(.18036940001961987, r["drift"])
        self.assertEqual(834, r["first_pass_ms"])
        self.assertFalse(r["passed"])
        self.assertEqual(23, frame(r, 834)["stable_rounds"])
        self.assertEqual(24, frame(r, 900)["stable_rounds"])

    def test_attempts_are_the_denominator(self):
        t = tiny([[(1000, 1), (2000, 1)], [(3000, 1), (2000, .5)]])
        result = frame(run(t, 10, 2), 2)
        self.assertEqual([.75, .5], [m["score"] for m in result["miners"]])
        self.assertEqual([1], result["leaders"])

    def test_failures_are_zero_and_counted(self):
        t = tiny([[(1000, 1), (1000, .9)], [(1000, 1), (1000, .9)]])
        t["rounds"][0]["attempts"][0].update(state="timeout", us=None, ppm=0)
        t["rounds"][1]["attempts"][1].update(state="error", us=None, ppm=0)
        r = run(t, 10, 10)
        self.assertEqual([.5, .45], [m["score"] for m in frame(r, 10)["miners"]])
        self.assertEqual((1, 1), (r["errors"], r["timeouts"]))

    def test_ties_and_inclusive_boundary(self):
        t = tiny([[(1000, 1), (1001, 1), (2000, .5)]])
        self.assertEqual([0, 1], run(t, 10, 1)["baseline_leaders"])
        self.assertEqual([0], run(t, 10, 1)["candidate_leaders"])
        self.assertEqual([1, 1, 3], [m["rank"] for m in frame(run(t, 10, 2), 2)["miners"]])
        self.assertEqual(2, run(t, 10, 1)["first_pass_ms"])

    def test_drift_gate_is_inclusive(self):
        t = tiny([[(1000, .9), (2000, .1)]])
        self.assertTrue(run(t, 10, 1, 1000)["passed"])
        self.assertFalse(run(t, 10, 1, 999)["passed"])

    def test_leader_gate_even_when_drift_allowed(self):
        self.assertFalse(run(fixture(), bp=10_000)["passed"])

    def test_empty_mass_is_undefined(self):
        t = tiny([[(1001, 1), (4000, .5)]])
        self.assertIsNone(run(t, 10, 1)["drift"])
        self.assertFalse(run(t, 10, 1)["passed"])
        with self.assertRaisesRegex(ValueError, "no positive baseline"):
            run(t, 1, 10)

    def test_extrapolation_blocked(self):
        with self.assertRaisesRegex(ValueError, "capture budget"):
            run(fixture(), trial=1501)

    def test_exact_sweep_matches_brute_force(self):
        rng = random.Random(44)
        for _ in range(25):
            t = tiny([[(rng.randrange(1, 10_001), rng.random()) for _ in range(5)] for _ in range(4)])
            limit = rng.randrange(0, 10_001)
            r = run(t, 10, 5, limit)
            # Deliberately independent brute-force check over all possible integer ms.
            def scores(ms):
                return [sum(batch["attempts"][i]["ppm"] for batch in t["rounds"]
                            if batch["attempts"][i]["us"] <= ms * 1000) for i in range(5)]
            base = scores(10)
            for ms in range(1, 11):
                result = scores(ms)
                if sum(result) and base.index(max(base)) == result.index(max(result)):
                    drift = sum(abs(a / sum(base) - b / sum(result)) for a, b in zip(base, result)) / 2
                    if drift <= limit / 10_000:
                        self.assertEqual(ms, r["first_pass_ms"])
                        break

    def test_normalize_rounding_and_dropping_zero(self):
        self.assertEqual({}, quantize({1: 0, 2: 0}))
        self.assertEqual({1: 65535, 3: 2}, quantize({1: 131070, 2: 1, 3: 3}))


class TraceTests(unittest.TestCase):
    def test_rejects_payloads_and_invalid_units(self):
        for change in [dict(body="private"), dict(ppm=True), dict(ppm=-1), dict(us=1.2),
                       dict(uid=65536), dict(state="timeout", ppm=0, us=100),
                       dict(state="error", us=None, ppm=1000)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                t = fixture()
                t["rounds"][0]["attempts"][0].update(change)
                validate(t)

    def test_blocks_identity_reuse_and_unpaired_rounds(self):
        for edit in ("swap", "duplicate", "drop", "same_peer"):
            t = fixture()
            rows = t["rounds"][-1]["attempts"]
            if edit == "swap":
                rows[0]["peer"] = "0" * 32
            elif edit == "duplicate":
                rows.append(copy.copy(rows[0]))
            elif edit == "drop":
                rows.pop()
            else:
                rows[1]["peer"] = rows[0]["peer"]
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                validate(t)

    def test_duplicate_json_key(self):
        path = Object(open=lambda mode: io.BytesIO(b'{"uid":1,"uid":2}'))
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            read_trace(path)

    def test_committed_reports_reproduce(self):
        t = fixture()
        self.assertEqual(t, read_trace(ROOT / "examples/paired.json"))
        self.assertEqual(canonical(run(t)) + b"\n", (ROOT / "examples/report.json").read_bytes())
        self.assertEqual(html_report(run(t), t), (ROOT / "index.html").read_text(encoding="utf8"))
        t = read_trace(ROOT / "examples/measured.json")
        self.assertEqual(t["source"], "loopback")
        self.assertEqual(html_report(run(t, 150, 60), t),
                         (ROOT / "examples/measured.html").read_text(encoding="utf8"))

    def test_cli_exit_codes(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            args = [str(ROOT / "examples/paired.json"), "--check", "--baseline", "1200", "--candidate"]
            self.assertEqual(0, main(args + ["834"]))
            self.assertEqual(1, main(args + ["550"]))
            self.assertEqual(2, main(args + ["1501"]))
            self.assertEqual(2, main(args + ["834", "--json", args[0]]))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.graph = Object(netuid=8, mechid=1, block=876,
                            neuron=lambda uid: Object(uid=uid, hotkey=f"PUBLIC-IDENTITY-{uid}"))
        self.peer = Peer.from_metagraph(self.graph, 9)

    def test_http_adapter_drops_unneeded_fields(self):
        response = Object(status_code=200, elapsed=timedelta(microseconds=123456),
                          content="secret text", headers={"auth": "credential"})
        obs = Observation.from_httpx(self.peer, response, .766001)
        failed = Observation.failed(Peer.from_metagraph(self.graph, 1))
        t = capture([(3, [obs, failed])], budget_ms=200)
        self.assertEqual((123456, 766001), (obs.us, obs.ppm))
        self.assertEqual((8, 1), (t["netuid"], t["mechid"]))
        for token in ("credential", "PUBLIC-IDENTITY", "secret text"):
            self.assertNotIn(token, json.dumps(t))

    def test_http_errors(self):
        self.assertEqual("error", Observation.from_httpx(self.peer, Object(status_code=503), 1).state)

    def test_legacy_timing_and_timeout(self):
        synapse = Object(dendrite=Object(status_code=200, process_time="0.1230001"),
                         axon=Object(hotkey="PUBLIC-IDENTITY-9"))
        self.assertEqual(123001, Observation.from_synapse(self.peer, synapse, 1).us)
        synapse.axon.hotkey = "mismatch"
        with self.assertRaisesRegex(ValueError, "hotkey"):
            Observation.from_synapse(self.peer, synapse, 1)
        synapse.dendrite.status_code = "408"
        self.assertEqual("timeout", Observation.from_synapse(self.peer, synapse, 1).state)

    def test_mixed_mechanisms_and_blocks(self):
        for mech, block in [(1, 877), (0, 876)]:
            other = Peer.from_hotkey(8, mech, block, 8, "other")
            with self.assertRaises(ValueError):
                capture([(1, [Observation.failed(self.peer), Observation.failed(other)])], budget_ms=10)

    def test_rejects_nonfinite_quality(self):
        for v in [float("nan"), float("inf"), 1.001]:
            with self.assertRaises(ValueError):
                Observation.success(self.peer, 5, v)
