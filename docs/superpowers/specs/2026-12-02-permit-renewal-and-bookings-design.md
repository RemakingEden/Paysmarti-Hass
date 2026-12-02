# Permit renewal, saved registrations, and booked sessions

## Intent

Keep the Paysmarti Visitor card usable when a visitor permit is renewed. Choose the permit in Home Assistant's integration Configure page, keep saved registration choices responsive, and show bookings already present in Paysmarti, including sessions created outside Home Assistant.

## Goals

- The Configure page lists the account's currently available visitor permits and selects one for new bookings. The card has no permit control.
- A changed permit label can be replaced in Configure even when the integration entry cannot finish loading with its former label. The selected permit and street are verified against live Paysmarti forms before saving.
- The saved registration picker and bookings table show cached data immediately when available, then each shows a spinner while updating in the background. Loading or refreshing either does not disable Book. A cold load shows progress while data arrives.
- The picker is populated from integration setup, including before the first card open after a Home Assistant restart. The table below the booking controls shows all current and upcoming sessions returned for the account by Paysmarti History, regardless of where each was created. Sessions that have ended are omitted. Show registration, visitor name if available, permit, location, start, and end in local time.
- A confirmed booking refreshes the bookings table. Saving a new registration makes it available without an unnecessary second fetch. Neither refresh delays the confirmed booking result.

## Constraints and failure behavior

- Use the existing Home Assistant integration, Python session, response actions, and plain JavaScript card. No new dependency or browser storage.
- Configuration remains scoped to the one configured account. Keep credentials and all fetched data out of logs and diagnostics. Saved registrations, session details, and booking history live in memory and are discarded on entry unload or restart.
- Do not use or retain authentication cookies or verification tokens from the supplied HAR. The History page structure in that capture is reference material only; test fixtures must contain invented values.
- Keep the booking journal and its unknown-outcome behavior. A failed History read must show a separate table error and must not imply a booking failed or cause an automatic booking retry.
- If the History page's expected table or dates cannot be verified, fail the History read visibly instead of showing incomplete or misleading rows. Do not perform cancellation or amendment from the table.

## Approaches

1. **Chosen: integration Configure page plus account-scoped memory cache.** Fetch permit choices during Configure using a fresh login, save the selected permit and street, reload the entry, and have the card use account-scoped response actions for saved registrations and History. Populate saved choices from the Step One form already read during integration setup, so the first card open has them too. Return cached data first for both lists, then update them in the background with visible progress. This keeps permit selection away from the widget and uses the existing account boundary. It needs changes in configuration, services, parsing, and UI.
2. **Card permit selector and browser cache.** This would keep the setup flow smaller, but every dashboard card would need to manage permit selection and browser persistence of account data. It conflicts with the requested simple widget.

## Configuration flow

The options flow opens with the existing Save new vehicle toggle and a permit choice. It logs in using the configured credentials, reads the live permit forms without requiring the old permit label, and presents current choices even if the integration runtime is unavailable. The current permit is preselected only if its label still uniquely exists. The user chooses a permit; if its street choices are ambiguous, a following Configure step asks for the street. On save, the flow verifies the chosen permit and street against the fresh forms, updates the config entry, and reloads it. A login failure shows a clear error and leaves the old configuration intact. Existing entries need no migration. Reauthentication checks credentials independently of an obsolete permit label so a renewal does not masquerade as a credential failure.

## Saved registrations

Keep a per-entry in-memory snapshot. The integration already reads Paysmarti's Step One form during setup; extract its saved registrations there and populate the snapshot without another network request. `list_saved_registrations` returns that snapshot immediately when available. The card then requests a live refresh in the background and shows a spinner beside the picker until it finishes. Its cached choices remain selectable and Book stays enabled. On a cold load without a snapshot, show the spinner while the list loads, but allow booking a typed new registration. A refresh error leaves previously shown choices visible and reports that they may be stale. Booking revalidates a selected saved vehicle against the current Step One form before submission and avoids an extra duplicate list fetch. After a successful save, update the snapshot through the read path without delaying the booking result or making a second identical fetch. Permit changes discard the snapshot.

## Booked sessions

Add a read-only, entry-targeted response action for `/LeedsCC/History`. Read with an authenticated account session without holding the booking lock, reject redirects and unexpected responses, and parse only rows in the Booked sessions table. Require the expected columns and parse Paysmarti's day-first timestamps as Europe/London local times. Include rows whose end is after the current time; mark sessions starting later as upcoming. Preserve rows from every permit shown by the History page. Keep the parsed table in the same kind of per-entry memory cache as saved registrations, filtering out sessions that have ended even when serving an older snapshot. On card load, show cached rows immediately and start a background refresh with a table spinner; a confirmed booking triggers another refresh without delaying its result. A slow History read must not block Book. The card renders an accessible table beneath the booking result, with loading, empty, and error states. The History action returns only fields needed for display and never sends page HTML or tokens to the browser.

## Builder decisions

- Choose a short refresh throttle, request deduplication, and Refresh button behavior to avoid duplicate network calls if multiple cards open. Both data sets still visibly update after showing cached data.
- Use a separate authenticated read session, or another safe mechanism, for background reads so their network waits never hold the booking lock. Keep that session account-scoped and discard its cookies on unload.
- Use the existing card style and Home Assistant theme variables for the table and spinner. Make the table usable on narrow screens.
- Choose a stable internal representation for session rows and enforce safe output formatting in the card.
- Add focused parser, configuration, service, and card tests with synthetic data. Verify existing booking and journal behavior alongside the new flows.
