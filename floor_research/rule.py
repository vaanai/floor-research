"""Entry and exit checks of the floor rule. All thresholds are parameters."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import Sequence

from .pool import DEFAULT_FEE, Pool, quote_sell

HOUR_MS = 3_600_000


@dataclass(frozen=True)
class PoolState:
    """State of one pool right after one swap event."""
    ts_ms: int
    side: str  # "buy" or "sell" (from the trader's point of view)
    sol: float  # SOL moved by the swap
    vault_sol: float  # real SOL vault after the swap
    token_vault: float  # token vault after the swap


@dataclass(frozen=True)
class Position:
    entry_ts_ms: int
    stake: float
    tokens: float
    mark: float  # post-buy spot with the position kept


class FloorRule:
    def __init__(
        self,
        v_lo: float = 17.5,
        v_hi: float = 17.7,
        vault_max: float = 0.5,
        ratio_max: float = 0.80,
        lookback_ms: int = 6 * HOUR_MS,
        alive_ms: int = 6 * HOUR_MS,
        min_volume_24h: float = 1.0,
        tp_multiple: float = 1.5,
        hold_ms: int = 24 * HOUR_MS,
        stake: float = 0.25,
        fee: float = DEFAULT_FEE,
    ) -> None:
        self.v_lo, self.v_hi = v_lo, v_hi
        self.vault_max = vault_max
        self.ratio_max = ratio_max
        self.lookback_ms = lookback_ms
        self.alive_ms = alive_ms
        self.min_volume_24h = min_volume_24h
        self.tp_multiple = tp_multiple
        self.hold_ms = hold_ms
        self.stake = stake
        self.fee = fee

    @staticmethod
    def spot(state: PoolState, virtual_quote: float) -> float:
        if state.token_vault <= 0:
            return float("nan")
        return (state.vault_sol + virtual_quote) / state.token_vault

    def should_enter(self, history: Sequence[PoolState], virtual_quote: float) -> bool:
        """history is ordered by time; the last element is the current event."""
        if len(history) < 2 or not self.v_lo <= virtual_quote <= self.v_hi:
            return False
        cur, prev = history[-1], history[-2]
        if cur.side != "sell" or cur.vault_sol > self.vault_max:
            return False
        if cur.ts_ms - prev.ts_ms > self.alive_ms:  # pool went quiet: not alive
            return False
        day_start = cur.ts_ms - 24 * HOUR_MS
        vol = sum(s.sol for s in history if s.ts_ms > day_start)
        if vol < self.min_volume_24h:
            return False
        ts = [s.ts_ms for s in history]
        j = bisect_right(ts, cur.ts_ms - self.lookback_ms) - 1
        if j < 0:  # no price from lookback_ms ago
            return False
        ref = self.spot(history[j], virtual_quote)
        now = self.spot(cur, virtual_quote)
        if not (ref > 0 and now == now):
            return False
        return now < self.ratio_max * ref

    def open_position(self, state: PoolState, virtual_quote: float) -> Position:
        """Buy self.stake at this state; mark = spot after the buy."""
        pool = Pool(state.vault_sol, state.token_vault, virtual_quote)
        net = self.stake * (1.0 - self.fee)
        eq, b = pool.eff_quote, pool.base
        tokens = b * net / (eq + net)
        mark = (eq + net) / (b - tokens)
        return Position(state.ts_ms, self.stake, tokens, mark)

    def exit_reason(self, pos: Position, state: PoolState, virtual_quote: float) -> str | None:
        """'tp', 'time' or None, checked on the pool state after an event.

        Take profit compares the spot with our position kept in the pool
        (our net SOL added, our tokens removed) against tp_multiple x mark.
        """
        net = pos.stake * (1.0 - self.fee)
        denom = state.token_vault - pos.tokens
        if denom > 0:
            kept = (state.vault_sol + virtual_quote + net) / denom
            if kept >= self.tp_multiple * pos.mark:
                return "tp"
        if state.ts_ms - pos.entry_ts_ms >= self.hold_ms:
            return "time"
        return None

    def close_position(self, pos: Position, state: PoolState, virtual_quote: float) -> float:
        """SOL received for selling pos.tokens into the pool state (position kept in it)."""
        net = pos.stake * (1.0 - self.fee)
        pool = Pool(state.vault_sol + net, state.token_vault - pos.tokens, virtual_quote)
        out, _ = quote_sell(pool, pos.tokens, self.fee)
        return out
