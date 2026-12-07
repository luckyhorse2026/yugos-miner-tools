#!/usr/bin/env bash
# Watch the Yugos (SN34) competition for a new benchmark pack and keep a router bundle checked against the live
# policy and world card. Meant for cron (every 15 min). Public endpoints only: no wallet, no keys, no submission.
#
#   BUNDLE=./router.zip BASE_PACK=competition-v0.5.0 ./watch.sh
#
# Writes into $OUT (default ./watch-out):
#   status.json         state (waiting | NEW_PACK_OPEN), pack, card, upstream repo, last preflight result
#   NEW_PACK_OPEN       created the first time the active pack differs from $BASE_PACK (holds the detection time)
#   policy-<pack>.json, card-<pack>-<sha>.json   copies taken at that moment
#   preflight-latest.{json,md}                   the bundle checked against the current policy + card
# Optional: TUNED=tuned.json (see preflight.py); UPSTREAM_DIR=path to your clone of BitMind-AI/yugos, to report
# when upstream moves (a new pack may need a newer packager or bring new review rules).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
: "${BUNDLE:?set BUNDLE to your router zip}" "${BASE_PACK:?set BASE_PACK to the pack you built for}"
BUNDLE=$(readlink -f "$BUNDLE"); [ -n "${TUNED:-}" ] && TUNED=$(readlink -f "$TUNED")
OUT=${OUT:-./watch-out}; mkdir -p "$OUT"; cd "$OUT"
exec 9>.watch.lock; flock -n 9 || exit 0
now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
UA="yugos-miner-tools-watch"

curl -sS --fail --max-time 60 -A "$UA" "https://competition.yugos.ai/api/competition?scope=current" -o policy-current.json.tmp \
  && mv policy-current.json.tmp policy-current.json || { echo "$now policy fetch failed"; exit 0; }
pack=$(python3 -I -c 'import json;print(json.load(open("policy-current.json")).get("activePackId") or "")')
[ -n "$pack" ] || { echo "$now no activePackId"; exit 0; }

curl -sS --fail --max-time 60 -A "$UA" https://upload.yugos.ai/world/cards/active -o card-current.json.tmp \
  && mv card-current.json.tmp card-current.json || echo "$now card fetch failed; using the last card"
[ -s card-current.json ] || exit 0
card=$(python3 -I -c 'import json;print((json.load(open("card-current.json")).get("sha256") or "")[:12])')

upstream=unknown
if [ -n "${UPSTREAM_DIR:-}" ]; then
  remote=$(timeout 60 git ls-remote https://github.com/BitMind-AI/yugos HEAD 2>/dev/null | cut -c1-7)
  local_head=$(git -C "$UPSTREAM_DIR" rev-parse --short=7 HEAD 2>/dev/null)
  upstream=same; [ -n "$remote" ] && [ "$remote" != "$local_head" ] && upstream="changed:$local_head->$remote"
fi

state=waiting
if [ "$pack" != "$BASE_PACK" ]; then
  state=NEW_PACK_OPEN
  [ -f NEW_PACK_OPEN ] || { echo "$now $pack" > NEW_PACK_OPEN; cp policy-current.json "policy-$pack.json"; cp card-current.json "card-$pack-$card.json"; echo "$now NEW PACK $pack detected"; }
fi

key="$pack $card $(stat -c %Y "$BUNDLE")"
if [ "$key" != "$(cat .last_key 2>/dev/null)" ]; then
  python3 -I "$HERE/preflight.py" "$BUNDLE" policy-current.json card-current.json preflight-latest ${TUNED:+"$TUNED"} > preflight-latest.out 2>&1
  echo "$key" > .last_key
  echo "$now preflight ($pack, card $card): $(head -1 preflight-latest.out)"
fi
python3 -I - "$state" "$pack" "$card" "$now" "$upstream" <<'PY'
import json, os, sys
state, pack, card, now, upstream = sys.argv[1:6]
pf = json.load(open("preflight-latest.json")) if os.path.exists("preflight-latest.json") else {}
json.dump({"state": state, "pack": pack, "card": card, "upstream_repo": upstream, "checked_at": now, "preflight_ok": pf.get("ok"),
           "blockers": pf.get("blockers"), "warnings": pf.get("warnings"), "preflight_at": pf.get("checked_at")},
          open("status.json", "w"), indent=1)
PY
