from datetime import date, datetime, timezone

import pandas as pd

from app.api.v1.tamrin_trading import (
    _management_fields,
    _price_frame_through,
    _trade_response,
    router as tamrin_router,
)
from app.models.tamrin_trade import TamrinTrade


def test_tamrin_router_exposes_candidate_sizing_and_journal_routes() -> None:
    paths = {route.path for route in tamrin_router.routes}

    assert {"/candidates", "/position-size", "/trades", "/trades/{trade_id}/close"} <= paths


def test_price_frame_through_filters_future_bars_and_normalizes_dates() -> None:
    frame = pd.DataFrame(
        {"close": [10.0, 11.0]},
        index=pd.to_datetime(["2026-04-17 00:00:00", "2026-04-20 00:00:00"]),
    )

    filtered, as_of = _price_frame_through(frame, date(2026, 4, 18))

    assert filtered is not None
    assert list(filtered["close"]) == [10.0]
    assert as_of == date(2026, 4, 17)


def test_trade_response_reports_when_the_actual_position_breaches_limits() -> None:
    now = datetime.now(timezone.utc)
    trade = TamrinTrade(
        id=1,
        symbol="BHP.AX",
        status="open",
        entry_date=date(2026, 4, 17),
        entry_price=10.0,
        quantity=300,
        entry_atr14=1.0,
        initial_stop=8.0,
        account_equity=10_000.0,
        manual_review_confirmed=True,
        created_at=now,
        updated_at=now,
    )

    response = _trade_response(trade)

    assert response.risk_at_entry == 600.0
    assert response.max_position_value == 2_000.0
    assert response.risk_limit_breached


def test_management_stop_moves_to_breakeven_and_trails_after_thresholds() -> None:
    now = datetime.now(timezone.utc)
    trade = TamrinTrade(
        id=2,
        symbol="BHP.AX",
        status="open",
        entry_date=date(2026, 4, 17),
        entry_price=100.0,
        quantity=10,
        entry_atr14=10.0,
        initial_stop=80.0,
        account_equity=10_000.0,
        manual_review_confirmed=True,
        created_at=now,
        updated_at=now,
    )
    expected_date = date(2026, 4, 20)
    frame = pd.DataFrame(
        {
            "close": [120.0, 130.0],
            "high": [123.0, 135.0],
        },
        index=pd.to_datetime(["2026-04-17", "2026-04-20"]),
    )

    breakeven = _management_fields(trade, frame.iloc[:1], date(2026, 4, 17))
    management = _management_fields(trade, frame, expected_date)

    assert breakeven["stop_stage"] == "breakeven"
    assert breakeven["current_stop"] == 100.0
    assert management["current_data_fresh"]
    assert management["stop_stage"] == "trailing"
    assert management["current_stop"] == 105.0
    assert management["sessions_held"] == 2
