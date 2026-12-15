# Axon Replay

**Bittensor Global Hackathon 2026 · Track 2 · Developer Tools & Infrastructure**

A subnet maintainer wants to reduce a validator timeout. A faster response curve looks attractive, but will the same miners still earn credit? Testing two live runs mixes the change with different tasks, network conditions and miner populations. Axon Replay compares both policies on one matched trace.

## Working prototype

Capture a validator’s existing quality scores, client timings and UID bindings. The tool checks identity continuity, scores every attempted round under both deadlines and displays the exact responses that lost credit. A Python command can fail a pull request when the leader changes or weight drift crosses a team’s threshold. Opening the generated HTML needs no server, account or wallet.

The [interactive demonstration](https://soho7895-blip.github.io/axon-replay/) starts with 144 synthetic attempts. At 550 ms the leader changes from UID 17 to UID 43 and 18.04% of the normalized local weight shifts. The earliest deadline meeting the original-leader and 5% drift constraints is 834 ms. Removing one round at that boundary still changes the result. At 900 ms the original leader survives all 24 omission tests. A reviewer can now discuss a specific 66 ms trade-off.

[Watch the demo](media/walkthrough.mp4) · [Inspect the HTTPX trace](examples/measured.json) · [Read the SDK receipt](examples/sdk-proof.json)

## Why Bittensor teams can use it

SDK 11 gives developers typed metagraphs while leaving miner communication to each application. Axon Replay binds a UID to a hotkey fingerprint and mechanism at dispatch time, rejects mixed cohorts and provides HTTPX, manual timing and legacy Synapse adapters. It leaves the subnet’s quality scorer in the validator. A separate check against the actual SDK verified all 256 UID bindings in a public Finney snapshot and matched 1,006 normalization vectors. The public chain check does not measure miner performance. The included HTTP experiment measures localhost response times.

## Go-to-market plan

The first users are subnet maintainers reviewing timeout and validator releases. Start with an MIT-licensed CLI, a copyable integration and a self-contained report that reviewers can attach to pull requests. Recruit three design partners through subnet maintainer channels, SDK issue discussions and a short technical workshop. Ask each partner to run a historical matched cohort privately, compare one proposed change and review the result with a second engineer.

For the first 30 days, measure minutes from checkout to a valid local report, the number of teams repeating a run on a later release, and whether a finding changed a review decision. Pilot targets are a first report within 15 minutes and repeat usage by two of three partners. These are proposed targets. No adoption or revenue is claimed.

In days 31–60, prioritize adapters for the most common partner scoring patterns and test rotating cohorts separately. In days 61–90, pilot a paid, self-hosted team service for private report retention, policy approvals and audit history. Keep the replay engine open and allow all analysis to stay inside the operator’s infrastructure. Validate willingness to pay before building a hosted service.

## Scope and disclosure

The current tool addresses matched rounds with bounded quality scores and fixed response traces. It does not forecast emissions, reproduce consensus or submit weights. The next validation step is a partner-owned historical trace with independent checks against its scoring function.

All submitted implementation work was created during the hackathon with AI coding assistance. No pre-existing project code or previously awarded submission was reused.
