# Axon Replay

**Catch ranking changes before shipping a shorter Bittensor validator timeout.** Replay one set of matched rounds, inspect which responses lost credit and find the earliest deadline that keeps both the leading miners and a configurable bound on weight drift.

[Interactive replay](https://soho7895-blip.github.io/axon-replay/) · [Captioned walkthrough](media/walkthrough.mp4) · [Local HTTP experiment](https://soho7895-blip.github.io/axon-replay/examples/measured.html) · [Project proposal](PITCH.md)

![Replay of six synthetic miners at a 550 ms deadline, showing UID 43 in first place and 15 excluded responses from UID 17](media/review.png)

## Try the prototype

Open `index.html` directly in a browser and choose **Guided demo**. The self-contained report reads no external resources. Select a miner, then a round, to see the timing, original quality and earned reward. **Export replay JSON** contains the complete trace, report and inspection state. Use its `trace` member as the CLI input for a fresh run.

The CLI requires Python 3.10+ and has no runtime dependencies. From a checkout, run

```sh
python -m axon_replay examples/paired.json --baseline 1200 --candidate 550 --html review.html --json review.json
python -m axon_replay examples/paired.json --baseline 1200 --candidate 900 --check --limit-bp 500
python -m unittest discover -s tests -v
```

Optionally install with `python -m pip install .` to use `axon-replay` from other directories. The default command reports the outcome. With `--check`, an accepted change exits 0 and a regression exits 1. Invalid input or file errors exit 2. Reports are written before a regression exit.

### One policy change, three outcomes

All three experiments compare against the same 1,200 ms baseline. The [fixture](examples/paired.json) contains 24 paired rounds, six synthetic miners, four timeouts and two errors. The 5% limit is a configurable example.

| Deadline | On time | Leading UID | Weight drift | Leader unchanged after dropping a round | Decision |
| ---: | ---: | ---: | ---: | ---: | --- |
| 550 ms | 102 of 144 | 43 | 18.04% | 24 of 24 | Review |
| 834 ms | 131 of 144 | 17 | 3.69% | 23 of 24 | Pass |
| 900 ms | 135 of 144 | 17 | 1.55% | 24 of 24 | Pass |

At 550 ms, 15 of UID 17’s responses lose credit. Round 1 alone shows the mechanism. Quality was 0.978 and arrival was 834 ms. The earliest passing deadline is 834 ms, but the leader changes in one of the leave-one-round-out checks. At 900 ms the leader survives all 24 checks. A maintainer can weigh that evidence against the extra 66 ms. The last column never treats a leave-one-out count as a statistical guarantee.

## Integrate an existing validator

The [Bittensor 11 migration guide](https://www.bittensor.com/docs/migration) describes the move to typed metagraphs and application-owned networking. Bind each UID to the metagraph **before** dispatch. Keep the subnet’s existing request, authentication and quality scorer. Collect final non-streaming HTTPX responses, explicit errors and timeouts from the same workload. The adapter selects timing, identity and score fields only.

```python
from pathlib import Path
import httpx
from axon_replay.adapters import Peer, Observation, capture
from axon_replay.trace import canonical


def observe(peer, send, score):
    # send() is your existing client call with the common capture budget.
    try:
        response = send()
    except httpx.TimeoutException:
        return Observation.failed(peer, timeout=True)
    except httpx.TransportError:
        return Observation.failed(peer)
    quality = score(response) if response.is_success else 0
    return Observation.from_httpx(peer, response, quality)


def record_round(graph, uids, send_for, score):
    peers = [Peer.from_metagraph(graph, uid) for uid in uids]
    return [observe(peer, lambda: send_for(peer.uid), score) for peer in peers]


def save_run(batches, budget_ms):
    # batches contains (round_id, list[Observation]) pairs in time order.
    trace = capture(batches, budget_ms=budget_ms)
    Path("private-trace.json").write_bytes(canonical(trace))
```

Use `graph = client.subnets.metagraph(netuid=1)` with an existing synchronous SDK 11 client, or await the corresponding async call. Keep your production fan-out and use the same observation conversion after responses settle. HTTPX phase timeouts can differ from an end-to-end deadline. Use an explicit common observation horizon in the caller, preserve timeout attempts and avoid interpreting partial streams as completed results. For any transport, `Observation.success(peer, elapsed_us, quality)` accepts client-measured time and a finite score in [0, 1].

For legacy Dendrite integrations, use `Peer.from_hotkey(netuid, mechid, block, uid, hotkey)` and `Observation.from_synapse(peer, synapse, quality)` with `deserialize=False`. This reads the [legacy client’s](https://github.com/RaoFoundation/bittensor/blob/master/bittensor/core/dendrite.py) `dendrite.process_time` in seconds and status code. This compatibility path was tested against field-shaped objects. The live SDK check below targets v11.

### Verifiable evidence

* **Public SDK integration.** On 14 December 2026, the [read-only probe](examples/verify_sdk.py) verified 256 UID bindings on Finney SN1 mechanism 0 at block 9,720,476. [The receipt](examples/sdk-proof.json) stores only aggregate counts and a digest. The same run compared our u16 preview against `bittensor.intents.normalize` from [SDK 11.3.11](https://pypi.org/project/bittensor/11.3.11/) on 1,006 vectors, including rounding boundaries. Every vector matched. Current chain state changes over time.
* **Measured transport.** The [loopback experiment](examples/loopback.py) timed 24 local HTTPX requests to three controlled services on 127.0.0.1, with one intentional HTTP 503. The [captured trace](examples/measured.json) uses real client timings and assigned quality scores. Its 150 → 60 ms replay changes the leader from UID 11 to UID 3. Timings vary by machine. The trace makes no claims about production miners.
* **Deterministic fixture.** The [generator](examples/scenario.py) creates all synthetic identities, blocks, timings and scores in the main demo. No synthetic response is attributed to a real hotkey. The tests regenerate the main input and both HTML reports and verify the exact committed outputs.

On a supported Linux environment with Python 3.12, the following optional checks install the SDK and HTTPX. Only the final command reads a public chain endpoint. None of these commands signs data, sends a transaction, queries miners or needs a wallet.

```sh
python -m pip install ".[sdk]"
python -m examples.verify_sdk
python -m examples.loopback --out local-measurement.json
python -m axon_replay local-measurement.json --baseline 150 --candidate 60 --html local-review.html
python -m examples.verify_sdk --live 1
```

## Computation and limits

1. The [trace validator](axon_replay/trace.py) requires a single netuid and mechanism, increasing round IDs, nondecreasing blocks and one attempt per UID in a fixed cohort. It rejects UID reassignment, duplicate peers, incomplete rounds, duplicate JSON keys and unknown fields. Split traces at registration changes and by matched workloads. The tool cannot verify that the task given to each miner was identical.
2. Quality is recorded in integer millionths. Successful attempts earn their quality when elapsed microseconds are at or below the deadline. Every other attempt earns zero. Mean reward divides by the total round count. Equal positive totals share a rank. Zero rewards are unranked. An empty baseline is invalid and a zero-mass candidate always fails.
3. Divide each miner’s sum by the sum over all miners. Drift is half the sum of absolute differences between these shares and the baseline shares. The [engine](axon_replay/engine.py) compares integer cross-products against the basis-point threshold. The pass condition also requires an identical set of leaders. Leave-one-out checks remove an entire matched round at a time.
4. Rewards change only at whole-millisecond arrival thresholds. The engine sorts successful arrivals, applies equal thresholds together and checks each successive interval until the first pass. Later deadlines can fail again. The chart connects at most 34 sampled deadlines including baseline, candidate and first pass. The earliest pass search uses all eligible events.
5. The u16 column scales each positive score relative to the maximum, rounds to the nearest 16-bit integer and drops zeros. It previews one normalization step. Subnet limits, eligibility, clipping, commit-reveal, consensus and emissions are outside this local comparison. Validators with history-dependent, nonlinear or joint scoring need a corresponding extension before applying these results to deployment.

Input is limited to 16 MiB, 50,000 attempts, 4,096 rounds and 512 peers. The CLI refuses deadlines beyond the capture budget because a timed-out request may have completed later. Replay cannot predict how changing the timeout would affect server load, retries or the population of respondents.

**Privacy.** Keep production traces and reports private. Fingerprints are truncated SHA-256 values of public identifiers and can be linked to known hotkeys. No response bodies, prompts, headers, raw hotkeys or credentials are required. The HTML and exported JSON include the whole allowed trace. Input hashes identify the canonical serialized data and do not authenticate its origin.

## Reproduce the demo

```sh
python -m examples.scenario
python -m axon_replay examples/paired.json --baseline 1200 --candidate 550 --html index.html --json examples/report.json
python -m axon_replay examples/measured.json --baseline 150 --candidate 60 --html examples/measured.html
python -m unittest discover -s tests
```

For browser checks and media only, install `playwright` and `imageio-ffmpeg` with an existing Chrome installation. Run `python tools/check_ui.py` and `python tools/record.py`. Both open local pages in an isolated offline browser. The captioned walkthrough uses frames from the actual controls. [Mobile view](media/mobile.png) and [desktop view](media/review.png) are included.

## Hackathon disclosure

2026 Bittensor Global Hackathon, Track 2, Developer Tools & Infrastructure. The replay engine, adapters, tests, examples, interface and proposal were created during this hackathon with AI coding assistance. No earlier project implementation or award entry was reused. External SDKs and tools retain their own licenses. This project is independent of Bittensor and released under the [MIT License](LICENSE).
