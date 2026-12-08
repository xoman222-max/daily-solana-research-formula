# The Daily Solana Research Formula — full version

The judged entry is the 596-character formula that `main.py` writes to
`/output/entry.txt`. This file is the same formula expanded: every named
source, every threshold, and every edge case, so a quant desk could build it
without guesswork.

## 0. Schedule

| Run | When (UTC) | What |
| --- | --- | --- |
| Daily loop | 06:55, every day incl. weekends | Full pull → score → alert |
| Digest | 07:30 | WATCH + noise summary, one message |
| Backtest | Friday 07:00 | Retune thresholds on the last 90 days |
| Health check | Every 15 min | Source liveness only, no alerts |

Cron: GitHub Actions `schedule: '55 6 * * *'`. One runner, one run at a time
(`concurrency: solana-daily`, cancel-in-progress false). A run that is still
going at 07:30 does not block the digest; the digest reports what it has.

## 1. PULL — what it reads, in order

Order matters: cheap, high-signal sources first; a failure early must not
block the later ones (each step is independent, results cached to SQLite).

| # | Source | Tool | What it contributes |
|---|--------|------|---------------------|
| 1 | Price + volume, SOL + top-20 SPL | CoinGecko API, Birdeye API | 24h move %, 24h volume, volume z-score vs 30-day mean |
| 2 | On-chain activity | Helius RPC (`getSignaturesForAddress`, DAS API), SolanaFM | New mints, whale-wallet flows, DEX volume, top-holder change |
| 3 | Sentiment | LunarCrush API, X API v2 filtered stream | Sentiment score swing (pts), mention-volume spike |
| 4 | Chain health | Dune dashboards (Solana TVL, fees, active addresses) | TVL, daily fees, active-address trend |
| 5 | Model output | OpenRouter `z-ai/glm-4.5-flash` | One-paragraph summary, ONLY for ACT/WATCH assets |

Whale wallet list: a fixed, versioned watchlist in `wallets.json`
(top 100 holders of SOL + top-20 SPL by Helius DAS, refreshed monthly).
New-mint spike = daily new-mint count ≥ 2× the 30-day median.

## 2. SCORE — signal vs noise

Each asset gets 0–100 from five binary signals (weights in `main.py`):

| Signal | Threshold | Points |
|--------|-----------|--------|
| 24h price move | \|move\| ≥ 5% | 25 |
| Volume z-score | z > 2 vs 30-day mean | 20 |
| Whale net flow | \|flow\| > $1,000,000 / 24h | 20 |
| New-mint spike | count ≥ 2× 30-day median | 15 |
| Sentiment swing | \|swing\| > 20 pts / 24h | 20 |

- **≥ 70 → ACT.** Something worth acting on: at least three independent
  signals, or a move + volume + whale combination.
- **40–69 → WATCH.** One or two signals: goes in the 07:30 digest, no alert.
- **< 40 → noise.** Logged, never alerted. A quiet Sunday scores 0 nearly
  everywhere and the loop still completes in under 2 minutes.

No single signal can reach ACT alone (max single weight is 25). That is the
whole noise filter: an alert needs corroboration across price, flow and
crowd, not one screaming chart.

## 3. ALERT — raise, route, don't repeat

- **ACT → now.** Telegram bot message + PagerDuty incident, with symbol,
  score, fired signals, and the three numbers that mattered (move %, whale
  flow $, volume z). PagerDuty only for score ≥ 85 or a second ACT on the
  same symbol within 24h; everything else is Telegram-only.
- **WATCH → 07:30 UTC digest only.** One Telegram message listing every
  WATCH asset, never a push per asset.
- **Dedup key: `symbol + signal`.** The same signal on the same symbol fires
  once per run; a re-fire inside the 6-hour cooldown is dropped silently and
  counted in the log.
- **Caps: max 3 alerts/day, 6h cooldown per key.** The 4th alert is
  suppressed and named in the digest (`SUPPRESSED (max 3/day)`), never lost
  silently.
- **Escalation:** an asset that is ACT two days running gets one extra line
  in the digest ("2nd day running") and its threshold is NOT lowered — the
  formula never chases its own alerts.

## 4. LOG — everything is recorded

Every signal, score, verdict, alert, suppression and source failure goes to
SQLite (`research.db`, one row per asset-day, one row per alert). The Friday
backtest replays the last 90 days, counts how many ACT alerts were followed
by a ≥5% move in the next 24h (hit rate), and retunes only the two cheapest
knobs — the ACT line (70) and the whale threshold ($1M) — by ±5 / ±$100k,
never more, and never on fewer than 20 ACT samples. Thresholds are committed
to git when they change, so a change is reviewable.

## 5. FAIL-SAFE — survive a quiet Sunday and a violent one

| Failure | Response |
|---------|----------|
| A source is down / times out | Retry 3×, 30s backoff, then mark its signals STALE, score on what remains, and send one `DATA GAP` alert naming the source |
| HTTP 429 | Exponential backoff (30s → 60s → 120s) + serve the 15-min cache; never hammer a rate-limited API |
| Missing field in a response | Treat as signal absent (0 points), log `missing:<field>`, never crash the run |
| LLM call fails or costs spike | Skip the summary, alert with raw numbers; hard cap $5/day on OpenRouter, enforced in code before the call |
| Run crashes mid-way | Next run resumes from SQLite; partial results are never re-alerted (dedup keys persist) |
| All sources down | One `DATA GAP` alert, digest says "no data", exit code 0 — a failed loop must be loud, not silent, and must not page at 3 a.m. for nothing |

Cost: APIs on free tiers (CoinGecko free, Helius free tier, Dune free) +
LLM only on ACT/WATCH ≈ $0.02–$0.10/day. The loop is boring on purpose:
the same steps, the same thresholds, every day, whether the market is dead
or on fire.

## 6. Worked examples

`python3 main.py --demo` runs both fixtures; output is in
`examples/demo-output.txt`.

- **Quiet Sunday (2026-12-06):** SOL/JUP/BONK score 0 (noise); PYTH scores
  40 (volume z 2.3 + sentiment +21) → WATCH, digest only, zero alerts.
- **Violent day (2026-12-07):** SOL −8.2%, volume z 3.1, whale −$2.4M,
  mint spike, sentiment −27 → score 100 → ACT; 5 signals fire but the
  3/day cap lets 3 alerts through and names the 2 suppressed. BONK scores
  45 → WATCH. JUP scores 0 → noise.
