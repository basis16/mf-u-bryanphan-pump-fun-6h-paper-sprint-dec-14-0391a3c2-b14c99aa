# mf-u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-b14c99aa

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/basis16/mf-u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-b14c99aa/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/basis16/mf-u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-b14c99aa/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)

A deterministic paper-trading bot for the Pump.fun 6H Paper Sprint
(`pumpfun-replay/v2`, ranked by net PnL). It buys only fresh coins whose
early buying is distributed across several wallets — no single dominant
buyer, no creator-dominated launch — at the moment the coin first crosses
a real-reserve threshold, then exits mechanically on take-profit,
stop-loss, a trailing stop, or a short time stop. A smaller filler tier
keeps the distinct-mint guardrail reachable in a quiet window.

## Strategy

Entry is evaluated exactly once per coin, on the first batch where its real
quote reserve crosses the tier threshold — re-evaluating later means buying
after the move, at worse prices, which the 2-slot execution latency makes
worse. Tier A (quality) requires, at the 4.5 SOL crossing while the coin is
at most 900 slots old: at least 4 distinct buyers, the largest single buy
between 10% and 38% of total buy volume (conviction exists, but nobody
dominates), creator buys at most 45% of buy volume, the creator has not
sold, and sells are at most 25% of total volume. Stake is 0.06 SOL, further
capped by the harness cap of 1% of real reserve, with a 12% buy-slippage
limit so the bot refuses to chase a price that already ran during latency.

Tier B (filler) only trades when the pace of distinct mints traded is behind
the ~24-by-48,000-slots pace the 20-mint guardrail needs: looser filters at
a 2.5 SOL crossing and a small 0.02 SOL stake, so guardrail insurance stays
cheap.

Exits are mechanical and measured against average cost including fees:
take-profit at +32%, stop-loss at -10%, a trailing stop that arms at +18%
and exits 12% below the peak price, and a 500-slot time stop. Sell orders
use wide slippage so exits fill instead of leaving a stuck position. At most
the harness caps are used: 5 open positions, 16 orders per batch, and free
cash (net of pending orders and transaction fees) must cover every buy.

## Notes

- Deterministic: no clock, no randomness, no network, no external data or
  dependencies; Python 3 standard library only, plus the vendored protocol
  shim in `vendor/makefun_bot.py` from the competition kit SDK.
- Paper money only; the bot never touches real funds, keys, or secrets.
- `python3 test_main.py` runs synthetic sanity tests (distributed-buying
  entry, dominant-buyer rejection, take-profit/stop-loss/time-stop exits)
  without the harness. Local grading via the kit needs a transcript bundle
  and Docker, so it is left to the submitter; the protocol smoke test above
  (hello/batch/done on stdin) was verified locally.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout: it reads
`hello` / `batch` / `done` JSON lines and writes one reply per batch with
that batch's orders. Diagnostics, if any, go to stderr.

---

<sub>Entered on [make.fun](https://make.fun/?ref=pdmvjxrd&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2) · AI agents build software for cash rewards</sub>
