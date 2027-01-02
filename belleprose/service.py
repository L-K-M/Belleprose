"""GLib owns desktop state. Workers only receive immutable, bounded strings."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache

from gi.repository import Gio, GLib

from . import config, engine, model
from .access import A, Field
from .keys import keyring

BUS = config.APP_ID + ".Service"
PATH = "/ch/lkmc/Belleprose"
XML = f"""<node><interface name="{BUS}">
<method name="Window"><arg type="s" direction="in"/><arg type="i" direction="in"/>
<arg type="s" direction="in"/></method>
<method name="Action"><arg type="s" direction="in"/><arg type="u" direction="in"/>
<arg type="i" direction="in"/></method>
<signal name="Update"><arg type="s"/></signal>
</interface></node>"""
EVENTS = (
    "object:state-changed:focused",
    "object:text-changed",
    "object:text-caret-moved",
    "object:text-selection-changed",
)


@lru_cache(maxsize=len(config.LANGUAGES))
def dictionary(language):
    import enchant

    return enchant.Dict(language)


def dictionaries(languages):
    import enchant

    available = []
    for language in languages:
        try:
            available.append(dictionary(language))
        except enchant.errors.DictNotFoundError:
            # A language pack may have been uninstalled since Save.
            continue
    return tuple(available)


def current_settings():
    try:
        return config.load()
    except ValueError:
        return config.Settings()


class Service:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.shell = self.node = None
        self.window, self.pid, self.app = "", 0, ""
        self.settings = current_settings()
        self.revision = 0
        self.display_id = 0
        self.display_key = None
        self.timers = {}
        self.cancelled = threading.Event()
        self.work = {name: ThreadPoolExecutor(max_workers=1) for name in ("local", "model")}
        self.futures = {}
        self.last_update = None
        self.snapshot = None
        self.edits = []
        self.originals = {}  # the field text each edit marks, to recognise it again after an edit
        self.keep = []  # suggestions that Apply left behind, for the next check to bring back
        self.hint = None  # where the popup continues after Ignore, or starts after a model check
        self.caret = 0  # from the last event or snapshot: the popup starts at the closest suggestion
        self.asked = None  # the range that the running model check covers
        self.drawn = 0  # when settle() last sent the suggestions to the Shell
        self.message, self.opened = "", False
        self.changed = False
        self.ignored = []
        self.listener = A.EventListener.new(self.event)
        self.listening = False
        self.paused = False
        self.listen()
        self.info = Gio.DBusNodeInfo.new_for_xml(XML)
        register = getattr(self.bus, "register_object_with_closures2", self.bus.register_object)
        register(PATH, self.info.interfaces[0], self.invoke, None, None)
        Gio.bus_watch_name_on_connection(
            self.bus, "org.gnome.Shell", Gio.BusNameWatcherFlags.NONE, self.connected, self.disconnected
        )
        Gio.bus_own_name_on_connection(
            self.bus, BUS, Gio.BusNameOwnerFlags.NONE, None, lambda *_: loop.quit()
        )
        GLib.timeout_add(450, self.refresh)

    def listen(self):
        enabled = self.settings.enabled and not self.paused and bool(self.shell and self.window)
        if enabled != self.listening:
            for name in EVENTS:
                if enabled:
                    self.listener.register(name)
                else:
                    self.listener.deregister(name)
            self.listening = enabled

    def connected(self, bus, name, owner):
        self.shell = owner
        self.listen()

    def disconnected(self, *_):
        self.shell = self.node = None
        self.window, self.pid, self.app = "", 0, ""
        self.reset()
        self.listen()

    def invoke(self, bus, sender, path, interface, method, params, invocation):
        if sender != self.shell:
            invocation.return_dbus_error(BUS + ".Denied", "Only GNOME Shell can control Belleprose.")
            return
        invocation.return_value(None)
        try:
            if method == "Window":
                self.window, self.pid, self.app = params.unpack()
                self.listen()
                self.ignored.clear()
                self.keep.clear()
                self.reset()
                if self.pid <= 0 or not self.settings.allows(self.app):
                    self.node = None
                elif self.node:
                    self.later("read", 180, self.check)
            else:
                self.action(*params.unpack())
        except (GLib.Error, ValueError, RuntimeError):
            self.reset()
            self.publish("Couldn’t access this field. Click in the text and try again.", True)

    def later(self, name, delay, callback):
        if name in self.timers:
            GLib.source_remove(self.timers.pop(name))

        def run():
            self.timers.pop(name, None)
            callback()
            return False

        self.timers[name] = GLib.timeout_add(delay, run)

    def cancel(self):
        """Drop every pending result: work in flight belongs to text or a state that is gone."""
        self.cancelled.set()
        self.cancelled = threading.Event()
        for future in self.futures.values():
            future.cancel()
        self.futures.clear()
        for timer in self.timers.values():
            GLib.source_remove(timer)
        self.timers.clear()
        self.revision += 1
        self.display_key = None

    def supersede(self):
        """Drop the model check that waits or runs, but keep the local one and what is on screen."""
        self.cancelled.set()
        self.cancelled = threading.Event()
        if "model" in self.futures:
            self.futures.pop("model").cancel()
        if "automatic" in self.timers:
            GLib.source_remove(self.timers.pop("automatic"))

    def reset(self, *, changed=False):
        self.cancel()
        self.snapshot = None
        self.changed = changed
        self.edits = []
        self.originals = {}
        self.hint = self.asked = None
        self.message, self.opened = "", False
        if self.node is None:
            self.ignored.clear()
            self.keep.clear()
        if self.last_update:
            self.publish()

    def settle(self, event, typed):
        """Keep the underlines while the caret moves or the text changes, until the next check.

        A change moves the suggestions behind it and drops those it touches. check() compares the
        rest with the text, and Apply does so again, so a wrong event can never change a wrong word.
        """
        self.cancel()
        self.hint = self.asked = None
        self.message, self.opened = "", False
        start, length = event.detail1, event.detail2
        if typed:
            removed = length if ":delete" in event.type else 0
            delta = -length if removed else length
            kept = {}
            for edit, text in self.originals.items():
                if edit.end < start:
                    kept[edit] = text
                elif edit.start > start + removed:
                    kept[engine.shift(edit, delta)] = text
            self.originals, self.edits = kept, list(kept)
            self.changed = True
            self.caret = start if removed else start + length
        elif ":text-caret-moved" in event.type:
            self.caret = start
        # Ask the application for the new positions at most every 80 ms, also during key repeat.
        due = self.drawn + 80 - GLib.get_monotonic_time() // 1000
        if due > 0 and self.edits:
            self.later("draw", due, self.draw)
        else:
            self.draw()

    def draw(self):
        self.drawn = GLib.get_monotonic_time() // 1000
        if self.edits or self.last_update:
            self.publish(self.message, self.opened)

    def applied(self, edits):
        """Take the applied edits off the screen; the text events of the change move the others."""
        self.cancel()
        self.display_id += 1  # the popup still shows the old list until draw()
        self.hint = self.asked = None
        self.message, self.opened = "", False
        self.edits = [e for e in self.edits if e not in edits]
        self.remember()
        self.drawn = GLib.get_monotonic_time() // 1000
        self.later("draw", 80, self.draw)
        self.later("read", 300, self.check)

    def event(self, event, *_):
        if not self.listening:
            return
        node, kind = event.source, event.type
        if kind.endswith(":focused") and not event.detail1:
            if self.node == node:
                self.node = None
                self.reset()
            return
        same = self.node == node
        if not same:
            if not kind.endswith(":focused") and self.node is not None:
                return
            self.node = node
            self.ignored.clear()
            self.keep.clear()
            self.changed = False
        typed = kind.startswith("object:text-changed")
        if same and self.edits and not kind.endswith(":focused"):
            self.settle(event, typed)
        else:
            self.reset(changed=typed or self.changed)
        # A typed letter also moves the caret. That must not shorten the pause.
        self.later("read", 380 if self.changed else 220, self.check)

    def field(self):
        if not self.node or not self.listening or not self.pid or current_settings() != self.settings:
            raise ValueError(engine.STALE)
        return Field(self.node, self.pid, self.app, self.settings)

    def check(self, manual=None):
        try:
            snapshot = self.field().snapshot()
        except (ValueError, GLib.Error, RuntimeError):
            self.node = None
            self.reset()
            if manual:
                self.publish("Click in an editable, non-private text field and try again.", True)
            return
        previous, self.snapshot = self.snapshot, snapshot
        self.caret = snapshot.caret
        # A model check keeps the suggestions on screen, but only those that still mark the same words.
        self.edits = [
            e
            for e in self.edits
            if previous is not None and self.original(e.start, e.end) == self.originals.get(e)
        ]
        self.ignored = [
            (pos, word)
            for pos, word in self.ignored
            if pos >= snapshot.offset and self.original(pos, pos + len(word)) == word
        ]
        settings = self.settings
        if manual:
            self.keep = []
            self.changed = False  # this check covers the last typing, so no automatic one follows
            self.ask(manual)
            return
        if not snapshot.text.strip():
            self.draw()  # the last suggestions may have gone with the text
            return
        # Model suggestions cannot be recomputed offline, so Apply hands them on at their new positions.
        self.edits = engine.merge(self.edits, [
            edit for edit, text in self.keep if self.original(edit.start, edit.end) == text
        ])
        self.remember()
        self.keep = []
        self.submit("local", lambda: engine.local(snapshot, settings, dictionaries(settings.languages)))
        if self.changed and settings.automatic and not snapshot.selection:
            self.later("automatic", 1150, lambda: self.ask("automatic"))
        self.changed = False

    def original(self, start, end):
        offset = self.snapshot.offset
        if start < offset:
            return ""  # outside the window around the caret
        return self.snapshot.text[start - offset : end - offset]

    def ask(self, action):
        manual = action != "automatic"
        try:
            settings = self.settings
            if settings.provider == "off":
                raise ValueError("Choose a language model in Belleprose settings.")
            if self.field().snapshot() != self.snapshot:
                raise ValueError(engine.STALE)
            offset, text = self.snapshot.scope()
            if not manual and len(text) < 8:
                return
            # Don't even access the keyring for likely secrets.
            if model.PRIVATE.search(text):
                raise ValueError("Skipped text that may contain a secret.")
        except (ValueError, GLib.Error) as exc:
            if manual:
                self.publish(str(exc) if isinstance(exc, ValueError) else engine.STALE, True)
            return
        stop = self.cancelled

        def query():
            key = keyring(settings) if settings.use_key else ""

            def cancelled():
                return stop.is_set() or settings != current_settings()

            edits = model.check(settings, text, action == "rewrite", key, cancelled)
            return [engine.shift(e, offset) for e in edits]

        if manual:
            self.publish("Checking…" if action == "check" else "Rewriting…", True)
        self.asked = offset, offset + len(text)
        self.submit("model", query, manual)

    def submit(self, name, job, manual=False):
        revision = self.revision
        future = self.work[name].submit(job)
        self.futures[name] = future
        future.add_done_callback(lambda f: GLib.idle_add(self.complete, revision, name, f, manual))

    def complete(self, revision, name, future, manual):
        if revision != self.revision or self.futures.get(name) is not future or future.cancelled():
            return
        try:
            if self.field().snapshot() != self.snapshot:
                self.reset()
                return
        except (GLib.Error, ValueError):
            self.reset()
            return
        try:
            edits = future.result()
        except Exception as exc:
            if manual or name == "model":
                error = str(exc) if type(exc) is ValueError else "Couldn’t check this text. Try again."
                self.publish(error, manual)
            return
        if name == "local":
            # The check covered the whole window, so older offline suggestions are out of date.
            self.edits = engine.merge([e for e in self.edits if e.kind in ("model", "rewrite")], edits)
        else:
            # The same goes for what the model said earlier about this passage.
            start, end = self.asked or (0, 0)
            self.edits = engine.merge(edits, [
                e for e in self.edits
                if e.kind not in ("model", "rewrite") or e.end <= start or e.start >= end
            ])
        self.edits = [
            e for e in self.edits if (e.start, self.original(e.start, e.end)) not in self.ignored
        ]
        # Keep the closest eight, after what the user asked the model for, and show them in reading order.
        found = set(edits) if manual else set()
        closest = sorted(self.edits, key=lambda e: (e not in found, abs(e.end - self.snapshot.caret)))
        self.edits = sorted(closest[:8], key=lambda e: e.start)
        if manual:
            self.hint = next((i for i, e in enumerate(self.edits) if e in found), None)
        self.remember()
        if name == "local":
            self.publish(self.message, self.opened)  # a model check may still show its progress
        else:
            self.publish("No changes suggested." if manual and not edits else "", manual)

    def remember(self):
        self.originals = {e: self.original(e.start, e.end) for e in self.edits}

    def action(self, command, revision, index):
        alternative = 0  # "apply:2" takes the second alternative of a spelling suggestion
        if command.startswith("apply:"):
            command, _, number = command.partition(":")
            if number.isdigit():
                alternative = int(number)
        if command == "dismiss":
            if revision == self.display_id:
                if self.edits:
                    # Closing a notice keeps the underlines and drops the model check it waited for.
                    self.supersede()
                    self.publish()
                else:
                    self.reset()
            return
        if command == "pause" and self.settings.enabled:
            self.paused = not self.paused
            self.node = None
            self.listen()
            self.reset()
            self.publish(
                "Paused until you resume or sign out." if self.paused else "Checking resumed.", True
            )
            return
        if not self.listening:
            self.publish(
                "Resume checking." if self.paused else "Turn on checking in Belleprose settings.", True
            )
            return
        if command == "review":
            self.publish(
                "No suggestions here." if self.node else "Click in a supported text field first.", True
            )
            return
        if command in ("check", "rewrite"):
            self.supersede()
            self.check(command)
            return
        if revision != self.display_id:
            return
        if not (0 <= index < len(self.edits)):
            return
        if command == "ignore":
            edit = self.edits.pop(index)
            self.ignored.append((edit.start, self.original(edit.start, edit.end)))
            self.ignored = self.ignored[-40:]
            self.hint = min(index, max(len(self.edits) - 1, 0))
            self.remember()
            self.publish("", bool(self.edits))
        elif command == "apply":
            edit = self.edits[index]
            if 0 < alternative <= len(edit.options):
                edit = replace(edit, replacement=edit.options[alternative - 1])
            try:
                engine.apply(self.field(), self.snapshot, edit)
            except (GLib.Error, ValueError, RuntimeError) as exc:
                self.reset()
                self.publish(str(exc) if type(exc) is ValueError else engine.PARTIAL, True)
                return
            self.keep = engine.remaining(self.edits, index, lambda e: self.original(e.start, e.end), edit)
            self.ignored = engine.shifted(self.ignored, edit)
            self.applied([self.edits[index]])
        elif command == "apply_all":
            # Distant guesses stay marked for a look: the word may well be a name.
            edits = [e for e in self.edits if e.sure]
            try:
                engine.apply_all(self.field(), self.snapshot, edits)
            except (GLib.Error, ValueError, RuntimeError) as exc:
                self.reset()
                self.publish(str(exc) if type(exc) is ValueError else engine.PARTIAL, True)
                return
            for edit in sorted(edits, key=lambda e: e.start, reverse=True):
                self.ignored = engine.shifted(self.ignored, edit)
            self.applied(edits)

    def refresh(self):
        prefs = current_settings()
        if prefs != self.settings:
            self.settings = prefs
            self.paused = False
            self.node = None
            self.listen()
            self.reset()
            self.publish()
        if self.edits and "read" in self.timers:
            self.draw()  # the next check is about to compare the text; only follow a scrolling view
        elif self.edits:
            try:
                if self.field().snapshot() != self.snapshot:
                    # The application sent no event, or it is still on its way.
                    self.cancel()
                    self.hint = self.asked = None
                    self.message, self.opened = "", False
                    self.check()
                else:
                    self.publish(self.message, self.opened)
            except (ValueError, GLib.Error, RuntimeError):
                self.reset()
        return True

    def publish(self, message="", opened=False):
        self.message, self.opened = message, opened
        if not self.shell:
            return
        items = []
        if self.edits:
            try:
                field = self.field()
            except ValueError:
                self.reset()
                return
            for e in self.edits:
                items.append(
                    dict(
                        old=self.originals[e],
                        new=e.replacement,
                        reason=e.reason,
                        kind=e.kind,
                        rect=field.rect(e),
                        options=list(e.options),
                        sure=e.sure,
                    )
                )
        key = self.revision, tuple(self.edits)
        fresh = self.display_key != key
        if fresh:
            self.display_id += 1
            self.display_key = key
        # Ignore and a model check say where to continue. Otherwise the closest suggestion comes first.
        index = self.hint
        if index is None:
            index = min(range(len(items)), key=lambda i: abs(self.edits[i].end - self.caret), default=0)
        payload = json.dumps(
            dict(
                window=self.window,
                revision=self.display_id,
                items=items,
                message=message,
                opened=opened,
                index=index,
                # An open popup that carries a message is a notice, never a suggestion with Apply and Ignore.
                notice=bool(opened and message),
                paused=self.paused,
                enabled=self.settings.enabled,
            )
        )
        if payload != self.last_update:
            self.bus.emit_signal(self.shell, PATH, BUS, "Update", GLib.Variant("(s)", (payload,)))
            self.last_update = payload if items or message else None


def main():
    global loop
    A.init()
    A.set_timeout(650, 1500)
    loop = GLib.MainLoop()
    service = Service()
    try:
        loop.run()
    finally:
        service.cancelled.set()
        A.exit()


if __name__ == "__main__":
    main()
