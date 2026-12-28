# Belleprose analysis

Review notes for future work on Belleprose (GNOME Shell extension + Python D-Bus
service). Entries are shovel-ready: each names the file, the problem and a suggested
approach. Items already in review are listed at the top so they are not duplicated.

## In review (open PRs, not yet merged)

- PR #2 `mistral-5-nano/article-word-lists` — fix a/an suggestions for sound-based word
  exceptions (eucalyptus, unity, honorary, hourly, ...)
- PR #3 `mistral-5-nano/async-extension-status` — stop the preferences window blocking on
  the Shell D-Bus call when opened
- PR #4 `mistral-5-nano/light-color-scheme` — suggestion card follows the system
  light/dark color scheme
- Draft #1 `fix/combining-mark-edits` — preserve decomposed letters in local corrections
- PR #5 `mistral-5-flash/always-ignored-words` — persistent "Always ignored words" list
  (settings field + engine filter + preferences UI); covers the personal-dictionary half
  of #7 below
- PR #6 `mistral-5-flash/cache-keyring-lookups` — cache Secret Service lookups per
  provider slot instead of spawning `secret-tool` on every model request
- PR #7 `mistral-5-flash/prefs-shortcuts-row` — retitle the misleading "Review
  suggestions" row to "Keyboard shortcuts" and drop the duplicate header-bar button
- PR #8 `mistral-5-flash/underline-hit-area` — enlarge the 3 px underline click target
  to 12 px while keeping the visible line identical

## Bugs and correctness

1. **Sentence scope at whitespace boundaries** — `belleprose/engine.py`,
   `Snapshot.scope()`: with the caret exactly at the end of sentence-ending whitespace
   (e.g. right after `Hi. `), the BOUNDARY loop selects the *previous* sentence instead of
   the one starting at the caret. Suggested fix: when `boundary.end() == cursor` and the
   gap is whitespace-only, treat the caret as starting the next sentence (set
   `start = boundary.end()` and keep scanning for `end`). Add tests in
   `tests/test_engine.py` for caret positions at and around `. ` boundaries.

## Performance

2. **`engine.apply()` blocks the service main loop** — `belleprose/engine.py` `apply()`
   runs on the GLib main context (via `Service.action()`), sleeps up to ~0.25 s total in
   `wait_for()` and does several synchronous AT-SPI round trips per `matches()` call.
   During Apply the service cannot process AT-SPI events or publish updates. Suggested
   fix: submit apply to the `local` worker thread (`Service.work["local"]`) and complete
   via `GLib.idle_add`, keeping the existing revision checks so stale applies are dropped.
3. **`Service.refresh()` polls every 450 ms** — `belleprose/service.py`: re-reads
   `settings.json` from disk, and while suggestions are shown re-reads the full field
   snapshot plus recomputes every edit's character extents (~24 synchronous AT-SPI calls
   per publish). The extent recompute is what keeps underlines in sync while scrolling, so
   cache carefully. Suggested fix: replace the settings poll with a `GFileMonitor` on
   `config.PATH` (keep a slow fallback poll).
4. **Extension redraws everything on window moves** — `extension/extension.js` `_draw()`
   destroys and rebuilds all actors on every `Update` and on every window
   `position-changed`/`size-changed`. Suggested fix: during window moves, reposition the
   existing actors instead of rebuilding them.

## UX and features

5. **Undo after Apply** — the card closes after a change is applied. Keep the last applied
   edit in the service and offer an "Undo" action that runs the reverse edit through the
   same verified insert/delete path (`engine.apply()`).
6. **Reading-order cycling** — `Service.complete()` sorts edits by caret distance, so
   Super+Alt+P jumps around the text. Suggested fix: send items in reading order (by
   `start`) plus a `focus` index of the edit nearest the caret; the extension uses it as
   the initial `_index` on revision change. Keeps "closest first" while cycling in reading
   order. Update the README shortcut description accordingly.
7. **Ignore-all / personal dictionary** — "Ignore" lasts only until focus changes. Add an
   "ignore all occurrences in this field" action and/or `enchant` personal-dictionary
   storage for repeated misspellings.
8. **Apply all** — apply all non-overlapping suggestions in one action; re-snapshot between
   applies because offsets shift.
9. **i18n** — no gettext anywhere; all UI strings are English-only despite dictionary
   support for de/fr/es/it. Add a gettext domain and mark strings in `preferences.py`,
   `service.py` messages and `extension.js`.
10. **Manual check with provider "off"** — Super+Alt+C reports "Choose a language model in
    Belleprose settings." even though local suggestions exist. Consider falling back to a
    local check or clearer copy.
11. **Card button focus** — card buttons are `can_focus: false`; keyboard users rely on
    global shortcuts. Consider focusable buttons for accessibility.

## Visual and delight

12. **Pause indicator** — while checking is paused (Super+Alt+B) only a transient message
    appears. Consider a small persistent "paused" badge.
13. **Shortcut hints in the card** — small kbd hints near Apply/Ignore/Next.

## Additional findings (mistral-5-flash review)

Unique entries from a second, independent review pass. Entries that duplicate the
numbers above are cross-referenced rather than repeated; nothing above was removed.

14. **Orphaned API key on failed save** — `belleprose/preferences.py` `Preferences.run()`:
    the new key is stored in the keyring *before* `config.save(prefs)`; if the save then
    fails, the key remains for a provider that was never configured. Store after a
    successful save, or clear the key on failure.
15. **Uninitialized service state (minor)** — `belleprose/service.py`
    `Service.__init__` never sets `self.message` / `self.opened`; every read is currently
    dominated by an earlier assignment in `reset()`/`publish()`, but `refresh()` reads
    them whenever edits are non-empty. Initialize both in `__init__` to remove the
    call-ordering dependency.
16. **Redundant empty publishes (trivial)** — `Service.publish()` sets
    `last_update = None` for payloads without items or message, so identical empty
    updates are re-emitted. Harmless; tidy-up only.
17. **App picker builds every row up front** — `belleprose/preferences.py`
    `choose_app()` creates an `Adw.ActionRow` (with icon) for every installed
    application before the dialog opens; on systems with hundreds of apps the dialog can
    hitch. Populate lazily or cap the initial list. (Performance.)
18. **Model picker ignores text scaling (minor)** — `belleprose/model_picker.py` uses
    fixed pixel sizes (260 px wide popover, 230 px max list height) that do not follow
    the GTK text-scaling factor.
19. **"Never" button on the suggestion card** — follow-up to PR #5: add the displayed
    word to the always-ignored list without opening settings. Needs a service action
    that writes `settings.json` (a new write path; an open preferences window could
    clobber the change on its next Save) plus an extension button.
20. **"Check whole field" action** — model checks are limited to the selection or the
    sentence at the caret (≤ 1,200 characters); a deliberate, chunked whole-field check
    would help long documents.
21. **Quick "Exclude this app" from the popup** — one click on the card to add the
    current app to Excluded apps.
22. **Built-in demo field in the preferences window** — let users experience suggestions
    without switching apps; requires bypassing the self-exclusion in
    `Settings.allows()` for that one field.
23. **Character-level diff in the card** — highlight what changed between the original
    and the proposal instead of stacking two plain texts; especially useful for
    rewrites.
24. **Considered and deferred: an mtime cache for `config.load()`** — the service
    re-reads and re-validates `settings.json` on every poll and field access, but the
    gain is sub-millisecond and settings freshness is privacy-relevant (consent
    revocation must propagate immediately). The `GFileMonitor` approach in #3 is the
    better fix; a plain cache adds risk where the payoff is small.

### Checked and cleared (do not report as bugs)

- `preferences.py` `extension_status()` uses `.unpack()[0]` on the `GetExtensionInfo`
  reply. Verified against the GNOME Shell 49 introspection XML
  (`data/dbus-interfaces/org.gnome.Shell.Extensions.xml`): the method has a single
  `a{sv}` out-arg, so `[0]` is the info dict and `state` (1 = ACTIVE) is present.
- The AT-SPI apply path (`engine.apply()`) inserts before deleting and verifies
  intermediate contents; stale-revision checks guard every D-Bus action; method calls
  are restricted to the Shell bus owner.

## Invariants to preserve (reviewed and currently solid)

- D-Bus `Window`/`Action` methods are restricted to the Shell bus owner; `Update` signals
  go only to that owner.
- HTTPS is required for remote providers; requests never follow redirects or use proxies;
  endpoints are validated (no userinfo, query or fragment); API keys are scoped to
  provider + endpoint in the Secret Service.
- `PRIVATE` pattern and sensitive-field checks run before any model request; the system
  prompt tells the model to treat supplied text as untrusted.

## Verification limits

- `service.py`, `preferences.py` and `extension.js` have no unit tests (they need GI,
  AT-SPI or GNOME Shell); the 10 AT-SPI tests in `tests/test_desktop.py` only run on
  Linux. CI (`.github/workflows/release.yml`) runs only on release tags, so pull requests
  get no automated checks.
