# yugos-miner-tools

Small, dependency-free tools for miners in the Bittensor SN34 (Yugos) LLM-router competition.

## preflight.py: check a bundle before you pay for a hosted run

A hosted evaluation reserves money up front. A bundle that declares a model the active world card no longer
offers fails at preparation. This script checks your bundle's `models.json` against the live card and policy
first.

```bash
curl -s "https://competition.yugos.ai/api/competition?scope=current" -o policy.json
curl -s https://upload.yugos.ai/world/cards/active -o card.json
python3 -I preflight.py router.zip policy.json card.json preflight            # -> preflight.json, preflight.md
python3 -I preflight.py router.zip policy.json card.json preflight tuned.json  # also compare values and weights
```

**Blockers** (exit code 1). Each applies to every choice in `required_models` and to the `fallback_model`:
- provider not on the card
- model not offered
- effort level not offered for that model
- no token prices
- no reviewed limits, or limits review expiring within a day

With `tuned.json`, a category set that differs from the policy is also a blocker.

**Warnings:**
- With `tuned.json`: a per-answer value moved more than 10%, or a category weight moved more than 0.02, from
  what your router was tuned on.
- Always: a Claude model that a reseller serves in a format other than Anthropic Messages. Those calls get no
  prompt caching, so multi-turn agentic sessions cost far more than you measured.

`tuned.json` looks like:

```json
{"cats": ["chat_qa", "math_code", "agentic"], "value_usd": [2.0579, 1.9832, 3.5151],
 "weights": {"chat_qa": 0.4, "math_code": 0.35, "agentic": 0.25}}
```

## watch.sh: notice a new pack and re-check automatically

```bash
BUNDLE=./router.zip BASE_PACK=competition-v0.5.0 ./watch.sh
# cron: */15 * * * * cd /path/to/yugos-miner-tools && BUNDLE=... BASE_PACK=... ./watch.sh >> watch.log 2>&1
```

Each run fetches the current policy and the active world card, and writes `watch-out/status.json`. The first
time the active pack differs from `BASE_PACK`, it creates `watch-out/NEW_PACK_OPEN` and keeps copies of that
policy and card. It re-runs the preflight whenever the pack, the card or your bundle changes. Optional settings:
- `TUNED=tuned.json`: passed through to the preflight.
- `UPSTREAM_DIR=~/yugos`: reports when `BitMind-AI/yugos` moves past your clone.

It reads public endpoints only. It never touches a wallet and never submits anything.

## Requirements

Python 3.9+ (standard library only), `curl`, and `flock` (util-linux) for the watcher.
