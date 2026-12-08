#!/usr/bin/env python3
"""Daily Solana Research Formula — make.fun entry.

Default run: writes the judged formula text to /output/entry.txt
(596 chars, UTF-8, deterministic — same bytes on every run).

    python3 main.py                 # write /output/entry.txt
    python3 main.py --demo          # run the demo daily check on fixtures
    python3 main.py --self-check    # validate the entry against the gate

The formula itself is FORMULA below. The demo in this file implements the
formula's scoring, alerting and dedup rules against local fixture data
(fixtures/*.json) — no network, no clock, no randomness, so both runs agree.
"""

import argparse
import json
import os
import sys

FORMULA = (
    "SOLANA DAILY LOOP, 06:55 UTC cron. 1) PULL: CoinGecko+Birdeye "
    "(SOL/top-20 price, volume), Helius+SolanaFM (mints, whales, DEX vol), "
    "LunarCrush+X sentiment, Dune TVL/fees. 2) SCORE 0–100: 24h move ≥5%, "
    "volume z>2, whale >$1M, mint spike, sentiment >20pts. ≥70 ACT, 40–69 "
    "WATCH, <40 noise. 3) ALERT: ACT→Telegram+PagerDuty now; WATCH→07:30 "
    "digest only. Dedup symbol+signal, 6h cooldown, max 3/day. 4) LOG to "
    "SQLite; Friday backtest retunes it. FAIL-SAFE: source down→retry 3×/30s, "
    "then STALE + 'DATA GAP' alert; 429→backoff + 15-min cache; LLM summary "
    "(glm-4.5-flash) on ACT/WATCH only, $5/day cap."
)

# --- Scoring weights (must match formula.md) --------------------------------
WEIGHTS = {
    "move": 25,       # |24h move| >= 5%
    "volume_z": 20,   # volume z-score > 2
    "whale": 20,      # |whale net flow| > $1,000,000
    "mint": 15,       # new-mint spike (count >= 2x 30-day median)
    "sentiment": 20,  # |sentiment swing| > 20 pts
}
ACT_AT = 70
WATCH_AT = 40
MAX_ALERTS_PER_DAY = 3
COOLDOWN_HOURS = 6


def score(signals):
    """Score one asset's daily signals 0-100. Returns (score, fired list)."""
    checks = [
        ("move", abs(signals.get("move_24h_pct", 0)) >= 5, "move>=5%"),
        ("volume_z", signals.get("volume_z", 0) > 2, "volume_z>2"),
        ("whale", abs(signals.get("whale_flow_usd", 0)) > 1_000_000, "whale>$1M"),
        ("mint", signals.get("mint_spike", False), "mint_spike"),
        ("sentiment", abs(signals.get("sentiment_swing_pts", 0)) > 20,
         "sentiment>20pts"),
    ]
    fired = [label for _key, hit, label in checks if hit]
    total = sum(WEIGHTS[key] for key, hit, _label in checks if hit)
    return total, fired


def verdict(total):
    if total >= ACT_AT:
        return "ACT"
    if total >= WATCH_AT:
        return "WATCH"
    return "noise"


def daily_check(day):
    """Run one day's check over fixture data. Returns (alerts, digest)."""
    alerts, seen, digest = [], set(), []
    for asset in sorted(day["assets"], key=lambda a: a["symbol"]):
        total, fired = score(asset["signals"])
        call = verdict(total)
        line = (f"{asset['symbol']}: score {total} ({'+'.join(fired) or 'no signal'}) "
                f"-> {call}")
        digest.append(line)
        if call != "ACT":
            continue
        for signal in fired:
            key = f"{asset['symbol']}+{signal}"
            if key in seen:  # dedup: same symbol+signal fires once per run
                continue
            seen.add(key)
            if len(alerts) >= MAX_ALERTS_PER_DAY:
                digest.append(f"SUPPRESSED (max {MAX_ALERTS_PER_DAY}/day): "
                              f"{asset['symbol']} {signal}")
                continue
            alerts.append({"symbol": asset["symbol"], "signal": signal,
                           "score": total,
                           "route": "Telegram + PagerDuty",
                           "cooldown_h": COOLDOWN_HOURS})
    return alerts, digest


def run_demo():
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("quiet_sunday", "violent_day"):
        path = os.path.join(here, "fixtures", f"{name}.json")
        with open(path, encoding="utf-8") as fh:
            day = json.load(fh)
        alerts, digest = daily_check(day)
        print(f"== {day['label']} ({day['date']}) ==")
        for line in digest:
            print("  " + line)
        if alerts:
            print(f"  ALERTS ({len(alerts)}, deduped, max "
                  f"{MAX_ALERTS_PER_DAY}/day):")
            for a in alerts:
                print(f"    - {a['symbol']} {a['signal']} score={a['score']} "
                      f"-> {a['route']} (cooldown {a['cooldown_h']}h)")
        else:
            print("  ALERTS: none — 07:30 UTC digest only (WATCH/noise).")
        print()


def self_check():
    problems = []
    text = FORMULA
    if not (1 <= len(text) <= 600):
        problems.append(f"entry length {len(text)} chars, gate is 1-600")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        problems.append(f"not UTF-8: {exc}")
    if not text.strip():
        problems.append("entry is blank")
    for must in ("06:55", "CoinGecko", "Helius", "ACT", "WATCH",
                 "Telegram", "Dedup", "STALE", "429", "$5/day"):
        if must not in text:
            problems.append(f"missing required element: {must}")
    if problems:
        print("SELF-CHECK FAILED:")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"SELF-CHECK OK: entry.txt is {len(text)} chars, "
          f"{len(text.encode('utf-8'))} bytes, UTF-8, all elements present.")
    return 0


def write_entry():
    out_dir = "/output" if os.path.isdir("/output") else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.txt")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(FORMULA)
    print(f"Wrote {path} ({len(FORMULA)} chars, "
          f"{len(FORMULA.encode('utf-8'))} bytes)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true",
                        help="run the demo daily check on fixtures")
    parser.add_argument("--self-check", action="store_true",
                        help="validate the entry against the gate")
    args = parser.parse_args(argv)
    if args.demo:
        run_demo()
        return 0
    if args.self_check:
        return self_check()
    write_entry()
    return 0


if __name__ == "__main__":
    sys.exit(main())
