# Belleprose analysis

Review notes for future work on Belleprose (GNOME Shell extension + Python D-Bus
service). Entries are shovel-ready: each names the file, the problem and a suggested
approach. Entry numbers are stable references; missing numbers are done.

## Decided on 2026-12-29

PRs #1 to #30 were reviewed together. No PR is open. These were closed on purpose; please
do not propose them again without a new reason:

- #4 (light and dark card from fixed colours) — the card uses the Shell's own classes (#29).
- #6 (one keyring lookup for concurrent callers) — the service has one model worker, so its
  lookups never overlap, and the settings window saves at most a short subprocess.
- #8 (larger click target) — #22 does the same, centred on the line.
- #13 (menu, About, reset) — #27 has the menu and About; reset is entry 58.
- #14 and #21 (settings cache) — reading the file takes about 0.03 ms, and a stale copy would
  delay a withdrawn consent. A `GFileMonitor` (entry 3) is the better design.
- #19 (capitals in spelling suggestions) — Hunspell already returns "Receive" for "Recieve",
  and #26 ranks suggestions that differ only in capitals first.

## In review (2027-01-02)

- #35 — sentence boundaries across common abbreviations and closing quotes (new entry 64).
- #36, #41 and #47 — helper verbs and compound subjects no longer cause false agreement edits
  (entry 59).
- #38 — remove a whole accidental run of repeated words in one correction (new entry 65).
- #39 and #49 — synchronise the Shell extension's integer version during release bumps (entry 55).
- #40 and #66 — manual checks run locally when the model provider is Off (entry 10).
- #50 — agreement rules leave questions, objects and compound subjects alone (entry 59).
- #51 — letter names such as "Plan A" (entry 60), smileys, shortcodes, "must of course" and French
  spacing before ! ? ; : survive the offline rules.
- #53 — a lone "i", "its a" for "it's a", and the apostrophe style of the text in corrections.
- #57 — "Always ignore" on spelling cards (entry 19), also for model suggestions (entry 61).
- #58 — an icon in the top bar while checking is paused (entry 12, part of entry 49).
- #59 — underlines stay during caret moves, typing and Apply (entry 46); reading order (entry 6).
- #60 — the card fades and grows in from its word.
- #37, #41, #46, #51 and #68 — auxiliary verbs, compound subjects and letter labels no longer cause false
  agreement/article edits; single-quoted examples are protected and inline backticks no longer
  span lines (entry 35, former 59–60).
- #52, #72 and #73 — malformed Shell updates leave the current card untouched, wide alternative
  lists stack inside the scroll view, and selection follows the Shell accent (entries 37 and
  62, part of 66).
- #54, #64, #78 and #86 — model corrections respect always-ignored words and phrases (former entry 61).
- #45 — modal + “of course” phrases are no longer rewritten (new entry 74).
- #65 and #83 — the app-exclusion picker has a no-match empty state (entry 38); #83 also populates
  rows in idle batches (entry 17).
- #67 — the model picker follows increased GTK text scaling (entry 18).
- #75 — spelling alternatives announce their Apply action to assistive technology (new entry 76).
- #76 — “wont” remains an adjective after a form of be (new entry 75).
- #42 and #63 — settings and keyring changes roll back together when credential saving or removal
  fails (entry 14).
- #55 — icon-only settings controls have explicit accessible names (new entry 77).
- #74 — unchanged review cards survive anchor movement and fresh non-notice results without losing
  scroll position (entry 4).
- #82 — same-field caret and selection moves keep existing marks visible during the delayed read
  (entry 46, complementing #59).
- #43 — independent guards for auxiliary verbs, compound subjects and capital-A labels (former
  entries 59–60). This overlaps #36, #37, #41, #47, #51 and #68; retain the strongest combined
  regression set rather than assuming the implementations are identical.
- #56 — verified deletion-only model corrections and a `Delete` card proposal (entry 32).
- #61 — cancellation checks after send, headers, body and JSON decoding (entry 33). Active socket
  and keyring cancellation remain open.
- #70 — pause survives unrelated settings saves and has a persistent badge with Resume (entry 12,
  part of 49; new entry 79). Its indicator overlaps #58 but uses different placement and behavior.
- #78 — model corrections respect ignored words and Unicode case folding preserves original offsets
  (former entry 61; new entry 80). Model filtering overlaps #57, #64 and #86.
- #80 — dedicated simplified 16–32 px quill artwork and reproducible exports (entry 41).
- #85 — independent Shell integer-version synchronization (entry 55), overlapping #39 and #49.
- #89 — no AT-SPI event registration with no window or for an excluded app (new entry 81).
- #95 — Apply and Apply all show a short verified Undo (entry 5).
- #96 — provider HTTP failures give concrete recovery steps (entry 39; local-server guidance
  remains open).
- #98 — manual checks keep actionable selection and plain-text snapshot errors (entry 82).
- #99 — normal grammar and spelling underlines stay above 3:1 on light and dark fields
  (entry 66; high-contrast and non-colour cues remain open).

## Performance

2. **`engine.apply()` blocks the service main loop** — `belleprose/engine.py` `apply()`
   runs on the GLib main context (via `Service.action()`), sleeps up to ~0.25 s total in
   `wait_for()` and does several synchronous AT-SPI round trips per `matches()` call.
   During Apply the service cannot process AT-SPI events or publish updates. Suggested
   fix: submit apply to the `local` worker thread (`Service.work["local"]`) and complete
   via `GLib.idle_add`, keeping the existing revision checks so stale applies are dropped.
   The Shell's `_call()` also times out after four seconds and reports “Start the Belleprose
   service” even when a slow Apply all is still running. Coordinate the client timeout and
   progress/error copy with the worker-thread change instead of treating every timeout as a
   stopped service.
3. **`Service.refresh()` polls every 450 ms** — `belleprose/service.py`: re-reads
   `settings.json` from disk, and while suggestions are shown re-reads the full field
   snapshot plus recomputes every edit's character extents (~24 synchronous AT-SPI calls
   per publish). The extent recompute is what keeps underlines in sync while scrolling, so
   cache carefully. Measured on Fedora 44 against a GTK 4 field: one call costs
   0.12–0.25 ms, a full `Field.snapshot()` 4.5 ms and eight `Field.rect()` calls 2.8 ms,
   so the poll is about 38 D-Bus round trips in each direction, twice a second, while
   any underline is on screen. `node.get_application().get_name()` alone costs 2.2 ms
   per call (`access.py` `allowed()`); read it once per node.
   Suggested fix: replace the settings poll with a `GFileMonitor` on
   `config.PATH` (keep a slow fallback poll).
4. **Extension redraws everything on window moves** — `extension/extension.js` `_draw()`
   destroys and rebuilds all actors on every `Update` and on every window
   `position-changed`/`size-changed`. Suggested fix: during window moves, reposition the
   existing actors instead of rebuilding them. **In review:** #74 reuses an unchanged open
   card and preserves its scroll position; underline actors are still rebuilt.

## UX and features

7. **Ignore all in this field** — "Ignore" lasts only until focus changes and covers one
   position. Add an "ignore all occurrences in this field" action. Permanent words belong in
   **Always ignored words** in the settings; see also #19.
9. **i18n** — no gettext anywhere; all UI strings are English-only despite dictionary
   support for de/fr/es/it. Add a gettext domain and mark strings in `preferences.py`,
   `service.py` messages and `extension.js`.
11. **Card button focus** — card buttons are `can_focus: false`; keyboard users rely on
    global shortcuts. Consider focusable buttons for accessibility.

## Visual and delight

13. **Shortcut hints in the card** — small kbd hints near Apply/Ignore/Next.

## Additional findings (mistral-5-flash review)

Unique entries from a second, independent review pass. Entries that duplicate the
numbers above are cross-referenced rather than repeated; nothing above was removed.

14. **Orphaned API key on failed save** — `belleprose/preferences.py` `Preferences.run()`:
    the new key is stored in the keyring *before* `config.save(prefs)`; if the save then
    fails, the key remains for a provider that was never configured. Store after a
    successful save, or clear the key on failure. The reverse ordering is not sufficient:
    “Remove saved key” currently clears the old credential before saving, so a failed save
    can leave the previous provider configured without its key. Design rollback across the
    settings file and keyring, and coordinate this with the dictionary-install preferences work.
    **In review:** #42 writes settings first and restores the previous settings when the keyring
    operation fails. #63 stores a replacement before the settings swap, removes a newly stored key
    or restores the previous one when the save fails, and restores settings when key removal fails.
    The preferences changes still need to be combined with the dictionary-install work before merge.
16. **Redundant empty publishes (trivial)** — `Service.publish()` sets
    `last_update = None` for payloads without items or message, so identical empty
    updates are re-emitted. Harmless; tidy-up only. When state-only updates are added (#49),
    retain the empty/state payload so paused and enabled changes reach the Shell reliably.
17. **App picker builds every row up front** — `belleprose/preferences.py`
    `choose_app()` creates an `Adw.ActionRow` (with icon) for every installed
    application before the dialog opens; on systems with hundreds of apps the dialog can
    hitch. Populate lazily or cap the initial list. **In review:** #83 creates rows in idle
    batches and shows a loading state; verify with a host containing hundreds of apps.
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

## Additional findings (swe-2-1 review)

Entries implemented by this pass are listed only under “In review” above. Entries that
turned out to duplicate concurrent work are cross-referenced there rather than repeated.

32. **Deletion corrections cannot be represented** — `belleprose/model.py` `parse()`
    rejects empty replacements and `belleprose/engine.py` `apply()` also rejects them, so
    even a correct “remove this extra word/punctuation” model edit is impossible. The
    insert-before-delete invariant is valuable, so do not simply allow empty replacements:
    design a separate deletion-only path that verifies the exact target, deletes once and
    verifies the result, with tests for refused/truncated host edits. **In review:** #56 accepts
    only a truly empty replacement, keeps insert-before-delete for replacements, handles Apply all
    and caret movement, and shows `Delete` in the card. Refused, truncated and delayed-cache tests
    pass; a synthetic card capture was inspected, but no live provider was used.
33. **In-flight model work is not cancellable** — `model.send()` checks cancellation only
    before the request. Because the service has one model worker, a stale network request
    can block newer requests until the 25 s timeout (and a keyring call can block longer).
    Introduce generation-aware cancellation that closes the active connection, or use a
    cancellable HTTP client; at minimum check cancellation again before parsing/using a
    response. **In review:** #61 adds deterministic checks after sending, headers, body reads and
    JSON decoding, and suppresses stale network errors. It deliberately does not claim to interrupt
    an already-blocked socket call or a keyring lookup; those remain open.
34. **Suggestion limits are silent** — the spelling scan stops after 12 suggestions and
    `Service.complete()` keeps only the 8 nearest edits. Users cannot tell whether more
    issues exist. Carry `total`/`truncated` metadata in the update payload and show a
    quiet “+n more” affordance or add paging.
35. **Protected-region heuristics remain uneven** — `belleprose/rules.py` protects double
    and curly quotes but not single-quoted quotations; inline-backtick matching can span
    lines, and broad slash-containing tokens can protect more prose than intended. When the
    text window starts inside a fenced block, its closing fence reads as an opening one and the
    prose after it is not checked. Add focused regression cases before tightening these
    heuristics; stay conservative rather than building a broad parser. **In review:** #37
    protects boundary-aware straight/curly single quotes and keeps inline backticks on one
    line. Fenced windows and slash-containing tokens remain open.
36. **Wrapped ranges still get incomplete underlines** — `Field.rect()` falls back to the
    first character when a range crosses lines. Proper line fragments need multiple
    geometry spans, but naive per-character AT-SPI calls would worsen the 450 ms polling
    cost. Cache geometry or compute detailed fragments only for the open/selected item.
37. **Shell update payloads are not shape-checked** — `extension/extension.js` calls
    `JSON.parse()` and then trusts `state.items`. A malformed payload should not throw in
    the Shell main loop even though the service is the expected sender. Wrap parsing in
    `try`/`catch` and validate the small schema before updating state. **In review:** #52
    and #73 validate the envelope and item fields and leave the previous state intact on failure;
    the headless Shell check injected malformed JSON, null items, bad rectangles and non-string
    alternatives.
39. **Provider setup errors are not actionable enough** — authentication, quota, offline
    server, missing model and model-not-capable failures mostly collapse into generic
    messages. Map common HTTP/provider responses to recovery copy and add local-server
    setup guidance for Ollama/llama.cpp without auto-downloading anything. Timeouts
    already have their own message. **In review:** #96 maps 401/402/403/404/429 and 5xx for
    proofreading and model discovery; provider capability errors and local-server setup guidance
    remain open.
40. **First-run setup is not guided** — the user must infer enable → save → possibly sign
    out/in → use Super+Alt+P. Add a compact status/checklist near the top of preferences
    while keeping the expert settings visible; do not turn the window into a wizard.
41. **Small application icons are illegible** — the detailed quill artwork collapses into
    a pale-green blob at 16–32 px. Create simplified small-size assets with a stronger
    silhouette, less border/filigree and verified contrast in Activities; do not simply
    downscale the large artwork. **In review:** #80 adds a flat dedicated SVG and new 16/24/32 px
    PNGs, separate export instructions, and size/RGBA tests. Native-size and nearest-neighbor
    captures were inspected; Activities, high-contrast themes and physical displays remain unverified.
42. **Investigate AT-SPI object identity before changing it** — `Service.event()` compares
    Python wrapper objects. If pyatspi can create distinct wrappers for one accessible,
    typing may reset field state unnecessarily; if wrappers are stable, the current code is
    fine. Instrument on GNOME/Linux before choosing a stable accessible key.
43. **Repeated unknown words retrigger spelling work** — names and technical terms are the
    words most likely to be absent from dictionaries and to repeat. A bounded per-settings
    memoization layer for dictionary `check`/`suggest` would reduce Hunspell work,
    especially because caret movement rescans text. It must invalidate whenever selected
    dictionaries or settings change. A bounded cache local to one `engine.local()` call is a safer
    first step: repeated words benefit without any cross-settings invalidation. Measure with a
    counting fake dictionary before considering a cross-scan cache.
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
- Accent colour for the selected underline, which still uses a fixed blue. The St variable is
  `-st-accent-color` (the GTK names do not exist in the Shell theme). **In review:** #52 changes
  the selected underline only; #99 raises the normal palette's light/dark contrast. High-contrast
  and non-colour work remain open.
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
- Once #95 lands, consider a short session-scoped Undo stack (for example Super + Alt + Z) that
  clears on focus change and never persists prose.
- Try side placement for the suggestion card when there is empty space, so it covers less
  of the paragraph being edited.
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

- The Checks workflow runs the unit tests on Fedora 44, validates the desktop entry, the
  AppStream data and the schema, and checks the syntax of `extension.js`. The extension itself
  has no automated tests; entry 56 describes how to drive it in a headless Shell.
- On 2026-12-29 the merged card, notices, Apply all and click targets were checked by hand in
  a headless GNOME Shell 50, and the settings window under Xvfb. Shell 49 and 51, a real
  keyring and a real model provider were not part of that.
- On 2027-01-02 the Step 5.3 branches passed Fedora 44 with no skips: 137 tests for #37, 132 for
  #52 and 134 for #64. The #52 headless Shell pass checked malformed updates, light/dark cards,
  a yellow system accent, 2× text and four long alternatives in the scrollable stacked layout.
  Scrolling to and applying the last controlled alternative, Shell 49/51, high-contrast themes,
  physical multi-monitor layouts and live providers remain unverified.
- The Step 5.2 branches passed Fedora 44 with no skips: 136 tests each for #41, #42 and #49, 133
  for #55, 135 for #66, 132 for #74, 138 for #82 and 134 for #86. Headless GNOME Shell 50 checks
  covered the local manual-check fallback, a long card scrolled to offset 1133 across anchor and
  revision updates, and seven caret moves with zero empty redraws. The rendered cards and settings
  were inspected. Real keyrings, live providers, Shell 49/51, high-contrast themes, screen readers
  and physical multi-monitor layouts remain unverified.
- On 2027-01-02 the mistral-5-flash branches passed Fedora 44 with no skips: 137 tests for #43, 143
  for #56, 137 for #61, 135 for #70, 140 for #78, 133 for #80, 137 for #85 and 136 for #89. Their
  Checks workflows passed and had no review comments when checked. Headless Shell checks covered the
  pause/save/Resume flow and final badge placement, a synthetic deletion card, and normal focus and
  suggestion delivery for #89. Small icons were inspected at native and enlarged sizes. Live
  providers, real keyrings, Shell 49/51, Activities, high-contrast themes, screen readers and
  physical multi-monitor layouts were not verified. One #89 screenshot attempt failed in the
  harness image loader; the successful verification queried the live payload instead.
- On 2027-01-02 the deepseek-4-1-flash-2 branches passed Fedora 44 with no skips: 133 tests for
  #46, 134 for #54, 138 for #63, 132 for #73 and #83, 137 for #95, 133 for #96, 135 for #98 and
  133 for #99. Headless GNOME Shell 50 checked the Applied/Undo flow and restored buffer, light
  and dark underline captures, and the app-picker empty state. Real keyrings, live providers,
  Shell 49/51, high-contrast themes, screen readers and physical displays remain unverified.

## Additional findings (glm-5-4 review)

Unique entries from a fourth review pass. Entries implemented by this pass are listed
under “In review” above; duplicates of earlier entries are cross-referenced there.

47. **Spelling ties need word frequencies** — `belleprose/engine.py` `ranked()`
    orders by swapped letters and removed accents, then edit distance, then the shared
    start and end, then Hunspell's order. Without frequencies the first suggestion is still
    wrong for "helo" (helot) and "infact" (infarct). Fix: ship a small
    frequency list and break ties by rank. Decide two things first: the licence (the common
    lists are CC-BY and the project is Unlicense) and the packaging (`scripts/install`
    copies only `*.py`, `scripts/uninstall-user` lists modules by name), or keep the list
    as a compressed constant in a module.
48. **Only seven dictionaries can be chosen** — `belleprose/config.py` `LANGUAGES` is a
    fixed table and `Settings.validate()` rejects any other tag, although
    `enchant.list_languages()` already sees every installed Hunspell dictionary. Fix:
    validate with a tag pattern, name known tags from a larger table and show the raw tag
    otherwise, give `missing_dictionary()` a hint only for mapped packages, raise the
    `lru_cache(maxsize=len(config.LANGUAGES))` in `service.dictionary`, and extend the
    `Suggests:` line of `data/debian/control.in`.
49. **An excluded app looks like a supported one** — PR #58 shows an icon in the top bar while
    checking is paused, and nothing otherwise. PR #70 instead preserves pause across unrelated saves
    and shows a `Paused` badge near the window with Resume. Still open: say that the current app is
    excluded, offer "Exclude this app" (#21), and a quick-settings toggle (`Main.quickSettings`) as
    the GNOME 43+ companion. Keep the top bar empty while everything works. Normal checking should
    also remain free of perpetual indicators.
50. **Nothing explains why a field is not checked** — `belleprose/access.py` `allowed()`
    rejects a field for its role, state, process, app exclusion or sensitive label and
    returns False silently; the service keeps no log. Fix: remember the last reason in the
    service, show it in a Status group in preferences (service reachable, extension state,
    last field verdict) and add a `--verbose` switch that logs reasons to the journal and
    never the text. Related to #40.
51. **AT-SPI timeouts can stall the service** — `A.set_timeout(650, 1500)` in
    `service.py` `main()` applies to each of the up to about 24 synchronous calls per
    publish. An editor that hangs can block the service for tens of seconds, after which
    the Shell reports "Start the Belleprose service and try again." Fix: a shorter timeout
    for rectangle queries, a deadline for the whole publish, and a single "The application
    is busy" notice instead of a stall.
52. **`/usr/bin/secret-tool` in the Flatpak (unverified)** — `belleprose/keys.py` names the
    binary by path and `data/ch.lkmc.Belleprose.json` does not assert that the GNOME 50
    runtime ships it. Fix: add the assertion the manifest already has for enchant, or look
    the key up through libsecret's introspection, which the runtime does ship.
53. **Escape is taken from the application** — the `captured-event` handler in
    `extension/extension.js` stops every Escape while a popup is open, so closing the
    application's own dialog needs a second press. It is a reasonable choice, but the
    README does not say so. Document it, or let the key through once the popup has closed.
54. **Shortcuts work only outside the overview** — `Main.wm.addKeybinding(...,
    Shell.ActionMode.NORMAL, ...)`; the keys do nothing while the overview or a Shell
    modal is up. Document it in the shortcuts dialog.
56. **Headless GNOME Shell harness for end-to-end tests** — this pass drove the real
    extension, service and a GTK 4 field in GNOME Shell 50.7 inside a Fedora 44 container.
    Recipe: `dnf install gnome-shell` plus the usual dependencies; `--tmpfs /run` and
    `rmdir /run/systemd/seats` so the Shell does not look for logind; start
    `dbus-daemon --system` anyway (the Shell still opens the system bus); run
    `gnome-shell --headless --virtual-monitor 1280x800 --no-x11` under `dbus-run-session`
    with `XDG_RUNTIME_DIR` set to a `0700` directory; hide the overview
    (`Main.overview.hide()`), which is shown at start; install the extension into
    `$XDG_DATA_HOME/gnome-shell/extensions/<uuid>` with `glib-compile-schemas --strict` and
    list it in `enabled-extensions` before the Shell starts. Pitfalls: the first
    movement of a virtual pointer opens the overview, so move it once and hide the overview
    again; the button states are `Clutter.ButtonState.PRESSED` and `RELEASED`, and with them real
    clicks work; `Shell.Screenshot.screenshot()` writes nothing, so render with
    `global.stage.paint_to_content()` and `Shell.Screenshot.composite_to_stream()`; type
    through AT-SPI or a small GTK app, not through the keyboard. A driver extension that
    owns a D-Bus name and `eval`s submitted code gives full access to `Main`. This would let
    the Checks workflow gain a nightly end-to-end job.

### Ideas from this pass (not yet picked)

- Offer "Always ignore “word”?" on the card after the same word was ignored three
  times in a session (builds on the always-ignored words and #19).
- A per-session verdict for each sentence, so an unchanged sentence is not sent to the
  model again while a long paragraph is edited (`service.py` `ask()`, automatic path).
- A rewrite style per application: formal in Mail, casual in Messages (`Settings.style`).
- A small "n fixed this week" counter in the indicator menu of #49, off by default.

### Checked and cleared by this pass (do not report as bugs)

- `St.Label` does not interpret Pango markup in GNOME 50: the card showed "&amp;" and
  "<b>tags</b>" literally (`clutter_text.get_use_markup()` is False).
- Password entries and excluded apps are skipped as documented, verified end to end; an
  app excluded by its AT-SPI application name is ignored too.
- The D-Bus `Window` and `Action` methods reject any sender but the Shell owner, verified
  with `gdbus call` from another process.
- The original suite passes unchanged in a Fedora 44 container: 64 tests, no skips.

## Additional findings (merge review, 2026-12-29)

58. **Reset the settings** — a "Reset to defaults" entry in the main menu (from PR #13) would
    help after experiments. It has to ask first and say that excluded apps and ignored words
    are kept or lost; the version in that PR cleared the excluded apps without a word.

## Suggestion card follow-up (2027-01-02)

62. **Keep alternate spellings reachable** — In `extension/extension.js`, `_draw()`
    destroys trailing options until the row fits. Try wrapping the buttons inside the
    existing scroll view, preserving each original `apply:N` index. Keep short lists
    on one line. Test four long alternatives with enlarged text, scroll to the last,
    apply it and verify the replacement and that the action row stays visible. **In review:**
    #52 stacks a wide row without deleting choices. The headless check kept all four controlled
    long alternatives reachable in the scroll view at 2× text; applying the last one still
    needs an end-to-end check with a real four-option dictionary result.
63. **Show which edits Apply all covers** — `_card()` offers Apply all when two or
    more edits are sure, even while displaying a distant guess that will be skipped.
    Try “Apply 2 of 3” for mixed lists and explain on the uncertain item that it
    needs individual approval. Check the five-button row at enlarged text sizes and
    verify that the uncertain word stays underlined after the other two are applied.

## Step 5.1 findings (2027-01-02)

64. **Sentence scope breaks on common abbreviations and closing quotes** —
    `belleprose/engine.py` `Snapshot.scope()` treats every period followed by whitespace as
    a sentence end. A check in “Smith” in `Dr. Smith has finished the report.` sends only
    `Smith has finished the report.`, losing the subject and context. Conversely, a period
    before a closing quote/bracket is not recognised, so `He said "Stop." Then left.` remains
    one sentence and can exceed the 1,200-character limit. **In review:** #35 recognises a
    conservative abbreviation set (`Mr.`, `Mrs.`, `Ms.`, `Dr.`, `Prof.`, `Sr.`, `Jr.`, `St.`,
    `e.g.`, `i.e.`) and includes closing punctuation in the preceding sentence. Regression
    tests cover caret positions, real sentence ends after abbreviations and quotes/brackets.
65. **Runs of three or more repeated words are only partly repaired** —
    `belleprose/rules.py` matched only one adjacent pair: `the the the` offered `the the ->
    the`, requiring another check to remove the remaining duplicate. **In review:** #38
    consumes the whole accidental run while preserving intentional repeats, names, echo
    words and the gap with the most line breaks. Its whitespace trimming removes only
    unchanged trailing whitespace, never matching letters; two-word and ignored-word
    regressions remain covered.
66. **Underline colours ignore the Shell appearance** — `extension/stylesheet.css` fixes
    normal underlines at `#007a70`/`#d33743` and selection at `#227de0`, unlike the card's
    Shell theme variables. They do not follow light/dark, high contrast or the user's
    accent. Before changing them, render light, dark and high-contrast themes and measure
    contrast; prefer semantic St colours where supported. Keep a non-colour distinction
    between spelling and grammar (for example dashed versus solid) so the cue does not
    depend on red versus green alone. **In review:** #52 and #72 make selection follow
    `-st-accent-color`; #99 raises normal grammar/spelling underline contrast and adds a contrast
    test for white and dark field backgrounds. High-contrast and non-colour cues remain open.

## Additional findings (opus-5-6 review, 2027-01-02)

67. **Misspellings in hyphenated compounds are never marked** — `engine.WORD` skips every part of
    "well-knwon". Checking the parts needs care, because "co" or "anti" alone may be unknown. Fix:
    match `part(-part)+`, accept it if the dictionary knows the whole word, and otherwise mark only
    parts of four or more letters, with `sure=False`.
68. **Capitalised words with an apostrophe are skipped** — `local()` requires `islower()` or
    `istitle()`, and `"Wuoldn't".istitle()` is False in Python. Fix: test the first letter and
    `word[1:].islower()` instead. Keep skipping "McDonald" and "O'Brien".
69. **A word is marked while it is still being typed** — after a pause within a word, "definit" gets an
    underline. Fix: in `Service.complete()`, hold back a spelling edit that ends at the caret when the
    last event was typing, and show it once the caret leaves the word or after about 1.5 s.
70. **Ignored positions do not follow typing** — `Service.ignored` holds absolute offsets. Typing
    before an ignored word brings its underline back. `Service.settle()` (#59) already knows start and
    length of each change and can shift the list there. Apply shifts it itself through
    `engine.shifted()` and then receives its own text events, so do it in only one of the two places.
71. **The remaining agreement errors after nouns** — since #50, "you" and "it" count only where a clause
    clearly opens, so "the dog said it have" is found but "in the evening it have" is not. More openers
    can go into `_OPENERS` or `_REPORTS`, each with a counter-example in the tests.
72. **`docs/review.png` shows the old card** — take it again in GNOME Text Editor once #57 is merged.

### Method notes from this pass

- Virtual key presses do not reach the GTK test app in the headless Shell. Send caret moves and text
  through the app itself, and sample the number of underline actors every 8 ms to measure flicker.
- Good probes for the offline rules are short correct sentences, run through `rules.check()`: every
  edit is a bug, and **Apply all** would write it into the text.

## Step 5.3 findings (2027-01-02)

73. **Unreadable settings silently become defaults** — `service.py` `current_settings()`
    converts an invalid or unreadable settings file into `Settings()`. `refresh()` then treats
    that as a real preference change and disables checking without showing the useful “Save them
    again” error from `config.load()`. Retain the last known-good settings, show one actionable
    notice, and define what happens when the file becomes readable again. This was confirmed in
    code but not reproduced with a live file failure. Related: entry 50 should surface the same
    settings/field verdict instead of leaving the user to infer why checking stopped.

## Step 5.2 findings (2027-01-02)

77. **Icon-only settings controls lack accessible names** — the app-removal and
    ignored-word-removal buttons in `preferences.py`, the model reload button in
    `model_picker.py`, and the main-menu button use tooltips without explicit GTK accessible
    labels. Give each a concise action name including its target (“Stop excluding Text Editor”,
    “Stop ignoring Teh”, “Reload models”, “Main menu”). Verify the GTK accessible properties;
    a screenshot cannot prove screen-reader output. **In review:** #55.

78. **Apply all has no recovery path after a partial host edit** — `engine.apply_all()` stops
    when a verified replacement fails and reports “Changed n of m places”, but the popup closes
    and the document may genuinely be partly changed. AT-SPI cannot promise a transaction. Keep
    the field and changed range visible, offer a fresh check and explain that the host editor's
    Undo can revert the partial batch. A Belleprose Undo-all action should wait for the verified
    single-edit Undo design in entry 5; never blindly reverse edits after an uncertain operation.

## Additional findings (deepseek-4-1-flash-1 review, 2027-01-02)

74. **Modal “of course” is rewritten as if it were a verb error** — `belleprose/rules.py`
    changes “We could of course try again.” to “We could have course.” The pattern catches every
    `could|should|would|must|might of`, including the ordinary `of course` construction. Guard
    the rule when `of` is followed by `course`, and retain the genuine “could of gone” correction.
    **In review:** #45 covers all five modals with regression tests.
75. **The adjective “wont” becomes “won’t”** — `belleprose/rules.py` guards possessive “his wont”
    but rewrites “He was wont to walk.” to “He was won’t to walk.” Extend the context guard to
    possessive determiners and forms of be that introduce the adjective, while still correcting
    “He wont go” and “They wont go”. **In review:** #76 adds the guard and tests both meanings.
76. **Spelling alternatives do not announce their action** — each alternate-spelling button in
    `extension/extension.js` has the replacement word as its accessible name, so assistive
    technology announces “repo” without saying what activation does. Set names such as
    “Apply repo” while keeping the visible word as the button label. **In review:** #75 changes
    the shared button helper and verifies the accessible names in the headless Shell.

## Additional findings (mistral-5-flash consolidation, 2027-01-02)

79. **Unrelated settings saves silently resume checking** — `Service.refresh()` used to clear
    `paused` after every settings change, despite the session-pause copy. Preserve pause across
    unrelated saves while enabled, clear it when checking is explicitly turned off, and keep the
    visible state truthful. **In review:** #70 also adds the badge/Resume flow and uses the shorter
    copy `Paused for this session.`
80. **Ignored-word validation and matching disagree for Unicode** — settings reject case-folded
    duplicates, but the old `ignored_spans()` used `re.I`; `Strasse` was not ignored by `straße`.
    Full case folding needs an origin map because expansions such as `ß` → `ss` change length.
    Preserve original codepoint offsets and test phrases and snapshot-window offsets. **In review:**
    #78 implements this for local and model corrections; deliberate whole-passage rewrites remain
    exempt and are documented.
81. **Accessibility events are collected in ineligible windows** — `Service.listen()` checked the
    window token but not pid or app exclusion. Field policy still prevented text reads, but no-window
    and excluded-app event subscriptions were unnecessary. Require a positive pid and allowed app,
    while staying registered for the first focus event in an eligible window. **In review:** #89.
83. **Same-process window changes need identity evidence before node reset changes** — `Window`
    does not clear the old AT-SPI node for an eligible new window, but it also refreshes same-window
    overview/session transitions and its token changes even then. An unconditional clear risks
    losing working suggestions. Trace actual focus/event identity first; a stable window identity in
    the internal protocol may be needed. Related to entry 42; no PR yet.
84. **Recheck missing selected dictionaries against the finished Install-button feature** — in the
    reviewed original `main`, an unavailable selected dictionary received an `ActionRow` and could be
    omitted by `active_languages()` on an unrelated Save. The user has a separate finished but
    uncommitted dictionary-install change, so this is a verification item, not a confirmed bug in
    that feature. Reproduce against the combined preferences code before proposing a fix; do not
    rebuild the Install button.

## Additional findings (deepseek-4-1-flash-2 review, 2027-01-02)

90. **Consent fingerprint can be ambiguous** — `Settings.destination` joins `provider`, `url`,
    `model` and mode with `|`. Both custom URL paths and model IDs may contain `|`, so two
    destinations can share a token: `https://example.org/a|b` with model `c` and
    `https://example.org/a` with model `b|c` both become
    `custom|https://example.org/a|b|c|manual`. The settings UI clears consent when its fields
    change, but the persisted authorization should not depend on that. Encode the destination
    canonically (for example a versioned JSON tuple) and accept the old format while loading so
    existing settings do not become unreadable; write the new form on the next Save. Add tests
    for colliding URL/model pairs and legacy-format loading.

### Checked and cleared by this pass

- Removing an imported Proofmark key does not hit the legacy-key validation error:
  `Preferences.credentials()` clears `legacy_key` whenever **Remove saved key** is active, before
  `values()` validates the replacement settings. A direct `replace()` test that skipped
  `credentials()` produced a false alarm; no change is needed in that path.
- The pencil icon beside **Add a word or phrase** is libadwaita's native
  `adw-entry-edit-symbolic` affordance in GNOME 50, not an accidental or missing icon.
- The app-picker no-match state and lazy row population are covered by #83; the no-match part
  overlaps #65. The headless settings capture shows the native empty state above the exact-name
  action.
