# Permit renewal, saved registrations, and booked sessions

## Intent

Keep the Paysmarti Visitor card usable when a visitor permit is renewed. Choose the permit in Home Assistant's integration Configure page, keep saved registration choices responsive, and show bookings already present in Paysmarti, including sessions created outside Home Assistant.

## Goals

- The Configure page lists the account's currently available visitor permits and selects one for new bookings. The card has no permit control.
- A changed permit label can be replaced in Configure even when the integration entry cannot finish loading with its former label. The selected permit and street are verified against live Paysmarti forms before saving.
- The card shows saved registration choices promptly when a recent in-memory copy exists and visibly indicates a live refresh. A cold load also shows progress.
- A table below the booking controls shows all current and upcoming sessions returned for the account by Paysmarti History, regardless of where each was created. Sessions that have ended are omitted. Show registration, visitor name if available, permit, location, start, and end in local time.
- A confirmed booking refreshes the bookings table. Saving a new registration makes it available without an unnecessary second fetch.

## Constraints and failure behavior

- Use the existing Home Assistant integration, Python session, response actions, and plain JavaScript card. No new dependency or browser storage.
- Configuration remains scoped to the one configured account. Keep credentials and all fetched data out of logs and diagnostics. Saved registrations, session details, and booking history live in memory and are discarded on entry unload or restart.
- Do not use or retain authentication cookies or verification tokens from the supplied HAR. The History page structure in that capture is reference material only; test fixtures must contain invented values.
- Keep the booking journal and its unknown-outcome behavior. A failed History read must show a separate table error and must not imply a booking failed or cause an automatic booking retry.
- If the History page's expected table or dates cannot be verified, fail the History read visibly instead of showing incomplete or misleading rows. Do not perform cancellation or amendment from the table.

## Approaches

1. **Chosen: integration Configure page plus account-scoped memory cache.** Fetch permit choices during Configure using a fresh login, save the selected permit and street, reload the entry, and have the card use account-scoped response actions for saved registrations and History. A recent memory copy makes repeated card loads fast. This keeps permit selection away from the widget and uses the existing account boundary. It needs changes in configuration, services, parsing, and UI.
2. **Card permit selector and browser cache.** This would keep the setup flow smaller, but every dashboard card would need to manage permit selection and browser persistence of account data. It conflicts with the requested simple widget.

## Configuration flow

The options flow opens with the existing Save new vehicle toggle and a permit choice. It logs in using the configured credentials, reads the live permit forms without requiring the old permit label, and presents current choices even if the integration runtime is unavailable. The current permit is preselected only if its label still uniquely exists. The user chooses a permit; if its street choices are ambiguous, a following Configure step asks for the street. On save, the flow verifies the chosen permit and street against the fresh forms, updates the config entry, and reloads it. A login failure shows a clear error and leaves the old configuration intact. Existing entries need no migration. Reauthentication checks credentials independently of an obsolete permit label so a renewal does not masquerade as a credential failure.

## Saved registrations

Keep a per-entry in-memory snapshot with a short freshness period. `list_saved_registrations` returns that snapshot immediately when available, together with a freshness indicator; an explicit refresh path obtains the current form. The card renders cached choices immediately, starts a live refresh, and shows a small spinner beside the saved registration field until it completes. On a cold load, the spinner stays visible while choices load. A refresh error leaves previously shown choices visible and reports that they may be stale. Booking still revalidates the selected saved vehicle against Paysmarti before submission. Reuse any successful post-save list fetch to update the snapshot and avoid another immediate list fetch. Permit changes discard the snapshot.

## Booked sessions

Add a read-only, entry-targeted response action for `/LeedsCC/History`. Read with the authenticated account session, reject redirects and unexpected responses, and parse only rows in the Booked sessions table. Require the expected columns and parse Paysmarti's day-first timestamps as Europe/London local times. Include rows whose end is after the current time; mark sessions starting later as upcoming. Preserve rows from every permit shown by the History page. A controlled refresh fetches current data when the card loads or after a confirmed booking, with a short in-memory freshness period for repeated card loads. The card renders an accessible table beneath the booking result, with loading, empty, and error states. The History action returns only fields needed for display and never sends page HTML or tokens to the browser.

## Builder decisions

- Pick a modest cache lifetime and refresh button behavior that avoids needless network calls while keeping the table and dropdown reasonably current.
- Use the existing card style and Home Assistant theme variables for the table and spinner. Make the table usable on narrow screens.
- Choose a stable internal representation for session rows and enforce safe output formatting in the card.
- Add focused parser, configuration, service, and card tests with synthetic data. Verify existing booking and journal behavior alongside the new flows.
