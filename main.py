"""Distributed-buying momentum bot for the pumpfun-replay/v2 paper sprint.

Idea, in one paragraph: most fresh pump.fun coins that reach a few SOL of
real reserve do so because one wallet (often the creator or a bundler)
bought almost everything, and those coins tend to be dumped into the next
buyer.  This bot only buys the opposite pattern, once, at the moment a coin
first crosses a real-reserve threshold: several distinct buyers, no single
buy dominating the buy volume, the creator neither dominating nor already
selling, and little sell volume so far.  It buys a small fixed stake
(capped by the harness order cap), then exits mechanically on take-profit,
stop-loss, a trailing stop after a good run, or a short time stop, because
in this market momentum either continues within minutes or it is over.

A second, smaller "filler" tier with looser filters only trades when the
pace of distinct coins traded is behind what the guardrail needs
(at least 20 distinct mints with a round trip of at least 0.01 SOL), so
the bot does not fail the minimum bar in a quiet window while still
risking only a minimal stake on lower-quality coins.

Deterministic: no clock, no randomness, no network, no external data.
Orders are decided purely from the hello/batch stream the harness sends.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- Tier A (quality) entry: evaluated once, at first reserve crossing ---
TIER_A_REAL_SOL = 4.5          # real quote reserve that must be crossed
TIER_A_MAX_AGE_SLOTS = 900     # crossing must happen while the coin is young
TIER_A_MIN_BUYERS = 4          # distinct buyer wallets so far
TIER_A_MAX_BUY_SHARE = 0.38    # largest single buy / total buy volume
TIER_A_MIN_BUY_SHARE = 0.10    # ...but some conviction-sized buy must exist
TIER_A_MAX_CREATOR_SHARE = 0.45
TIER_A_MAX_SELL_FRACTION = 0.25
TIER_A_STAKE = 60_000_000      # 0.06 SOL, further capped by the order cap
TIER_A_SLIPPAGE_BPS = 1_200    # refuse to chase a price that already ran

# --- Tier B (filler) entry: only when behind the distinct-mint pace ---
TIER_B_REAL_SOL = 2.5
TIER_B_MAX_AGE_SLOTS = 1_500
TIER_B_MIN_BUYERS = 3
TIER_B_MAX_BUY_SHARE = 0.55
TIER_B_MAX_CREATOR_SHARE = 0.60
TIER_B_STAKE = 20_000_000      # 0.02 SOL: guardrail insurance, kept small
TIER_B_SLIPPAGE_BPS = 1_000

MIN_STAKE = 10_000_000         # 0.01 SOL, the guardrail round-trip minimum

# --- Exits (return measured against average cost, fees included) ---
TAKE_PROFIT = 0.32
STOP_LOSS = -0.10
TRAIL_ARM = 0.18               # trailing stop arms after +18%
TRAIL_DROP = 0.12              # ...and exits 12% below the peak price
MAX_HOLD_SLOTS = 500           # time stop: momentum that stalls is sold
SELL_SLIPPAGE_BPS = 10_000     # exits must fill; a stuck position is worse

# Pace target for distinct mints: roughly 24 by slot 48_000 of the window.
PACE_TARGET_MINTS = 24
PACE_TARGET_SLOTS = 48_000


class Coin:
    """Per-mint flow statistics accumulated from the event stream."""

    __slots__ = (
        "created_slot", "creator", "buyers", "buy_lamports", "sell_lamports",
        "max_buy_lamports", "creator_buy_lamports", "creator_sold", "crossed",
    )

    def __init__(self, created_slot, creator):
        self.created_slot = created_slot
        self.creator = creator
        self.buyers = set()
        self.buy_lamports = 0
        self.sell_lamports = 0
        self.max_buy_lamports = 0
        self.creator_buy_lamports = 0
        self.creator_sold = False
        self.crossed = False  # reserve threshold already evaluated once


class Position:
    """Bot-side bookkeeping for a held position (entry slot and peak)."""

    __slots__ = ("first_seen_slot", "peak_price")

    def __init__(self, slot, price):
        self.first_seen_slot = slot
        self.peak_price = price


coins = {}
positions = {}
traded_mints = set()
first_slot = None


def curve_price(curve):
    """Spot price in lamports per token unit, or None if reserves are empty."""
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe_events(batch):
    """Fold this batch's events into the per-coin flow statistics."""
    for event in batch["events"]:
        mint = event["mint"]
        kind = event["event"]
        if kind == "CreateEvent":
            if mint not in coins:
                coins[mint] = Coin(event["slot"], event.get("creator"))
            continue
        coin = coins.get(mint)
        if coin is None:
            # First seen through a trade: age/creator are unknown, so the
            # age filter will treat it conservatively via created_slot=None.
            coin = Coin(None, event.get("creator"))
            coins[mint] = coin
        if kind != "TradeEvent":
            continue
        amount = int(event.get("quote_amount") or event.get("sol_amount") or 0)
        if event.get("is_buy"):
            coin.buyers.add(event.get("user"))
            coin.buy_lamports += amount
            coin.max_buy_lamports = max(coin.max_buy_lamports, amount)
            if coin.creator is not None and event.get("user") == coin.creator:
                coin.creator_buy_lamports += amount
        else:
            coin.sell_lamports += amount
            if coin.creator is not None and event.get("user") == coin.creator:
                coin.creator_sold = True


def entry_tier(coin, curve, slot, behind_pace):
    """Return (stake_cap, slippage_bps) if this crossing qualifies, else None.

    Evaluated exactly once per coin: the first batch in which the real
    reserve reaches the tier threshold.  Re-evaluating later, after more
    buying has already happened, systematically buys worse prices.
    """
    real_sol = curve.real_quote_reserves / SOL
    if coin.crossed or real_sol < TIER_B_REAL_SOL:
        return None
    if real_sol < TIER_A_REAL_SOL and not behind_pace:
        return None  # keep waiting; the tier A crossing may still come
    coin.crossed = True

    if coin.creator_sold or coin.buy_lamports <= 0:
        return None
    age = None if coin.created_slot is None else slot - coin.created_slot
    max_buy_share = coin.max_buy_lamports / coin.buy_lamports
    creator_share = coin.creator_buy_lamports / coin.buy_lamports
    total = coin.buy_lamports + coin.sell_lamports
    sell_fraction = coin.sell_lamports / total if total else 0.0

    if (
        real_sol >= TIER_A_REAL_SOL
        and age is not None and age <= TIER_A_MAX_AGE_SLOTS
        and len(coin.buyers) >= TIER_A_MIN_BUYERS
        and TIER_A_MIN_BUY_SHARE <= max_buy_share <= TIER_A_MAX_BUY_SHARE
        and creator_share <= TIER_A_MAX_CREATOR_SHARE
        and sell_fraction <= TIER_A_MAX_SELL_FRACTION
    ):
        return TIER_A_STAKE, TIER_A_SLIPPAGE_BPS

    if (
        behind_pace
        and (age is None or age <= TIER_B_MAX_AGE_SLOTS)
        and len(coin.buyers) >= TIER_B_MIN_BUYERS
        and max_buy_share <= TIER_B_MAX_BUY_SHARE
        and creator_share <= TIER_B_MAX_CREATOR_SHARE
    ):
        return TIER_B_STAKE, TIER_B_SLIPPAGE_BPS
    return None


def exit_orders(state, slot, pending_sells):
    """Mechanical exits for every held position."""
    orders = []
    for mint in sorted(state.positions):
        holding = state.positions[mint]
        curve = state.curves.get(mint)
        price = curve_price(curve)
        if price is None or curve.complete or mint in pending_sells:
            continue
        tracked = positions.get(mint)
        if tracked is None:
            tracked = Position(slot, price)
            positions[mint] = tracked
        tracked.peak_price = max(tracked.peak_price, price)
        avg_cost = holding.cost_lamports / holding.token_amount
        ret = price / avg_cost - 1.0 if avg_cost > 0 else 0.0
        trailing = ret >= TRAIL_ARM and price <= tracked.peak_price * (1.0 - TRAIL_DROP)
        if (
            ret >= TAKE_PROFIT
            or ret <= STOP_LOSS
            or trailing
            or slot - tracked.first_seen_slot >= MAX_HOLD_SLOTS
        ):
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
    # Forget bookkeeping for positions that are gone.
    for mint in list(positions):
        if mint not in state.positions:
            del positions[mint]
    return orders


def behind_pace(slot):
    """True when distinct-mint pace risks missing the 20-mint guardrail."""
    if first_slot is None:
        return False
    elapsed = max(0, slot - first_slot)
    desired = PACE_TARGET_MINTS * elapsed / PACE_TARGET_SLOTS
    return len(traded_mints) < desired


def on_batch(state, batch):
    global first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    observe_events(batch)

    pending_sells = {
        p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"
    }
    pending_buys = {
        p.order["mint"] for p in state.pending.values() if p.order["side"] == "buy"
    }
    orders = exit_orders(state, slot, pending_sells)

    caps = state.hello["caps"]
    max_orders = caps["max_orders_per_batch"]
    free_slots = caps["max_open_positions"] - state.committed_position_count()
    # A sell decided now frees its slot only after it fills, so do not
    # count it as available for a buy in the same batch.
    free_cash = state.free_cash_lamports()
    tx_fee = state.tx_fee_lamports()
    pace = behind_pace(slot)

    # Candidates in the order their events arrived this batch, de-duplicated.
    seen = set()
    for event in batch["events"]:
        mint = event["mint"]
        if mint in seen or mint in state.positions or mint in pending_buys:
            continue
        seen.add(mint)
        coin = coins.get(mint)
        curve = state.curves.get(mint)
        if coin is None or curve is None or curve.complete:
            continue
        verdict = entry_tier(coin, curve, slot, pace)
        if verdict is None:
            continue
        stake_cap, slippage_bps = verdict
        amount = min(stake_cap, state.max_buy_lamports(mint))
        if amount < MIN_STAKE:
            continue
        if len(orders) >= max_orders or free_slots <= 0:
            continue
        if free_cash < amount + tx_fee:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": amount,
            "max_slippage_bps": slippage_bps,
        })
        traded_mints.add(mint)
        free_cash -= amount + tx_fee
        free_slots -= 1
    return orders[:max_orders]


if __name__ == "__main__":
    makefun_bot.run(on_batch)
