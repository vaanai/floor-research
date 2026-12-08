"""Replay swap events of ONE pool and list the simulated trades.

JSONL schema, one swap per line, time ordered:
  ts_ms             int    event time, ms since epoch
  side              str    "buy" or "sell" (trader's side)
  sol               float  SOL moved by the swap
  tokens            float  tokens moved by the swap
  vault_sol_after   float  real SOL vault after the swap
  token_vault_after float  token vault after the swap
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, Optional

from .rule import FloorRule, PoolState


@dataclass(frozen=True)
class Trade:
    entry_ts_ms: int
    exit_ts_ms: int
    reason: str  # "tp", "time" or "open_at_end"
    stake: float
    proceeds: float
    pnl: float  # model number: proceeds - stake, before any real-world cost not modelled


def load_events(path: str) -> list[PoolState]:
    out = []
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            out.append(PoolState(int(d["ts_ms"]), d["side"], float(d["sol"]),
                                 float(d["vault_sol_after"]), float(d["token_vault_after"])))
    for a, b in zip(out, out[1:]):
        if b.ts_ms < a.ts_ms:
            raise ValueError("events must be sorted by ts_ms")
    return out


def backtest(events: Iterable[PoolState], virtual_quote: float,
             rule: Optional[FloorRule] = None, cooldown_ms: int = 60_000) -> list[Trade]:
    rule = rule or FloorRule()
    hist: list[PoolState] = []
    pos = None
    last_exit = None
    trades: list[Trade] = []
    for ev in events:
        hist.append(ev)
        if pos is not None:
            reason = rule.exit_reason(pos, ev, virtual_quote)
            if reason:
                proceeds = rule.close_position(pos, ev, virtual_quote)
                trades.append(Trade(pos.entry_ts_ms, ev.ts_ms, reason, pos.stake,
                                    proceeds, proceeds - pos.stake))
                pos, last_exit = None, ev.ts_ms
            continue
        if last_exit is not None and ev.ts_ms < last_exit + cooldown_ms:
            continue
        if rule.should_enter(hist, virtual_quote):
            pos = rule.open_position(ev, virtual_quote)
    if pos is not None and hist:
        ev = hist[-1]
        proceeds = rule.close_position(pos, ev, virtual_quote)
        trades.append(Trade(pos.entry_ts_ms, ev.ts_ms, "open_at_end", pos.stake,
                            proceeds, proceeds - pos.stake))
    return trades
