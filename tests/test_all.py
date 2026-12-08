import json
import math

from floor_research import (FloorRule, Pool, PoolState, backtest, load_events,
                            quote_buy, quote_sell, spot_price)

H = 3_600_000
V = 17.6


def S(t, side, sol, vault, tv):
    return PoolState(t, side, sol, vault, tv)


def test_spot_and_buy_moves_price_up():
    p = Pool(1.0, 1000.0, V)
    assert math.isclose(spot_price(p), (1.0 + V) / 1000.0)
    tok, p2 = quote_buy(p, 0.5)
    assert 0 < tok < 1000 and p2.spot > p.spot


def test_sell_capped_by_real_vault():
    p = Pool(0.1, 10.0, V)
    out, p2 = quote_sell(p, 1e9)
    assert out <= 0.1 and p2.real_quote >= 0


def test_floor_price_bounded_below():
    # even a huge sell cannot push spot below V / (token supply after the dump)
    p = Pool(0.5, 100.0, V)
    out, p2 = quote_sell(p, 1e6)
    assert p2.real_quote >= 0 and p2.eff_quote >= V


def _signal_history():
    return [
        S(0, "buy", 2.0, 5.0, 100.0),            # spot 0.2260
        S(5 * H, "buy", 0.1, 5.1, 99.0),
        S(10 * H, "sell", 1.0, 0.4, 400.0),      # spot 0.045 << 0.8x
    ]


def test_entry_true():
    assert FloorRule().should_enter(_signal_history(), V)


def test_entry_requires_band_sell_vault_ratio_alive():
    r = FloorRule()
    h = _signal_history()
    assert not r.should_enter(h, 10.0)  # outside virtual band
    assert not r.should_enter(h[:2] + [S(10 * H, "buy", 1.0, 0.4, 400.0)], V)
    assert not r.should_enter(h[:2] + [S(10 * H, "sell", 1.0, 0.9, 400.0)], V)
    assert not r.should_enter(h[:2] + [S(10 * H, "sell", 1.0, 0.5, 100.0)], V)  # ratio ~0.80
    stale = [h[0], S(1 * H, "buy", 2.0, 5.0, 100.0), S(8 * H, "sell", 1.0, 0.4, 400.0)]
    assert not r.should_enter(stale, V)  # previous print 7 h ago: not alive
    assert not r.should_enter(h[1:], V)  # no price 6 h back


def test_entry_min_volume():
    assert not FloorRule(min_volume_24h=100.0).should_enter(_signal_history(), V)


def test_exit_tp_and_time():
    r = FloorRule()
    st = S(10 * H, "sell", 1.0, 0.4, 400.0)
    pos = r.open_position(st, V)
    assert pos.tokens > 0 and pos.mark > r.spot(st, V)
    assert r.exit_reason(pos, S(11 * H, "sell", 0.1, 0.35, 400.0), V) is None
    assert r.exit_reason(pos, S(11 * H, "buy", 50.0, 50.0, 150.0), V) == "tp"
    assert r.exit_reason(pos, S(10 * H + 24 * H, "sell", 0.1, 0.4, 400.0), V) == "time"
    assert FloorRule(hold_ms=H).exit_reason(pos, S(11 * H, "sell", 0.1, 0.4, 400.0), V) == "time"


def test_backtest_tp_and_jsonl(tmp_path):
    ev = _signal_history() + [S(11 * H, "buy", 50.0, 50.0, 150.0)]
    rows = [dict(ts_ms=e.ts_ms, side=e.side, sol=e.sol, tokens=1.0,
                 vault_sol_after=e.vault_sol, token_vault_after=e.token_vault) for e in ev]
    f = tmp_path / "e.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    trades = backtest(load_events(str(f)), V)
    assert len(trades) == 1 and trades[0].reason == "tp"
    assert math.isclose(trades[0].pnl, trades[0].proceeds - trades[0].stake)


def test_backtest_time_stop_and_open_at_end():
    ev = _signal_history() + [S(10 * H + 25 * H, "sell", 0.1, 0.4, 400.0)]
    t = backtest(ev, V)
    assert [x.reason for x in t] == ["time"]
    t2 = backtest(_signal_history(), V)
    assert [x.reason for x in t2] == ["open_at_end"]


def test_unsorted_rejected(tmp_path):
    f = tmp_path / "e.jsonl"
    f.write_text('{"ts_ms":5,"side":"buy","sol":1,"tokens":1,"vault_sol_after":1,"token_vault_after":1}\n'
                 '{"ts_ms":1,"side":"buy","sol":1,"tokens":1,"vault_sol_after":1,"token_vault_after":1}\n')
    try:
        load_events(str(f))
    except ValueError:
        return
    raise AssertionError
