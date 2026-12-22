import sys
from datetime import date
from types import ModuleType, SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

import app.api.v1.groups as groups_api
from app.database import get_db


def _client_app(db=None):
    app = FastAPI()
    app.include_router(groups_api.router, prefix="/api/v1/groups")
    if db is not None:
        app.dependency_overrides[get_db] = lambda: db
    return app


def _install_fake_group_tasks(monkeypatch):
    calls = {"calculate": [], "backfill": [], "gapfill": []}

    def fake_task(name):
        def delay(*args, **kwargs):
            calls[name].append((args, kwargs))
            return SimpleNamespace(id=f"{name}-task")

        return SimpleNamespace(delay=delay)

    task_module = ModuleType("app.tasks.group_rank_tasks")
    task_module.calculate_daily_group_rankings = fake_task("calculate")
    task_module.backfill_group_rankings = fake_task("backfill")
    task_module.gapfill_group_rankings = fake_task("gapfill")
    monkeypatch.setitem(sys.modules, "app.tasks.group_rank_tasks", task_module)
    return calls


@pytest.mark.asyncio
async def test_manual_group_tasks_dispatch_for_enabled_market(monkeypatch):
    monkeypatch.setattr(groups_api.settings, "feature_tasks", True)
    monkeypatch.setattr(groups_api.settings, "enabled_markets", "US,AU")
    calls = _install_fake_group_tasks(monkeypatch)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_client_app()),
        base_url="http://test",
    ) as client:
        calculation = await client.post(
            "/api/v1/groups/rankings/calculate",
            json={"calculation_date": "2026-03-20", "market": "au"},
        )
        backfill = await client.post(
            "/api/v1/groups/rankings/backfill",
            json={
                "start_date": "2026-03-19",
                "end_date": "2026-03-20",
                "market": "AU",
            },
        )
        gapfill = await client.post(
            "/api/v1/groups/rankings/gapfill?market=AU&max_days=45"
        )

    assert calculation.status_code == 200
    assert backfill.status_code == 200
    assert gapfill.status_code == 200
    assert calls["calculate"] == [
        (("2026-03-20",), {"market": "AU"}),
    ]
    assert calls["backfill"] == [
        (("2026-03-19", "2026-03-20"), {"market": "AU"}),
    ]
    assert calls["gapfill"] == [
        ((), {"max_days": 45, "market": "AU"}),
    ]
    assert backfill.json()["market"] == "AU"
    assert gapfill.json()["market"] == "AU"


@pytest.mark.asyncio
async def test_manual_group_tasks_keep_us_default_and_reject_disabled_market(
    monkeypatch,
):
    monkeypatch.setattr(groups_api.settings, "feature_tasks", True)
    monkeypatch.setattr(groups_api.settings, "enabled_markets", "US")
    calls = _install_fake_group_tasks(monkeypatch)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_client_app()),
        base_url="http://test",
    ) as client:
        default_market = await client.post(
            "/api/v1/groups/rankings/calculate",
            json={},
        )
        disabled_market = await client.post(
            "/api/v1/groups/rankings/backfill",
            json={
                "start_date": "2026-03-19",
                "end_date": "2026-03-20",
                "market": "AU",
            },
        )
        unsupported_market = await client.post(
            "/api/v1/groups/rankings/calculate",
            json={"market": "ZZ"},
        )

    assert default_market.status_code == 200
    assert calls["calculate"] == [((None,), {"market": "US"})]
    assert disabled_market.status_code == 403
    assert unsupported_market.status_code == 400
    assert calls["backfill"] == []


@pytest.mark.asyncio
async def test_group_rank_summary_and_gaps_are_market_scoped(monkeypatch, db_session):
    missing_date = date(2026, 3, 19)
    service_calls = []

    class FakeGroupRankService:
        def find_missing_dates(self, actual_db, *, lookback_days, market):
            service_calls.append((actual_db, lookback_days, market))
            return [missing_date]

    monkeypatch.setattr(
        groups_api,
        "get_group_rank_service",
        lambda: FakeGroupRankService(),
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_client_app(db_session)),
        base_url="http://test",
    ) as client:
        summary = await client.get("/api/v1/groups/summary?market=AU")
        gaps = await client.get("/api/v1/groups/rankings/gaps?market=AU&max_days=45")

    assert summary.status_code == 200
    assert summary.json()["market"] == "AU"
    assert summary.json()["status"] == "no_data"
    assert gaps.status_code == 200
    assert gaps.json()["market"] == "AU"
    assert gaps.json()["missing_dates"] == [missing_date.isoformat()]
    assert service_calls == [(db_session, 45, "AU")]
