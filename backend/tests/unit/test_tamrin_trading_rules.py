from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.services.tamrin_trading_rules import (
    calculate_tamrin_position_size,
    evaluate_tamrin_setup,
)


def _rising_prices(count: int = 180) -> pd.DataFrame:
    close = np.linspace(10.0, 30.0, count)
    return pd.DataFrame(
        {
            "open": close - 0.2,
            "high": close + 0.5,
            "low": close - 0.5,
            "close": close,
            "volume": np.full(count, 1000.0),
        },
        index=pd.date_range("2025-01-01", periods=count, freq="B"),
    )


def test_setup_uses_trend_and_volume_checks_without_hiding_weak_volume_candidates() -> None:
    prices = _rising_prices()
    snapshot = evaluate_tamrin_setup(prices)

    assert snapshot is not None
    assert snapshot.trend_qualified
    assert snapshot.volume_confirmed
    assert snapshot.up_down_volume_ratio_10d is None
    assert snapshot.as_of_date == prices.index[-1].date().isoformat()


def test_setup_requires_150_valid_daily_bars() -> None:
    assert evaluate_tamrin_setup(_rising_prices(149)) is None


@pytest.mark.parametrize(
    ("equity", "entry", "atr", "expected_quantity"),
    [
        (10_000, 100, 10, 10),  # risk budget is the limiting factor
        (2_000, 10, 0.1, 40),  # 20% equity position cap is the limiting factor
    ],
)
def test_position_size_respects_risk_and_value_caps(
    equity: float,
    entry: float,
    atr: float,
    expected_quantity: int,
) -> None:
    sizing = calculate_tamrin_position_size(
        account_equity=equity,
        entry_price=entry,
        atr14=atr,
    )

    assert sizing.quantity == expected_quantity
    assert sizing.planned_risk <= sizing.risk_budget
    assert sizing.position_value <= sizing.max_position_value


def test_position_size_rejects_an_initial_stop_at_or_below_zero() -> None:
    with pytest.raises(ValueError, match="2 \\* ATR"):
        calculate_tamrin_position_size(account_equity=10_000, entry_price=10, atr14=5)
