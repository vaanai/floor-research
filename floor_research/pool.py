"""Constant-product pricing with a virtual quote reserve.

All amounts are floats in whole units (SOL, tokens). The pool trades on
effective reserves: quote = real_quote + virtual_quote, base = token vault.
"""
from __future__ import annotations

from dataclasses import dataclass

DEFAULT_FEE = 0.0125  # total fee fraction taken on the trade; a parameter, not a fact


@dataclass(frozen=True)
class Pool:
    real_quote: float  # SOL actually held in the vault
    base: float  # tokens held in the vault
    virtual_quote: float  # SOL-equivalent added to the quote side for pricing only

    @property
    def eff_quote(self) -> float:
        return self.real_quote + self.virtual_quote

    @property
    def spot(self) -> float:
        return spot_price(self)


def spot_price(pool: Pool) -> float:
    """SOL per token at the margin; nan if the token vault is empty."""
    return pool.eff_quote / pool.base if pool.base > 0 else float("nan")


def quote_buy(pool: Pool, sol_in: float, fee: float = DEFAULT_FEE):
    """Spend sol_in SOL. Returns (tokens_out, new_pool). Fee is taken from the input."""
    net = sol_in * (1.0 - fee)
    tokens = pool.base * net / (pool.eff_quote + net)
    # the fee stays in the vault in this simplified model
    return tokens, Pool(pool.real_quote + sol_in, pool.base - tokens, pool.virtual_quote)


def quote_sell(pool: Pool, tokens_in: float, fee: float = DEFAULT_FEE):
    """Sell tokens_in tokens. Returns (sol_out, new_pool).

    The payout is capped by the real vault: virtual SOL cannot be withdrawn.
    """
    gross = pool.eff_quote * tokens_in / (pool.base + tokens_in)
    out = min(gross * (1.0 - fee), pool.real_quote)
    return out, Pool(pool.real_quote - out, pool.base + tokens_in, pool.virtual_quote)
