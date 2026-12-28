# Belleprose analysis

Review notes for future work on Belleprose (GNOME Shell extension + Python D-Bus
service). Entries are shovel-ready: each names the file, the problem and a suggested
approach. Items already in review are listed at the top so they are not duplicated.
Entry numbers are stable references; numbers omitted below are covered by open PRs.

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
- PR #6 `mistral-5-flash/cache-keyring-lookups` — coalesce concurrent Secret Service
  lookups of one slot into a single `secret-tool` call; nothing is retained between
  calls, so keys replaced or removed in another process stay fresh (revised twice after
  review: the first version's process-lifetime cache could serve stale or empty keys
  indefinitely across processes; the second round keeps `operation` in scope in `_run`
  so the clear-missing-key error-path change merges cleanly, and retries lookups that
  started during an in-process store/clear instead of delivering a possibly stale
  result after the write returns)
- PR #7 `mistral-5-flash/prefs-shortcuts-row` — retitle the misleading "Review
  suggestions" row to "Keyboard shortcuts" and drop the duplicate header-bar button
- PR #8 `mistral-5-flash/underline-hit-area` — enlarge the 3 px underline click target
  to 12 px while keeping the visible line identical
- PR #9 `mistral-large-4/apply-all` — Apply-all action (`engine.apply_all` +
  `Service.action("apply_all")` + All button in the card); covers #8 below
- PR #10 `mistral-large-4/scope-selection-message` — a selection reaching past the
  ±1250-char read window now reports "Select a shorter passage" instead of the
  misleading 1,200-character limit
- PR #11 `mistral-large-4/more-typos` — 13 more unambiguous misspellings in the offline
  typo table (collegue, wich, …); valid/variant words like "calender", "publically"
  and "supercede" are deliberately excluded with negative tests
- PR #12 `mistral-large-4/card-details` — kind chip (Spelling/Grammar/Model/Rewrite),
  "n / m" counter and struck-through original in the suggestion card; complements #23
- PR #13 `mistral-large-4/preferences-menu-about` — hamburger menu with About dialog
  and reset-to-defaults; the shortcuts-row rename is also covered by PR #7
- PR #14 `mistral-large-4/settings-mtime-gate` — the 450 ms settings poll now stats the
  file and re-reads only on mtime change; the field-snapshot/extents part of #3 below
  remains open
- PR #15 `swe-2-1/sentence-start-scope` — caret at the first character after sentence
  boundary whitespace selects the following sentence for model checks
- PR #16 `swe-2-1/preserve-repeat-whitespace` — repeated-word corrections preserve
  surrounding whitespace and paragraph structure instead of collapsing it
- PR #17 `swe-2-1/sensitive-field-labels` — sensitive-field detection covers passkeys,
  card verification codes, security/verification codes, 2FA and SSN labels
- PR #18 `swe-2-1/clear-missing-key` — removing an already-absent Secret Service key is
  treated as success while locked-keyring errors still fail
- PR #19 `swe-2-1/spelling-capitalization` — spelling replacements copy the input word's
  capitalization when dictionaries return lowercase suggestions
- PR #20 `swe-2-1/markdown-fences` — deliberately protect backtick/tilde fenced code,
  including four-marker and unclosed trailing fences
- PR #21 `swe-2-1/cache-settings` — one-entry thread-safe settings cache keyed by path,
  inode, mtime and size; overlaps PR #14 and should be compared with it before either is
  merged
- PR #22 `swe-2-1/overlay-usability` — larger invisible underline hit target, kind label
  and count-aware badge accessibility; overlaps parts of PR #8 and PR #12 and should be
  reconciled with them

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
24. **Settings-cache tradeoff (competing implementations in review)** — the service
    re-reads and re-validates `settings.json` on every poll and field access, but the
    gain is sub-millisecond and settings freshness is privacy-relevant (consent
    revocation must propagate immediately). PR #14 gates rereads on mtime, while PR #21
    caches by path, inode, mtime and size with a thread lock. Compare them carefully and
    keep at most one; the broader field-snapshot/extents polling in #3 remains open, and
    a `GFileMonitor` with a slow fallback is still the cleaner long-term design.

### Checked and cleared (do not report as bugs)

- `preferences.py` `extension_status()` uses `.unpack()[0]` on the `GetExtensionInfo`
  reply. Verified against the GNOME Shell 49 introspection XML
  (`data/dbus-interfaces/org.gnome.Shell.Extensions.xml`): the method has a single
  `a{sv}` out-arg, so `[0]` is the info dict and `state` (1 = ACTIVE) is present.
- The AT-SPI apply path (`engine.apply()`) inserts before deleting and verifies
  intermediate contents; stale-revision checks guard every D-Bus action; method calls
  are restricted to the Shell bus owner.

## Additional findings (mistral-large-4 review)

Unique entries from a third, independent review pass (full notes were kept in the
reviewer's tmp.md). Entries that duplicate the numbers above are cross-referenced
rather than repeated; nothing above was removed.

25. **Card width vs. placement width mismatch (minor, visual)** —
    `extension/extension.js` `_draw()` sets `card.width = min(366*scale, …)` but then
    positions the card using `card.get_preferred_width(-1)[1]` (natural width). On narrow
    work areas the forced width and the placement width disagree. Fix: clamp the natural
    width and use the same value for `set_position`.
26. **Offline rules do not span newlines** — `belleprose/rules.py`: the a/an article and
    space-before-punctuation patterns match `[ \t]+` only, so "a\napple" and
    "Hello \n, world" produce no edit. Probably deliberate to avoid joining lines;
    either document it or extend the patterns where safe.
27. **Foreign short words get English contraction false positives when only English
    dictionaries are enabled** — `rules.check("ich bin im haus")` suggests "I'm".
    The `known_elsewhere` guard only helps when a non-English dictionary is selected.
    Known limitation (README already warns local grammar can misread other languages);
    no cheap fix without risking English corrections. A future medium-effort mitigation is
    dominant-language detection per paragraph/sentence, suppressing English-only grammar
    there while still allowing spelling checks in the user's selected dictionaries.
28. **Badge hidden when every suggestion has a visible underline** — `extension.js`
    `_draw()` returns early when `count === items.length` and the popup is closed, so
    the underlines are the only cue. By design (the badge covers fields without rects);
    a "badge-only" settings toggle is listed under ideas below.
29. **Suggestion kind was only encoded in underline color** — the card did not say
    whether an item is Spelling/Grammar/Model/Rewrite, and cycling showed no position.
    Covered by PR #12 (kind chip + "n / m" + strikethrough original).
30. **Scope error copy for out-of-window selections** — `Snapshot.scope()` raised
    "Select up to 1,200 characters." for selections that merely stick out of the read
    window. Covered by PR #10.
31. **More offline typo coverage** — the curated `_TYPOS` table missed common
    misspellings. Covered by PR #11 (16 entries, with a "sandwich"-vs-"wich" guard test).

## Additional findings (swe-2-1 review)

Entries implemented by this pass are listed only under “In review” above. Entries that
turned out to duplicate concurrent work are cross-referenced there rather than repeated.

32. **Deletion corrections cannot be represented** — `belleprose/model.py` `parse()`
    rejects empty replacements and `belleprose/engine.py` `apply()` also rejects them, so
    even a correct “remove this extra word/punctuation” model edit is impossible. The
    insert-before-delete invariant is valuable, so do not simply allow empty replacements:
    design a separate deletion-only path that verifies the exact target, deletes once and
    verifies the result, with tests for refused/truncated host edits.
33. **In-flight model work is not cancellable** — `model.send()` checks cancellation only
    before the request. Because the service has one model worker, a stale network request
    can block newer requests until the 25 s timeout (and a keyring call can block longer).
    Introduce generation-aware cancellation that closes the active connection, or use a
    cancellable HTTP client; at minimum check cancellation again before parsing/using a
    response.
34. **Suggestion limits are silent** — the spelling scan stops after 12 suggestions and
    `Service.complete()` keeps only the 8 nearest edits. Users cannot tell whether more
    issues exist. Carry `total`/`truncated` metadata in the update payload and show a
    quiet “+n more” affordance or add paging.
35. **Protected-region heuristics remain uneven** — `belleprose/rules.py` protects double
    and curly quotes but not single-quoted quotations; inline-backtick matching can span
    lines, and broad slash-containing tokens can protect more prose than intended. PR #20
    covers fenced blocks only. Add focused regression cases before tightening these
    heuristics; stay conservative rather than building a broad parser.
36. **Wrapped ranges still get incomplete underlines** — `Field.rect()` falls back to the
    first character when a range crosses lines. Proper line fragments need multiple
    geometry spans, but naive per-character AT-SPI calls would worsen the 450 ms polling
    cost. Cache geometry or compute detailed fragments only for the open/selected item.
37. **Shell update payloads are not shape-checked** — `extension/extension.js` calls
    `JSON.parse()` and then trusts `state.items`. A malformed payload should not throw in
    the Shell main loop even though the service is the expected sender. Wrap parsing in
    `try`/`catch` and validate the small schema before updating state.
38. **Exclusion picker has no empty state** — filtering installed apps in
    `preferences.py` can leave a blank boxed list, and “Exclude exact name” uses different
    vocabulary from the surrounding “app ID” copy. Add a visible no-matches/loading state
    and use one precise term.
39. **Provider setup errors are not actionable enough** — authentication, quota, offline
    server, missing model and model-not-capable failures mostly collapse into generic
    messages. Map common HTTP/provider responses to recovery copy and add local-server
    setup guidance for Ollama/llama.cpp without auto-downloading anything.
40. **First-run setup is not guided** — the user must infer enable → save → possibly sign
    out/in → use Super+Alt+P. Add a compact status/checklist near the top of preferences
    while keeping the expert settings visible; do not turn the window into a wizard.
41. **Small application icons are illegible** — the detailed quill artwork collapses into
    a pale-green blob at 16–32 px. Create simplified small-size assets with a stronger
    silhouette, less border/filigree and verified contrast in Activities; do not simply
    downscale the large artwork.
42. **Investigate AT-SPI object identity before changing it** — `Service.event()` compares
    Python wrapper objects. If pyatspi can create distinct wrappers for one accessible,
    typing may reset field state unnecessarily; if wrappers are stable, the current code is
    fine. Instrument on GNOME/Linux before choosing a stable accessible key.
43. **Repeated unknown words retrigger spelling work** — names and technical terms are the
    words most likely to be absent from dictionaries and to repeat. A bounded per-settings
    memoization layer for dictionary `check`/`suggest` would reduce Hunspell work,
    especially because caret movement rescans text. It must invalidate whenever selected
    dictionaries or settings change.
44. **Host-editor integration is architecturally limited** — a Shell overlay cannot join
    application context menus or native proofreading UI. An optional GTK input method/module
    or editor plugins would be a much better long-term integration, but it is a separate
    architecture rather than a quick extension patch.
45. **Explicit Save semantics need clearer in-place feedback** — grouping provider consent,
    keyring writes and extension activation behind Save is reasonable, but users should be
    told that the group is atomic and see progress/success near the Save button. Preserve
    explicit Save; improve copy rather than switching to implicit writes.

### Ideas (delight and convenience, not yet picked)

- Badge-only mode: hide the underlines and keep the count badge (settings flag +
  extension check) for users who find squiggles noisy.
- In-app editable shortcuts: write the extension gsettings schema from the preferences
  window (Shell hot-reloads `Main.wm` bindings on schema changes); today the shortcuts
  dialog only points to GNOME Settings.
- Accent-color adoption for the Apply button, badge and selected underline via
  `@accent_bg_color`/`@accent_fg_color` (GNOME 46+); PR #4 covers light/dark only.
- Show which dictionary produced a spelling suggestion (e.g. "per de_DE") in the card
  reason when several dictionaries are enabled.
- Wavy squiggle underlines (repeating-linear-gradient) instead of a solid bar.
- Brief badge pulse when new suggestions arrive; tiny "Applied" confirmation after a
  successful Apply.
- Character-level diff highlighting inside the card (related to #23).
- Custom rewrite instructions alongside the four fixed styles, with prompt-injection and
  privacy copy reviewed before exposing the field.
- Quiet writing mode: show only spelling while drafting, then offer a deliberate grammar
  review pass.
- Transient per-field review trail (“n applied, n ignored”) that disappears with focus and
  never persists prose.
- A subtle draw-on ink animation for newly appearing underlines, under 150 ms and fully
  disabled by reduced-motion settings.
- Try side placement for the suggestion card when there is empty space, so it covers less
  of the paragraph being edited.
- If PR #12's strikethrough is not enough, add quiet “Current” and “Suggestion” captions
  rather than relying on color/typography alone.
- Give the card a restrained Belle Époque/quill accent or refined typographic hierarchy so
  it feels crafted rather than generic; do this only after correctness and accessibility
  work, and never let ornament compete with the correction.

### Checked and cleared by this pass (do not report as bugs)

- Local checking is fast enough to be stutter-free: measured `rules.check()` ≈ 1.3 ms
  and `engine.local()` ≈ 2 ms on a full 2500-char window, behind a 380 ms debounce.
- Scrolling does not stale the underlines: `Service.refresh()` republishes when the
  recomputed rects change the payload, so positions update within 450 ms.
- `Field.insert()` passing the UTF-8 byte length to AT-SPI `insert_text` is correct;
  offsets stay character-based.
- The empty-payload re-send in `Service.publish()` is self-limiting (see #16).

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
