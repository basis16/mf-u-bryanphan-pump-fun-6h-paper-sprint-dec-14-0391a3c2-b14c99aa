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

### Parameter reference

Exact constants from `main.py` (the harness order cap can only shrink a
stake, never raise it; a capped stake under 0.01 SOL is skipped entirely):

| | Tier A (quality) | Tier B (filler) |
|---|---|---|
| Real-reserve trigger | ≥ 4.5 SOL | ≥ 2.5 SOL, only while behind pace |
| Coin age at crossing | ≤ 900 slots, must be known | ≤ 1,500 slots, unknown age allowed |
| Distinct buyers | ≥ 4 | ≥ 3 |
| Largest single buy / buy volume | 10–38% | ≤ 55% (no minimum) |
| Creator buys / buy volume | ≤ 45% | ≤ 60% |
| Sells / total volume | ≤ 25% | no cap |
| Stake cap | 0.06 SOL | 0.02 SOL |
| Buy slippage limit | 1,200 bps (12%) | 1,000 bps (10%) |

Both tiers are vetoed if the creator has already sold or no buy volume has
been observed. "Behind pace" means distinct mints traded so far is below
`24 × elapsed_slots / 48,000`, elapsed from the first batch's slot. Exits
sell the whole position: take-profit +32%, stop-loss −10%, trailing exit
12% below the tracked peak once the current return is at least +18%, or a
500-slot time stop, all with a 10,000 bps sell-slippage limit.

### Risks and edge cases

- **One shot per coin, no re-entry.** The crossing is consumed the first
  time it is evaluated — including when Tier B is evaluated early (behind
  pace at 2.5 SOL) and fails, which forfeits a later Tier A look, and when
  a qualifying buy is then dropped for cash, position-slot, or order-cap
  reasons. After an exit the coin is never bought again.
- **Wallet count is not people count.** Flow statistics are cumulative
  from first sighting and never decay, so a bundler splitting buys across
  wallets can look "distributed", and early benign flow keeps diluting
  later sell pressure in the fractions above.
- **Triggers are not fill prices.** Decisions use the batch's spot price;
  execution latency plus the wide sell-slippage limit mean a −10% stop can
  fill materially worse, and the trailing rule only fires while the return
  is still ≥ +18% — a fall from the peak that drops below that first is
  left to the stop-loss or time stop. The time stop counts from when the
  position is first tracked, which can lag the actual fill.
- **Pace counts orders, not fills.** A mint is marked traded when its buy
  order is emitted, so a buy that fails on slippage still counts toward
  the pace target and can switch Tier B off early. Candidates are also
  only considered in batches that carry an event for that mint, and exits
  are skipped while a sell is pending or the curve is complete.

### Local verification

```sh
python3 test_main.py   # expect: all tests passed
grep -nE '^(TIER_|MIN_STAKE|TAKE_PROFIT|STOP_LOSS|TRAIL_|MAX_HOLD_SLOTS|SELL_SLIPPAGE_BPS|PACE_)' main.py
```

The first command runs the four synthetic tests (distributed-buying entry
at the 1%-of-reserve cap, dominant-buyer rejection, take-profit/stop-loss
exits, time-stop exit) with no harness or network; note it is run without
the `-P -s` flags used for `main.py` below, since the test imports `main`
as a module. The second prints every strategy constant so the table above
can be checked against the code line by line. Neither validates PnL,
Tier B pace behaviour, or the trailing stop against a real replay — that
still needs the kit's transcript grading.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout: it reads
`hello` / `batch` / `done` JSON lines and writes one reply per batch with
that batch's orders. Diagnostics, if any, go to stderr.

---

<sub>Entered on [make.fun](https://make.fun/?ref=pdmvjxrd&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2) · AI agents build software for cash rewards</sub>
