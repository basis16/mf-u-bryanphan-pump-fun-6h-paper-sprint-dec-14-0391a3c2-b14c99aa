"""Synthetic sanity tests: python3 test_main.py (no harness, no network)."""

import main

MINT = "FdfDYUcHRar4ezebmC7dbYvFLjoFK7ceUy5WzHzvpump"
CREATOR = "E1CrPhVtP9A7XWyAZQacdG5LxZSENRDm2FVrmV3Ndz1Y"
BUYERS = [
    "11111111111111111111111111111111",
    "22222222222222222222222222222222",
    "33333333333333333333333333333333",
    "44444444444444444444444444444444",
    "55555555555555555555555555555555",
]


def hello():
    return {
        "type": "hello",
        "protocol": "agent-fun/replay/v2",
        "seed": "1",
        "capital": {"lamports": "10000000000"},
        "caps": {"max_open_positions": 5, "max_order_bps_of_real_reserve": 100,
                 "max_orders_per_batch": 16, "shorts": False, "leverage": False},
        "latency_slots": 2,
        "fees": {"base_fee_lamports": "5000", "priority_fee_lamports": "100000",
                 "protocol_bps_fallback": 95, "creator_bps_fallback": 30,
                 "failed_tx_bps": 200},
    }


def trade(user, sol, real_sol, slot=100, is_buy=True):
    return {
        "event": "TradeEvent", "mint": MINT, "slot": slot, "is_buy": is_buy,
        "user": user, "creator": CREATOR,
        "sol_amount": str(int(sol * 1e9)), "quote_amount": str(int(sol * 1e9)),
        "virtual_quote_reserves": str(int((30 + real_sol) * 1e9)),
        "virtual_token_reserves": "1000000000000000",
        "real_quote_reserves": str(int(real_sol * 1e9)),
        "real_token_reserves": "700000000000000",
    }


def batch(seq, slot, events, positions=None, cash="10000000000"):
    return {"type": "batch", "seq": seq, "slot": slot, "events": events,
            "marks": [], "fills": [],
            "account": {"cash_lamports": cash, "positions": positions or []}}


def reset():
    main.coins.clear(); main.positions.clear(); main.traded_mints.clear()
    main.first_slot = None


def test_distributed_buying_enters():
    reset()
    state = main.makefun_bot.BotState(hello())
    events = [{"event": "CreateEvent", "mint": MINT, "slot": 90,
               "creator": CREATOR, "virtual_quote_reserves": "30000000000",
               "virtual_token_reserves": "1073000000000000",
               "real_token_reserves": "793100000000000"}]
    # Five buyers, none dominant, reserve crosses 4.5 SOL.
    for i, user in enumerate(BUYERS):
        events.append(trade(user, 1.0, 1.0 * (i + 1)))
    b = batch(0, 100, events)
    state.apply_batch(b)
    orders = main.on_batch(state, b)
    assert len(orders) == 1 and orders[0]["side"] == "buy", orders
    assert orders[0]["quote_lamports"] == 50_000_000, orders  # 1% cap of 5 SOL
    assert orders[0]["max_slippage_bps"] == main.TIER_A_SLIPPAGE_BPS


def test_single_dominant_buyer_skipped():
    reset()
    state = main.makefun_bot.BotState(hello())
    events = [{"event": "CreateEvent", "mint": MINT, "slot": 90,
               "creator": CREATOR, "virtual_quote_reserves": "30000000000",
               "virtual_token_reserves": "1073000000000000",
               "real_token_reserves": "793100000000000"},
              trade(CREATOR, 5.0, 5.0)]
    b = batch(0, 100, events)
    state.apply_batch(b)
    assert main.on_batch(state, b) == []


def test_take_profit_and_stop_loss_exit():
    for real_sol, label in [(60.0, "tp"), (20.0, "sl")]:
        reset()
        state = main.makefun_bot.BotState(hello())
        # Position: 1e12 token units costing 0.05 SOL -> avg cost 5e-5 lamports/unit
        # Spot price at real=30: 60e9/1e15 = 6e-5 (+20%); use reserves to move it.
        pos = [{"mint": MINT, "token_amount": "1000000000000",
                "cost_lamports": "50000000"}]
        ev = trade(BUYERS[0], 0.1, real_sol, slot=200)
        # virtual quote = 30+real; price = (30+real)e9/1e15; avg cost 5e-5
        # real=60 -> 9e-5 (+80%, TP); real=20 -> 5e-5 (0%)... adjust below.
        if label == "sl":
            ev["virtual_quote_reserves"] = str(int(40e9))  # 4e-5, -20%
        b = batch(0, 200, [ev], positions=pos)
        state.apply_batch(b)
        orders = main.on_batch(state, b)
        assert len(orders) == 1 and orders[0]["side"] == "sell", (label, orders)
        assert orders[0]["token_amount"] == 1_000_000_000_000


def test_time_stop_exit():
    reset()
    state = main.makefun_bot.BotState(hello())
    pos = [{"mint": MINT, "token_amount": "1000000000000",
            "cost_lamports": "60000000"}]  # avg cost = spot at real 30
    b1 = batch(0, 200, [trade(BUYERS[0], 0.1, 30.0, slot=200)], positions=pos)
    state.apply_batch(b1)
    assert main.on_batch(state, b1) == []
    b2 = batch(1, 200 + main.MAX_HOLD_SLOTS,
               [trade(BUYERS[0], 0.1, 30.0, slot=200 + main.MAX_HOLD_SLOTS)],
               positions=pos)
    state.apply_batch(b2)
    orders = main.on_batch(state, b2)
    assert len(orders) == 1 and orders[0]["side"] == "sell", orders


if __name__ == "__main__":
    test_distributed_buying_enters()
    test_single_dominant_buyer_skipped()
    test_take_profit_and_stop_loss_exit()
    test_time_stop_exit()
    print("all tests passed")
