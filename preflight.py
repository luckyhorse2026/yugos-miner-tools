#!/usr/bin/env python3
"""Pre-submission check of a router bundle against the live competition policy and world card.

  python3 -I preflight.py BUNDLE.zip POLICY.json CARD.json OUT_PREFIX [TUNED.json]

POLICY.json is the competition API's current-scope document (activePackId, policy, weights):
  https://competition.yugos.ai/api/competition?scope=current
CARD.json is the active world card: https://upload.yugos.ai/world/cards/active
TUNED.json (optional) holds what your router was tuned on:
  {"cats": ["chat_qa", "math_code", "agentic"], "value_usd": [2.06, 1.98, 3.52],
   "weights": {"chat_qa": 0.4, "math_code": 0.35, "agentic": 0.25}}
Writes OUT_PREFIX.json and OUT_PREFIX.md; exit 0 = no blocker.

Blockers: a choice in models.json (or the fallback) that the card does not offer at that effort, has no prices
for, or whose limits review expires within a day; with TUNED.json, a category set that differs from the policy.
Warnings (with TUNED.json): per-answer values that moved more than 10%, or weights that moved more than 0.02,
from what the router was tuned on. Always: a Claude choice a reseller serves in a format other than Anthropic
Messages (no prompt caching, so agentic sessions cost far more).
"""
import datetime as dt, json, sys, zipfile

bundle, policy_path, card_path, out = sys.argv[1:5]
tuned = json.load(open(sys.argv[5])) if len(sys.argv) > 5 else None
zf = zipfile.ZipFile(bundle)
models = json.loads(zf.read("models.json"))
P = json.load(open(policy_path))
C = json.load(open(card_path))
card = C.get("card", C)
today = dt.date.today()
blockers, warnings, rows = [], [], []

# ---- declared choices against the card
prov = {p["provider_id"]: p for p in card["providers"]}
decl = list(models["required_models"]) + ([models["fallback_model"]] if models.get("fallback_model") else [])
seen = set()
for c in decl:
    key = (c["provider_id"], c["model_id"], c["effort"])
    if key in seen:
        continue
    seen.add(key)
    p = prov.get(c["provider_id"])
    m = next((x for x in (p or {}).get("models", []) if x["model_id"] == c["model_id"]), None)
    price = (p or {}).get("token_prices", {}).get(c["model_id"])
    lim = (p or {}).get("model_limits", {}).get(c["model_id"])
    valid = (lim or {}).get("valid_until")
    issues = []
    if p is None:
        issues.append("provider not on card")
    elif m is None:
        issues.append("model not offered")
    elif c["effort"] not in m.get("effort_levels", []):
        issues.append(f"effort {c['effort']!r} not in {m.get('effort_levels')}")
    if p is not None and m is not None:
        if not price:
            issues.append("no prices")
        if not lim:
            issues.append("no reviewed limits")
        elif valid and dt.date.fromisoformat(valid[:10]) <= today + dt.timedelta(days=1):
            issues.append(f"limits review expires {valid}")
    if issues:
        blockers.append(f"{c['provider_id']}/{c['model_id']}@{c['effort']}: " + "; ".join(issues))
    # Claude through a reseller is prompt-cached only via the Anthropic Messages format (dubm 11-23); gm moved its
    # Claude rows to OpenAI Chat Completions once (11-22, since reverted): agentic costs were tuned with caching
    fmt = ((p or {}).get("api_formats") or {}).get(c["model_id"])
    if "claude" in c["model_id"] and fmt not in (None, "anthropic"):
        warnings.append(f"{c['provider_id']}/{c['model_id']}: served as {fmt!r}, not Anthropic Messages: no prompt caching, "
                        "agentic cost far above what the router was tuned on (move it to provider anthropic)")
    rows.append(dict(choice=f"{c['provider_id']}/{c['model_id']}@{c['effort']}", ok=not issues, issues=issues,
                     in_usd_per_m=(price or {}).get("input_usd_per_million"), out_usd_per_m=(price or {}).get("output_usd_per_million"),
                     limits_valid_until=valid))

# ---- policy against what the router was tuned on (optional)
pol = P.get("policy") or {}
cats = pol.get("categories") or {}
w = P.get("weights") or {}
if tuned:
    if set(cats) != set(tuned["cats"]):
        blockers.append(f"categories changed: tuned on {tuned['cats']} vs policy {sorted(cats)}")
    for k, v in zip(tuned["cats"], tuned["value_usd"]):
        new = (cats.get(k) or {}).get("valueRegularUsd")
        if new and abs(new - v) / v > 0.10:
            warnings.append(f"value per answer {k}: tuned on ${v:.3f}, policy now ${new:.3f}: re-tune")
    for k, v in (tuned.get("weights") or {}).items():
        if k in w and abs(w[k] - v) > 0.02:
            warnings.append(f"category weight {k}: tuned on {v}, policy now {w[k]}")

summary = dict(checked_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), bundle=bundle,
               pack=P.get("activePackId"), policy_id=P.get("policyId"), phase=pol.get("phase"),
               card_sha256=C.get("sha256"), ok=not blockers, blockers=blockers, warnings=warnings, choices=rows,
               policy_categories={k: {x: c.get(x) for x in ("valueRegularUsd", "questions", "hardQuestions", "qualityFloor",
                                                             "privateQualityFloor", "timeLimitSeconds")} for k, c in cats.items()},
               weights=w, min_net_value=P.get("minNetValue"))
json.dump(summary, open(out + ".json", "w"), indent=1)
md = [f"# Preflight {summary['checked_at']}", f"- bundle: {bundle}", f"- pack: {summary['pack']} (phase {summary['phase']})",
      f"- card: {str(summary['card_sha256'])[:12]}", f"- **{'PASS' if summary['ok'] else 'BLOCKED'}**, {len(warnings)} warning(s)", ""]
md += [f"- BLOCKER: {b}" for b in blockers] + [f"- warning: {x}" for x in warnings]
md += ["", "| choice | ok | $/M in | $/M out | limits valid until |", "|---|---|---|---|---|"]
md += [f"| {r['choice']} | {'yes' if r['ok'] else 'NO: ' + '; '.join(r['issues'])} | {r['in_usd_per_m']} | {r['out_usd_per_m']} | {r['limits_valid_until']} |" for r in rows]
open(out + ".md", "w").write("\n".join(md) + "\n")
print(f"{summary['pack']}: {'PASS' if summary['ok'] else 'BLOCKED'} ({len(blockers)} blockers, {len(warnings)} warnings)")
for b in blockers + warnings:
    print("  " + b)
sys.exit(0 if summary["ok"] else 1)
