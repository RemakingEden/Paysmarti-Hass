"""Per-account read cache stays usable while Paysmarti is slow."""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from custom_components.paysmarti_visitor.models import VehicleOption
from custom_components.paysmarti_visitor.read_cache import ReadCache

NOW = datetime(2026, 12, 2, 12, tzinfo=ZoneInfo("Europe/London"))


@pytest.mark.asyncio
async def test_warm_vehicles_return_before_slow_refresh_finishes(monkeypatch):
    from custom_components.paysmarti_visitor import read_cache
    gate = asyncio.Event()
    calls = []
    class Session:
        def detach(self): pass
    class Auth:
        def __init__(self, session, hosts): pass
        async def login(self, email, password): pass
        async def ensure_visitor_session(self): pass
    async def vehicles(session, context):
        calls.append(1)
        await gate.wait()
        return [VehicleOption("new", "CD34EFG", "CD34EFG")]
    monkeypatch.setattr(read_cache, "create_paysmarti_session", lambda hass: Session())
    monkeypatch.setattr(read_cache, "PaysmartiAuthenticator", Auth)
    monkeypatch.setattr(read_cache, "list_saved_vehicles", vehicles)
    cache = ReadCache(object(), SimpleNamespace(data={"email": "a@example.test", "password": "secret"}),
                      object(), [VehicleOption("old", "AB12CDE", "AB12CDE")], now=lambda: NOW)
    first = asyncio.create_task(cache.refresh_vehicles())
    second = asyncio.create_task(cache.refresh_vehicles())
    await asyncio.sleep(0)
    assert [item.id for item in cache.cached_vehicles()] == ["old"]
    gate.set()
    await asyncio.gather(first, second)
    assert calls == [1]
    assert [item.id for item in cache.cached_vehicles()] == ["new"]
    await cache.close()


@pytest.mark.asyncio
async def test_history_cache_filters_expired_rows_even_without_refresh(monkeypatch):
    from custom_components.paysmarti_visitor import read_cache
    current = [NOW]
    class Session:
        def detach(self): pass
    class Auth:
        def __init__(self, session, hosts): pass
        async def login(self, email, password): pass
        async def ensure_visitor_session(self): pass
    async def history(session, now):
        return [{"permit": "PERMIT42", "location": "Example Street", "registration": "AB12CDE",
                 "name": "Example Guest", "starts_at": "2026-12-02T11:00:00+00:00",
                 "ends_at": "2026-12-02T13:00:00+00:00", "upcoming": False}]
    monkeypatch.setattr(read_cache, "create_paysmarti_session", lambda hass: Session())
    monkeypatch.setattr(read_cache, "PaysmartiAuthenticator", Auth)
    monkeypatch.setattr(read_cache, "fetch_history", history)
    cache = ReadCache(object(), SimpleNamespace(data={"email": "a@example.test", "password": "secret"}),
                      object(), [], now=lambda: current[0])
    await cache.refresh_history()
    assert len(cache.cached_history()) == 1
    current[0] = datetime(2026, 12, 2, 13, 1, tzinfo=ZoneInfo("Europe/London"))
    assert cache.cached_history() == []
    await cache.close()


@pytest.mark.asyncio
async def test_save_queues_second_vehicle_refresh_if_old_one_is_running(monkeypatch):
    from custom_components.paysmarti_visitor import read_cache
    gate = asyncio.Event()
    calls = []
    class Session:
        def detach(self): pass
    class Auth:
        def __init__(self, session, hosts): pass
        async def login(self, email, password): pass
        async def ensure_visitor_session(self): pass
    async def vehicles(session, context):
        calls.append(1)
        if len(calls) == 1:
            await gate.wait()
            return [VehicleOption("old", "AB12CDE", "AB12CDE")]
        return [VehicleOption("new", "CD34EFG", "CD34EFG")]
    monkeypatch.setattr(read_cache, "create_paysmarti_session", lambda hass: Session())
    monkeypatch.setattr(read_cache, "PaysmartiAuthenticator", Auth)
    monkeypatch.setattr(read_cache, "list_saved_vehicles", vehicles)
    cache = ReadCache(object(), SimpleNamespace(data={"email": "a@example.test", "password": "secret"}),
                      object(), [], now=lambda: NOW)
    first = cache.start_vehicle_refresh()
    await asyncio.sleep(0)
    cache.start_vehicle_refresh(after_current=True)
    gate.set()
    await first
    for _ in range(3):
        await asyncio.sleep(0)
    assert calls == [1, 1]
    assert [item.id for item in cache.cached_vehicles()] == ["new"]
    await cache.close()
