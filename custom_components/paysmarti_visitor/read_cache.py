"""Account-scoped, nonblocking snapshots for the visitor card."""

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from .auth import PaysmartiAuthenticator
from .const import ALLOWED_HOSTS
from .discovery import list_saved_vehicles
from .history import fetch_history
from .session import create_paysmarti_session

_ZONE = ZoneInfo("Europe/London")


class ReadCache:
    """Refresh card data on a separate login from booking submissions."""

    def __init__(self, hass, entry, context, initial_vehicles, now=None):
        self._hass = hass
        self._entry = entry
        self._context = context
        self._now = now or (lambda: datetime.now(_ZONE))
        self._vehicles = list(initial_vehicles)
        self._history = []
        self._session = None
        self._authenticator = None
        self._read_lock = asyncio.Lock()
        self._vehicle_task = None
        self._history_task = None
        self._vehicle_followup = False
        self._closed = False

    def cached_vehicles(self):
        return list(self._vehicles)

    def cached_history(self):
        now = self._now()
        rows = []
        for item in self._history:
            start = datetime.fromisoformat(item["starts_at"])
            end = datetime.fromisoformat(item["ends_at"])
            if end > now:
                rows.append({**item, "upcoming": start > now})
        return rows

    async def _ensure_reader(self):
        if self._session is None:
            session = create_paysmarti_session(self._hass)
            authenticator = PaysmartiAuthenticator(session, ALLOWED_HOSTS)
            try:
                await authenticator.login(self._entry.data["email"], self._entry.data["password"])
            except BaseException:
                session.detach()
                raise
            self._session = session
            self._authenticator = authenticator
        else:
            await self._authenticator.ensure_visitor_session()

    async def _load_vehicles(self):
        async with self._read_lock:
            await self._ensure_reader()
            vehicles = await list_saved_vehicles(self._session, self._context)
            self._vehicles = list(vehicles)

    async def _load_history(self):
        async with self._read_lock:
            await self._ensure_reader()
            rows = await fetch_history(self._session, self._now())
            self._history = list(rows)

    async def refresh_vehicles(self):
        self.start_vehicle_refresh()
        await self._vehicle_task
        return self.cached_vehicles()

    def start_vehicle_refresh(self, *, after_current=False):
        """Schedule one refresh; callers may await the same task if needed."""
        if self._closed:
            return None
        if self._vehicle_task is not None and not self._vehicle_task.done():
            if after_current:
                self._vehicle_followup = True
            return self._vehicle_task
        if self._vehicle_task is None or self._vehicle_task.done():
            self._vehicle_task = asyncio.create_task(self._load_vehicles())
            self._vehicle_task.add_done_callback(self._vehicle_refresh_done)
        return self._vehicle_task

    def _vehicle_refresh_done(self, task):
        if not task.cancelled():
            task.exception()
        if self._vehicle_followup and not self._closed:
            self._vehicle_followup = False
            self._vehicle_task = None
            self.start_vehicle_refresh()

    async def refresh_history(self):
        if self._history_task is None or self._history_task.done():
            self._history_task = asyncio.create_task(self._load_history())
        await self._history_task
        return self.cached_history()

    async def close(self):
        self._closed = True
        self._vehicle_followup = False
        tasks = [task for task in (self._vehicle_task, self._history_task) if task and not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._session is not None:
            self._session.detach()
            self._session = None
