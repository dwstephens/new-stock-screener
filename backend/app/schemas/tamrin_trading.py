"""Request and response schemas for Tamrin trade screening and journaling."""

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class TamrinCandidate(BaseModel):
    symbol: str
    name: Optional[str] = None
    as_of_date: date
    close: float
    sma21: float
    sma150: float
    crossed_above_sma21: bool
    atr14: float
    volume: float
    volume_sma5: float
    volume_sma50: float
    up_down_volume_ratio_10d: Optional[float] = None
    volume_confirmed: bool
    obv_above_ema13: bool
    obv_oscillator_positive: bool
    macd_price_aligned: bool
    adx14: Optional[float] = None
    manual_mma_confirmation_required: bool = True


class TamrinCandidateListResponse(BaseModel):
    expected_as_of_date: date
    candidates: List[TamrinCandidate]
    scanned_symbols: int
    stale_symbols: int
    insufficient_history_symbols: int


class TamrinPositionSizeRequest(BaseModel):
    account_equity: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    atr14: float = Field(gt=0)


class TamrinPositionSizeResponse(BaseModel):
    risk_budget: float
    max_position_value: float
    risk_per_share: float
    initial_stop: float
    quantity: int
    position_value: float
    planned_risk: float


class TamrinTradeCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    entry_date: date
    entry_price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    entry_atr14: float = Field(gt=0)
    account_equity: float = Field(gt=0)
    manual_review_confirmed: bool
    notes: Optional[str] = None


class TamrinTradeClose(BaseModel):
    exit_date: date
    exit_price: float = Field(gt=0)
    exit_reason: str = Field(min_length=1, max_length=2000)


class TamrinTradeResponse(BaseModel):
    id: int
    symbol: str
    status: str
    entry_date: date
    entry_price: float
    quantity: int
    entry_atr14: float
    initial_stop: float
    account_equity: float
    notes: Optional[str] = None
    risk_at_entry: float
    max_position_value: float
    risk_limit_breached: bool
    exit_date: Optional[date] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None
    current_price: Optional[float] = None
    current_data_as_of: Optional[date] = None
    current_data_fresh: bool = False
    current_stop: Optional[float] = None
    stop_stage: Optional[str] = None
    stop_breached_on_close: Optional[bool] = None
    sessions_held: Optional[int] = None
    review_after_15_sessions: Optional[bool] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TamrinTradeListResponse(BaseModel):
    trades: List[TamrinTradeResponse]
