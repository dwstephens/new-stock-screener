"""Tamrin ASX share setup screening and manual trade journal."""

from __future__ import annotations

from datetime import date
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ...database import get_db
from ...models.stock_universe import StockUniverse
from ...models.tamrin_trade import TamrinTrade
from ...schemas.tamrin_trading import (
    TamrinCandidate,
    TamrinCandidateListResponse,
    TamrinPositionSizeRequest,
    TamrinPositionSizeResponse,
    TamrinTradeClose,
    TamrinTradeCreate,
    TamrinTradeListResponse,
    TamrinTradeResponse,
)
from ...services.market_calendar_service import MarketCalendarService
from ...services.price_cache_service import PriceCacheService
from ...services.tamrin_trading_rules import (
    TamrinSetupSnapshot,
    calculate_tamrin_position_size,
    evaluate_tamrin_setup,
)

router = APIRouter()


def _price_frame_through(
    frame: pd.DataFrame | None,
    expected_date: date,
) -> tuple[pd.DataFrame | None, date | None]:
    if frame is None or frame.empty:
        return None, None
    dates = pd.to_datetime(frame.index, errors="coerce")
    valid = ~pd.isna(dates)
    frame = frame.loc[valid].copy()
    dates = dates[valid]
    if frame.empty:
        return None, None
    session_dates = [pd.Timestamp(value).date() for value in dates]
    frame.index = pd.DatetimeIndex(session_dates, name="Date")
    frame = frame.loc[frame.index <= pd.Timestamp(expected_date)]
    if frame.empty:
        return None, None
    return frame, frame.index.max().date()


def _candidate_from_snapshot(
    symbol: str,
    name: str | None,
    snapshot: TamrinSetupSnapshot,
) -> TamrinCandidate:
    return TamrinCandidate(
        symbol=symbol,
        name=name,
        as_of_date=date.fromisoformat(snapshot.as_of_date),
        close=snapshot.close,
        sma21=snapshot.sma21,
        sma150=snapshot.sma150,
        crossed_above_sma21=snapshot.crossed_above_sma21,
        atr14=snapshot.atr14,
        volume=snapshot.volume,
        volume_sma5=snapshot.volume_sma5,
        volume_sma50=snapshot.volume_sma50,
        up_down_volume_ratio_10d=snapshot.up_down_volume_ratio_10d,
        volume_confirmed=snapshot.volume_confirmed,
        obv_above_ema13=snapshot.obv_above_ema13,
        obv_oscillator_positive=snapshot.obv_oscillator_positive,
        macd_price_aligned=snapshot.macd_price_aligned,
        adx14=snapshot.adx14,
    )


@router.get("/candidates", response_model=TamrinCandidateListResponse)
def list_candidates(db: Session = Depends(get_db)) -> TamrinCandidateListResponse:
    """Screen fresh, cached ASX daily bars; never fall back to a price provider."""
    expected_date = MarketCalendarService().last_completed_trading_day("AU")
    universe = (
        db.query(StockUniverse)
        .filter(
            StockUniverse.active_filter(),
            StockUniverse.market == "AU",
            StockUniverse.is_common_stock.is_(True),
        )
        .order_by(StockUniverse.symbol)
        .all()
    )
    symbols = [row.symbol for row in universe]
    prices = PriceCacheService().get_many(
        symbols,
        period="2y",
        market="AU",
        cache_only=True,
    )

    candidates: list[TamrinCandidate] = []
    stale_symbols = 0
    insufficient_history_symbols = 0
    names = {row.symbol: row.name for row in universe}
    for symbol in symbols:
        frame, as_of = _price_frame_through(prices.get(symbol), expected_date)
        if frame is None or as_of != expected_date:
            stale_symbols += 1
            continue
        snapshot = evaluate_tamrin_setup(frame)
        if snapshot is None:
            insufficient_history_symbols += 1
            continue
        if snapshot.trend_qualified:
            candidates.append(_candidate_from_snapshot(symbol, names[symbol], snapshot))

    candidates.sort(
        key=lambda candidate: (
            not candidate.volume_confirmed,
            not candidate.crossed_above_sma21,
            candidate.symbol,
        )
    )
    return TamrinCandidateListResponse(
        expected_as_of_date=expected_date,
        candidates=candidates,
        scanned_symbols=len(symbols),
        stale_symbols=stale_symbols,
        insufficient_history_symbols=insufficient_history_symbols,
    )


@router.post("/position-size", response_model=TamrinPositionSizeResponse)
def position_size(data: TamrinPositionSizeRequest) -> TamrinPositionSizeResponse:
    try:
        return TamrinPositionSizeResponse(
            **calculate_tamrin_position_size(
                account_equity=data.account_equity,
                entry_price=data.entry_price,
                atr14=data.atr14,
            ).__dict__
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _management_fields(
    trade: TamrinTrade,
    frame: pd.DataFrame | None,
    expected_date: date,
) -> dict[str, object]:
    sizing = calculate_tamrin_position_size(
        account_equity=trade.account_equity,
        entry_price=trade.entry_price,
        atr14=trade.entry_atr14,
    )
    risk_at_entry = trade.quantity * (trade.entry_price - trade.initial_stop)
    base = {
        "risk_at_entry": risk_at_entry,
        "max_position_value": sizing.max_position_value,
        "risk_limit_breached": (
            risk_at_entry > sizing.risk_budget
            or trade.quantity * trade.entry_price > sizing.max_position_value
        ),
        "current_price": None,
        "current_data_as_of": None,
        "current_data_fresh": False,
        "current_stop": trade.initial_stop,
        "stop_stage": "initial",
        "stop_breached_on_close": None,
        "sessions_held": None,
        "review_after_15_sessions": None,
    }
    if frame is None or frame.empty:
        return base

    entries = frame.loc[frame.index >= pd.Timestamp(trade.entry_date)]
    if entries.empty:
        return base
    latest_date = entries.index.max().date()
    latest_close = float(entries["close"].iloc[-1])
    highest_close = float(entries["close"].max())
    highest_high = float(entries["high"].max())
    atr = trade.entry_atr14

    if highest_close >= trade.entry_price + 3 * atr:
        current_stop = max(trade.entry_price, highest_high - 3 * atr)
        stop_stage = "trailing"
    elif highest_close >= trade.entry_price + 2 * atr:
        current_stop = trade.entry_price
        stop_stage = "breakeven"
    else:
        current_stop = trade.initial_stop
        stop_stage = "initial"

    sessions_held = int(len(entries))
    base.update(
        current_price=latest_close,
        current_data_as_of=latest_date,
        current_data_fresh=latest_date == expected_date,
        current_stop=current_stop,
        stop_stage=stop_stage,
        stop_breached_on_close=latest_close < current_stop,
        sessions_held=sessions_held,
        review_after_15_sessions=sessions_held >= 15,
    )
    return base


def _trade_response(
    trade: TamrinTrade,
    management: dict[str, object] | None = None,
) -> TamrinTradeResponse:
    sizing = calculate_tamrin_position_size(
        account_equity=trade.account_equity,
        entry_price=trade.entry_price,
        atr14=trade.entry_atr14,
    )
    risk_at_entry = trade.quantity * (trade.entry_price - trade.initial_stop)
    summary = {
        "risk_at_entry": risk_at_entry,
        "max_position_value": sizing.max_position_value,
        "risk_limit_breached": (
            risk_at_entry > sizing.risk_budget
            or trade.quantity * trade.entry_price > sizing.max_position_value
        ),
    }
    return TamrinTradeResponse.model_validate(
        {
            **{
                column.name: getattr(trade, column.name)
                for column in TamrinTrade.__table__.columns
            },
            **summary,
            **(management or {}),
        }
    )


@router.get("/trades", response_model=TamrinTradeListResponse)
def list_trades(
    status: Literal["open", "closed"] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> TamrinTradeListResponse:
    query = db.query(TamrinTrade)
    if status is not None:
        query = query.filter(TamrinTrade.status == status)
    trades = query.order_by(TamrinTrade.entry_date.desc(), TamrinTrade.id.desc()).all()

    open_trades = [trade for trade in trades if trade.status == "open"]
    expected_date = MarketCalendarService().last_completed_trading_day("AU")
    prices = PriceCacheService().get_many(
        list({trade.symbol for trade in open_trades}),
        period="2y",
        market="AU",
        cache_only=True,
    )

    responses = []
    for trade in trades:
        frame, _ = _price_frame_through(prices.get(trade.symbol), expected_date)
        responses.append(
            _trade_response(
                trade,
                _management_fields(trade, frame, expected_date)
                if trade.status == "open"
                else {},
            )
        )
    return TamrinTradeListResponse(trades=responses)


@router.post("/trades", response_model=TamrinTradeResponse, status_code=201)
def create_trade(data: TamrinTradeCreate, db: Session = Depends(get_db)) -> TamrinTradeResponse:
    symbol = data.symbol.strip().upper()
    if not data.manual_review_confirmed:
        raise HTTPException(
            status_code=422,
            detail="Confirm the manual moving-average and chart review before recording an open trade.",
        )
    initial_stop = data.entry_price - 2 * data.entry_atr14
    if initial_stop <= 0:
        raise HTTPException(status_code=422, detail="The 2 * ATR initial stop must be above zero.")
    known = db.query(StockUniverse.symbol).filter(
        StockUniverse.active_filter(),
        StockUniverse.market == "AU",
        StockUniverse.symbol == symbol,
        StockUniverse.is_common_stock.is_(True),
    ).first()
    if known is None:
        raise HTTPException(status_code=422, detail=f"{symbol} is not an active ASX common stock.")

    trade = TamrinTrade(
        symbol=symbol,
        status="open",
        entry_date=data.entry_date,
        entry_price=data.entry_price,
        quantity=data.quantity,
        entry_atr14=data.entry_atr14,
        initial_stop=initial_stop,
        account_equity=data.account_equity,
        manual_review_confirmed=data.manual_review_confirmed,
        notes=data.notes,
    )
    db.add(trade)
    db.commit()
    db.refresh(trade)
    return _trade_response(
        trade,
        {
            "current_stop": trade.initial_stop,
            "stop_stage": "initial",
        },
    )


@router.put("/trades/{trade_id}/close", response_model=TamrinTradeResponse)
def close_trade(
    trade_id: int,
    data: TamrinTradeClose,
    db: Session = Depends(get_db),
) -> TamrinTradeResponse:
    trade = db.query(TamrinTrade).filter(TamrinTrade.id == trade_id).first()
    if trade is None:
        raise HTTPException(status_code=404, detail="Tamrin trade not found.")
    if trade.status != "open":
        raise HTTPException(status_code=409, detail="Tamrin trade is already closed.")
    if data.exit_date < trade.entry_date:
        raise HTTPException(status_code=422, detail="Exit date cannot be before entry date.")
    exit_reason = data.exit_reason.strip()
    if not exit_reason:
        raise HTTPException(status_code=422, detail="Exit reason cannot be blank.")

    trade.status = "closed"
    trade.exit_date = data.exit_date
    trade.exit_price = data.exit_price
    trade.exit_reason = exit_reason
    db.commit()
    db.refresh(trade)
    return _trade_response(trade)
