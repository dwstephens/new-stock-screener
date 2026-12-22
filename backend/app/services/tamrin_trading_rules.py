"""Deterministic indicators and risk calculations for the Tamrin share strategy."""

from __future__ import annotations

from dataclasses import dataclass
from math import floor

import numpy as np
import pandas as pd

from app.analysis.patterns.technicals import average_true_range


@dataclass(frozen=True)
class TamrinSetupSnapshot:
    """Rule values for one completed daily bar."""

    as_of_date: str
    close: float
    sma21: float
    sma150: float
    crossed_above_sma21: bool
    atr14: float
    volume: float
    volume_sma5: float
    volume_sma50: float
    up_down_volume_ratio_10d: float | None
    volume_confirmed: bool
    trend_qualified: bool
    obv_above_ema13: bool
    obv_oscillator_positive: bool
    macd_price_aligned: bool
    adx14: float | None


@dataclass(frozen=True)
class TamrinPositionSize:
    """Share quantity and planned risk under the documented account limits."""

    risk_budget: float
    max_position_value: float
    risk_per_share: float
    initial_stop: float
    quantity: int
    position_value: float
    planned_risk: float


def _wilder_adx(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    high = frame["high"]
    low = frame["low"]
    close = frame["close"]
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    true_range = pd.concat(
        [
            high - low,
            (high - close.shift()).abs(),
            (low - close.shift()).abs(),
        ],
        axis=1,
    ).max(axis=1)

    smoothing = {"alpha": 1 / period, "adjust": False, "min_periods": period}
    smoothed_range = true_range.ewm(**smoothing).mean().replace(0, np.nan)
    plus_di = 100 * plus_dm.ewm(**smoothing).mean() / smoothed_range
    minus_di = 100 * minus_dm.ewm(**smoothing).mean() / smoothed_range
    directional_sum = (plus_di + minus_di).replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / directional_sum
    return dx.ewm(**smoothing).mean()


def evaluate_tamrin_setup(
    price_frame: pd.DataFrame,
) -> TamrinSetupSnapshot | None:
    """Calculate Tamrin checks from OHLCV; return None without 150 valid bars.

    The short/medium multiple-moving-average groups remain a manual check until
    their periods are specified. This function uses only completed bars supplied
    by the caller; it does not fetch prices or decide data freshness.
    """
    if not isinstance(price_frame, pd.DataFrame) or price_frame.empty:
        return None

    columns = {str(column).strip().lower(): column for column in price_frame.columns}
    required = {"open", "high", "low", "close", "volume"}
    missing = required - columns.keys()
    if missing:
        raise ValueError(f"Missing OHLCV columns: {', '.join(sorted(missing))}")

    frame = price_frame.rename(
        columns={original: normalized for normalized, original in columns.items()}
    ).copy()
    frame = frame.sort_index()
    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["high", "low", "close", "volume"])
    if len(frame) < 150:
        return None

    close = frame["close"]
    volume = frame["volume"]
    sma21 = close.rolling(21, min_periods=21).mean()
    sma150 = close.rolling(150, min_periods=150).mean()
    volume_sma5 = volume.rolling(5, min_periods=5).mean()
    volume_sma50 = volume.rolling(50, min_periods=50).mean()
    atr14 = average_true_range(frame, period=14, method="wilder")

    direction = np.sign(close.diff()).fillna(0)
    obv = (direction * volume).cumsum()
    obv_ema13 = obv.ewm(span=13, adjust=False, min_periods=13).mean()
    obv_oscillator = (
        obv.ewm(span=7, adjust=False, min_periods=7).mean()
        - obv.ewm(span=21, adjust=False, min_periods=21).mean()
    )

    macd = (
        close.ewm(span=12, adjust=False, min_periods=12).mean()
        - close.ewm(span=26, adjust=False, min_periods=26).mean()
    )
    macd_signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    macd_price_aligned = bool(
        macd.iloc[-1] > macd_signal.iloc[-1]
        and macd.iloc[-1] > macd.iloc[-6]
        and close.iloc[-1] > close.iloc[-6]
    )

    up_day_volume = volume.where(close > close.shift(1), 0.0).tail(10).sum()
    down_day_volume = volume.where(close < close.shift(1), 0.0).tail(10).sum()
    up_down_ratio = (
        float(up_day_volume / down_day_volume)
        if down_day_volume > 0
        else None
    )
    up_day_support = bool(up_day_volume > 0 and up_day_volume > down_day_volume)
    last_volume = float(volume.iloc[-1])
    last_volume_sma5 = float(volume_sma5.iloc[-1])
    last_volume_sma50 = float(volume_sma50.iloc[-1])
    volume_confirmed = bool(
        (last_volume > last_volume_sma50 and last_volume_sma5 > last_volume_sma50)
        or up_day_support
    )

    previous_close_above_sma21 = bool(close.iloc[-2] > sma21.iloc[-2])
    current_close_above_sma21 = bool(close.iloc[-1] > sma21.iloc[-1])
    current_close_above_sma150 = bool(close.iloc[-1] > sma150.iloc[-1])
    adx_value = _wilder_adx(frame).iloc[-1]
    last_index = pd.Timestamp(frame.index[-1])

    return TamrinSetupSnapshot(
        as_of_date=last_index.date().isoformat(),
        close=float(close.iloc[-1]),
        sma21=float(sma21.iloc[-1]),
        sma150=float(sma150.iloc[-1]),
        crossed_above_sma21=bool(
            current_close_above_sma21 and not previous_close_above_sma21
        ),
        atr14=float(atr14.iloc[-1]),
        volume=last_volume,
        volume_sma5=last_volume_sma5,
        volume_sma50=last_volume_sma50,
        up_down_volume_ratio_10d=up_down_ratio,
        volume_confirmed=volume_confirmed,
        trend_qualified=bool(
            current_close_above_sma21 and current_close_above_sma150
        ),
        obv_above_ema13=bool(obv.iloc[-1] > obv_ema13.iloc[-1]),
        obv_oscillator_positive=bool(obv_oscillator.iloc[-1] > 0),
        macd_price_aligned=macd_price_aligned,
        adx14=float(adx_value) if pd.notna(adx_value) else None,
    )


def calculate_tamrin_position_size(
    *,
    account_equity: float,
    entry_price: float,
    atr14: float,
) -> TamrinPositionSize:
    """Size whole ASX shares to risk <=2% and value <=min($2,000, 20% equity)."""
    if not np.isfinite(account_equity) or account_equity <= 0:
        raise ValueError("account_equity must be a positive finite number")
    if not np.isfinite(entry_price) or entry_price <= 0:
        raise ValueError("entry_price must be a positive finite number")
    if not np.isfinite(atr14) or atr14 <= 0:
        raise ValueError("atr14 must be a positive finite number")

    initial_stop = entry_price - 2 * atr14
    if initial_stop <= 0:
        raise ValueError("2 * ATR must be less than the entry price")

    risk_budget = account_equity * 0.02
    max_position_value = min(2000.0, account_equity * 0.20)
    risk_per_share = entry_price - initial_stop
    risk_limited_quantity = floor(risk_budget / risk_per_share)
    value_limited_quantity = floor(max_position_value / entry_price)
    quantity = max(0, min(risk_limited_quantity, value_limited_quantity))
    position_value = quantity * entry_price

    return TamrinPositionSize(
        risk_budget=risk_budget,
        max_position_value=max_position_value,
        risk_per_share=risk_per_share,
        initial_stop=initial_stop,
        quantity=quantity,
        position_value=position_value,
        planned_risk=quantity * risk_per_share,
    )
