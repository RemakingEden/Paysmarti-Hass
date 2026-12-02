# Permit Renewal and Booked Sessions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore booking after permit renewal and make cached saved vehicles and live Paysmarti sessions usable from the card without blocking Book.

**Architecture:** The options flow discovers permits independently of the loaded runtime, then updates and reloads the entry. The runtime owns per-account caches; a separate read session refreshes saved vehicles and History without the booking lock. The card renders cached data first and launches visible background refreshes.

**Tech Stack:** Home Assistant config entries and response actions, Python 3, aiohttp, Beautiful Soup, vanilla JavaScript custom element, pytest, jsdom.

**Spec:** `docs/superpowers/specs/2026-12-02-permit-renewal-and-bookings-design.md`

## Global Constraints

- Use the existing integration and card; add no dependency or browser storage.
- Keep credentials, verification tokens, page HTML, registrations, and booking rows out of logs and diagnostics.
- Use synthetic fixtures; never store the supplied HAR or its cookies.
- Preserve the booking journal and unknown-outcome behavior; refresh failures cannot trigger a booking retry.
- Reject unexpected History structure, dates, redirects, and hosts without showing partial data.

## Review Focus

- Renewed permit label absent while entry is unavailable: Configure still offers live permits (Task 2 test).
- Cached registration removed on Paysmarti: picker remains usable during refresh, but booking revalidates and rejects stale choice (Tasks 3 and 4 tests).
- History row expires while cached: response and card omit it before refresh (Tasks 1 and 4 tests).
- Background read is slow or fails: Book remains clickable and unaffected (Tasks 3 and 4 tests).
- Two cards refresh simultaneously: one read per data type, with independent cache results (Task 3 test).

---

### Task 1: Parse History and Saved Vehicles

**Files:** Create `custom_components/paysmarti_visitor/history.py`; modify `custom_components/paysmarti_visitor/discovery.py`; create `tests/test_history.py`; modify `tests/test_discovery.py`.

**Interfaces:** `parse_history(html: str, now: datetime) -> list[dict]` returns permit, location, registration, name, starts_at, ends_at, upcoming; `fetch_history(session, now: datetime) -> list[dict]` reads only trusted `/LeedsCC/History`; `discover_context_with_vehicles(session, expected_permit, expected_street) -> tuple[BookingContext, list[VehicleOption]]` reuses the Step One response; existing `discover_context` remains compatible.

- [ ] Add failing synthetic History tests for active, upcoming, expired, missing columns, bad dates, redirects; add discovery test that setup extracts vehicles from its existing Step One response.
- [ ] Run `pytest tests/test_history.py tests/test_discovery.py -q` and confirm new tests fail.
- [ ] Implement the parser and shared saved vehicle extraction, preserving strict form validation.
- [ ] Run those tests and confirm pass; commit Task 1.

### Task 2: Configure Renewed Permit

**Files:** Modify `custom_components/paysmarti_visitor/config_flow.py`, `custom_components/paysmarti_visitor/strings.json`, `custom_components/paysmarti_visitor/translations/en.json`, `tests/test_config_flow.py`.

**Interfaces:** Options flow obtains live `PermitOption` choices from a fresh login independent of runtime and stored permit label, then validates selected permit and street before updating entry data and reloading. Preserve `enable_save_new`. Reauthentication checks credentials without demanding the old permit.

- [ ] Add failing tests for an unavailable entry with an obsolete permit, ambiguous streets, failed login leaving data intact, and reauth with a changed permit.
- [ ] Run `pytest tests/test_config_flow.py -q` and confirm new tests fail.
- [ ] Implement the options steps, entry update and reload, translation strings, and session cleanup.
- [ ] Run tests and confirm pass; commit Task 2.

### Task 3: Per-Entry Read Caches and Response Actions

**Files:** Modify `custom_components/paysmarti_visitor/__init__.py`, `custom_components/paysmarti_visitor/services.py`, `custom_components/paysmarti_visitor/services.yaml`, `tests/test_services.py`, `tests/test_init.py`.

**Interfaces:** Runtime contains saved vehicles and History snapshots plus a separate authenticated read session and per-data-type refresh tasks. `list_saved_registrations` and new `list_booked_sessions` return cached data quickly; each accepts `refresh: bool` to request a live update. Results indicate `updating`; refresh tasks deduplicate. Expired History rows are filtered at response time. Booking uses one current Step One verification and updates saved cache after a confirmed save without delaying its receipt.

- [ ] Add failing tests for setup cache warming, cached response speed, concurrent refresh deduplication, History expiry, read failure retaining snapshot, booking without a redundant saved-list fetch, and unload cleanup.
- [ ] Run `pytest tests/test_services.py tests/test_init.py -q` and confirm new tests fail.
- [ ] Implement account-scoped cache and read path, response actions, refresh task lifecycle, and booking adjustment. Keep reads independent of booking lock.
- [ ] Run tests and confirm pass; commit Task 3.

### Task 4: Card Cache and Table

**Files:** Modify `custom_components/paysmarti_visitor/frontend/paysmarti-visitor-card.js`, `tests_frontend/card.test.js`.

**Interfaces:** Card first renders cached response from both actions, then requests `refresh: true` and polls or receives completion without blocking Book. Each section shows a spinner while updating. Bookings table displays current and upcoming rows with accessible loading, empty, and error states; booking success triggers History refresh.

- [ ] Add failing jsdom tests for immediate cached picker and table, both spinners, Book enabled during refresh, expired cached rows, stale request generation, and booking success refresh.
- [ ] Run `npm test -- --runInBand` or the repository's supported `npm test` command and confirm new tests fail.
- [ ] Implement card state, refresh controls, table rendering, and scoped errors using DOM text nodes.
- [ ] Run frontend tests and confirm pass; commit Task 4.

### Task 5: End-to-End Verification and Documentation

**Files:** Modify `README.md` and any tests or translations revealed by integration verification.

**Interfaces:** Document Configure permit selection, cached refresh behavior, and table scope.

- [ ] Run `pytest -q`, `npm test`, and any repository lint or syntax checks; resolve failures.
- [ ] Review the diff for token leaks, actual user data, and unrelated changes; verify no HAR was saved.
- [ ] Update README and commit; report what was tested and any live-site limit.
