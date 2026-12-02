"""History parsing uses invented bookings with the observed table shape."""

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.paysmarti_visitor.history import fetch_history, parse_history
from custom_components.paysmarti_visitor.models import UnexpectedPage

NOW = datetime(2026, 12, 2, 12, 12, tzinfo=ZoneInfo("Europe/London"))
HEADER = """<thead><tr><th>Permit</th><th>Location</th><th>Start time</th>
<th>End time</th><th>Registration<br>number</th><th>Name</th><th>Cost</th>
<th>Amend vehicle</th><th>Cancel session</th><th>Additional information</th></tr></thead>"""


def row(start, end, registration="AB12CDE"):
    return f"""<tr><td id="permit-number">PERMIT42</td>
    <td id="location">Example Street, Leeds</td><td id="start-time">{start}</td>
    <td id="end-time">{end}</td><td id="registration-number">{registration}</td>
    <td>Example Guest</td><td>£0.00</td><td></td><td></td><td></td></tr>"""


def page(*rows, header=HEADER):
    return f'<h2>Booked sessions</h2><table class="table datatable">{header}<tbody>{"".join(rows)}</tbody></table>'


def test_history_keeps_active_and_upcoming_across_all_permits():
    html = page(
        row("Wednesday 02/12/2026 12:05", "Wednesday 02/12/2026 23:59"),
        row("Thursday 03/12/2026 09:00", "Thursday 03/12/2026 23:59", "CD34EFG"),
        row("Tuesday 01/12/2026 09:00", "Tuesday 01/12/2026 23:59", "GH56IJK"),
    )
    result = parse_history(html, NOW)
    assert [item["registration"] for item in result] == ["AB12CDE", "CD34EFG"]
    assert result[0] == {
        "permit": "PERMIT42", "location": "Example Street, Leeds", "registration": "AB12CDE",
        "name": "Example Guest", "starts_at": "2026-12-02T12:05:00+00:00",
        "ends_at": "2026-12-02T23:59:00+00:00", "upcoming": False,
    }
    assert result[1]["upcoming"] is True


@pytest.mark.parametrize("html", [
    page(row("Wednesday 02/12/2026 12:05", "Wednesday 02/12/2026 23:59"), header=HEADER.replace("Registration", "Vehicle")),
    page(row("wrong date", "Wednesday 02/12/2026 23:59")),
    page(row("Wednesday 02/12/2026 12:05", "Wednesday 02/12/2026 23:59").replace('id="registration-number"', 'id="other"')),
])
def test_history_rejects_unverifiable_rows(html):
    with pytest.raises(UnexpectedPage):
        parse_history(html, NOW)


def test_history_rejects_redirect_without_following_it():
    class Response:
        status = 302
        async def __aenter__(self): return self
        async def __aexit__(self, *_): return False

    class Session:
        def request(self, method, url, **kwargs):
            assert method == "GET"
            assert url == "https://visitor.paysmarti.co.uk/LeedsCC/History"
            assert kwargs["allow_redirects"] is False
            return Response()

    with pytest.raises(UnexpectedPage):
        asyncio.run(fetch_history(Session(), NOW))
