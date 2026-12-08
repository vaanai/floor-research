# floor-research

A small, dependency-free Python tool for studying one rule on PumpSwap pools of
pump.fun graduates: buy after a sell drains the pool's real SOL, lean on the
pool's virtual quote reserve as a price floor, and exit on a take-profit or a
time stop. It is a research and replay tool only. It contains no trading,
signing, or network code.

## The idea

Pools created by pump.fun graduation price trades on effective reserves:

    eff_quote = real_quote_vault + virtual_quote      (virtual_quote ~ 17.5-17.7 SOL)
    spot      = eff_quote / token_vault

The virtual part is never withdrawable, so sellers can only remove the real
SOL. When the real vault is nearly empty, spot cannot fall below
`virtual_quote / token_vault`: the pool is close to its floor, and further
selling moves the price very little in SOL terms, while any buying adds real
SOL and moves it up. The rule looks for pools that sit at that floor after a
sharp drop.

## The rule (defaults)

Entry, evaluated right after a swap, when all hold:

- virtual quote reserve within [17.5, 17.7] SOL
- the swap is a sell and the real SOL vault after it is <= 0.5 SOL
- spot is below 0.80 x the spot 6 hours earlier
- pool alive: the previous swap was less than 6 hours ago
- at least 1 SOL traded in the last 24 hours

The position is a fixed 0.25 SOL buy at the post-swap state. Its mark is the
spot right after our own buy. Exit on the first event where either holds:

- take profit: spot, computed with our position kept in the pool, >= 1.5 x mark
- time stop: 24 hours after entry

Every threshold is a constructor parameter of `FloorRule`.

## Run a backtest

Prepare one JSONL file per pool, time ordered, one swap per line:

    {"ts_ms": 1700000000000, "side": "sell", "sol": 0.4, "tokens": 1200.0,
     "vault_sol_after": 0.3, "token_vault_after": 5000.0}

Then:

    pip install -e .[test]
    python - <<'PY'
    from floor_research import backtest, load_events, FloorRule
    events = load_events("pool.jsonl")
    for t in backtest(events, virtual_quote=17.6, rule=FloorRule()):
        print(t)
    PY
    python -m pytest -q

`virtual_quote` is a parameter because the event schema does not carry it;
supply the value for your pool. Tests use synthetic data only.

## Limitations

- Fees: one flat fee fraction (`fee`, default 1.25%) is applied to our buy and
  sell; real fee tiers, protocol/creator fees and network costs differ and
  are not modelled.
- Latency: entry and exit are assumed to fill at the state of the triggering
  event. Real fills land later, against a different pool state.
- Competition: other bots act on the same signals; fills are not guaranteed
  and your own size is only modelled via the pool formula.
- Selection: one pool at a time, no age filter, no universe selection. A
  positive replay on a single sample says little; use out-of-sample data.
- No live trading code, wallets, keys or RPC access is included, and none is
  planned here.
- Not financial advice.

## License

MIT
