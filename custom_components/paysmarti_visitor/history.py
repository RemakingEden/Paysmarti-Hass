"""Read and validate the account's booked sessions page."""

from datetime import datetime
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .const import VISITOR_HOST
from .models import UnexpectedPage

_PATH = "/LeedsCC/History"
_URL = f"https://{VISITOR_HOST}{_PATH}"
_ZONE = ZoneInfo("Europe/London")
_HEADERS = ("Permit", "Location", "Start time", "End time", "Registration number",
            "Name", "Cost", "Amend vehicle", "Cancel session", "Additional information")


def _time(value: str) -> datetime:
    try:
        parsed = datetime.strptime(value, "%A %d/%m/%Y %H:%M")
    except ValueError as exc:
        raise UnexpectedPage("history", _PATH, code="history_date_changed") from exc
    if value.split(maxsplit=1)[0] != parsed.strftime("%A"):
        raise UnexpectedPage("history", _PATH, code="history_date_changed")
    return parsed.replace(tzinfo=_ZONE)


def parse_history(html: str, now: datetime) -> list[dict]:
    """Return only active or future rows from the observed History table."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.select("table.datatable")
    if len(tables) != 1:
        raise UnexpectedPage("history", _PATH, code="history_table_changed")
    table = tables[0]
    headers = tuple(" ".join(th.get_text(" ", strip=True).split()) for th in table.select("thead th"))
    if headers != _HEADERS:
        raise UnexpectedPage("history", _PATH, code="history_columns_changed")
    bodies = table.find_all("tbody", recursive=False)
    if len(bodies) != 1:
        raise UnexpectedPage("history", _PATH, code="history_table_changed")
    result = []
    for row in bodies[0].find_all("tr", recursive=False):
        cells = row.find_all("td", recursive=False)
        if len(cells) != len(_HEADERS) or any(cells[i].get("id") != name for i, name in (
            (0, "permit-number"), (1, "location"), (2, "start-time"),
            (3, "end-time"), (4, "registration-number"),
        )):
            raise UnexpectedPage("history", _PATH, code="history_row_changed")
        values = [cell.get_text(" ", strip=True) for cell in cells]
        if not all(values[i] for i in (0, 1, 2, 3, 4)) or not re.fullmatch(r"[A-Za-z0-9 ]{1,15}", values[4]):
            raise UnexpectedPage("history", _PATH, code="history_row_changed")
        start, end = _time(values[2]), _time(values[3])
        if end <= start:
            raise UnexpectedPage("history", _PATH, code="history_date_changed")
        if end <= now:
            continue
        result.append({
            "permit": values[0], "location": values[1],
            "registration": "".join(values[4].split()).upper(), "name": values[5],
            "starts_at": start.isoformat(), "ends_at": end.isoformat(),
            "upcoming": start > now,
        })
    return result


async def fetch_history(session, now: datetime) -> list[dict]:
    """Fetch History from the fixed trusted HTTPS route without redirects."""
    async with session.request("GET", _URL, allow_redirects=False, timeout=30) as response:
        if response.status != 200:
            raise UnexpectedPage("history", urlsplit(_URL).path, code="history_unavailable")
        html = await response.text()
    return parse_history(html, now)
