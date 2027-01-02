"""Searchable model dropdown. The adjacent ID remains editable even when offline."""

from threading import Event, Thread

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Pango

from . import model
from .keys import keyring


def scaled_pixels(value, dpi=None):
    """Keep the popover usable when GTK increases the text scale."""
    if dpi is None:
        settings = Gtk.Settings.get_default()
        dpi = settings.props.gtk_xft_dpi if settings else 96 * 1024
    factor = max(1.0, dpi / (96 * 1024)) if dpi > 0 else 1.0
    return round(value * factor)


class ModelPicker(Gtk.MenuButton):
    def __init__(self, entry, credentials):
        super().__init__(
            label="Models",
            always_show_arrow=True,
            valign=Gtk.Align.CENTER,
            tooltip_text="Load models from this provider",
        )
        self.entry = entry
        self.credentials = credentials
        self.pending = None
        self.names = []
        self.search = Gtk.SearchEntry(placeholder_text="Search models", hexpand=True)
        self.search.connect("search-changed", self.filter_names)
        self.search.connect("activate", self.select_match)
        self.search.connect("stop-search", lambda *_: self.popdown())
        self.refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reload models")
        self.refresh.connect("clicked", self.load)
        bar = Gtk.Box(spacing=6)
        bar.append(self.search)
        bar.append(self.refresh)

        self.status = Gtk.Label(
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            max_width_chars=28,
            xalign=0,
            margin_top=6,
            margin_bottom=6,
        )
        self.selection = Gtk.SingleSelection()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.setup_item)
        factory.connect("bind", self.bind_item)
        view = Gtk.ListView(model=self.selection, factory=factory, single_click_activate=True)
        view.connect("activate", self.choose)
        self.scroll = Gtk.ScrolledWindow(
            child=view,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            max_content_height=scaled_pixels(230),
            propagate_natural_height=True,
        )
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            width_request=scaled_pixels(260),
        )
        box.append(bar)
        box.append(self.status)
        box.append(self.scroll)
        popover = Gtk.Popover(child=box, has_arrow=False, halign=Gtk.Align.END)
        popover.connect("show", self.opened)
        popover.connect("closed", self.closed)
        self.set_popover(popover)

    @staticmethod
    def setup_item(_, item):
        item.set_child(
            Gtk.Label(
                xalign=0,
                ellipsize=Pango.EllipsizeMode.MIDDLE,
                margin_top=7,
                margin_bottom=7,
                margin_start=6,
                margin_end=6,
            )
        )

    @staticmethod
    def bind_item(_, item):
        name = item.get_item().get_string()
        item.get_child().set_label(name)
        item.get_child().set_tooltip_text(name)

    def opened(self, *_):
        self.search.set_text("")
        if self.names:
            self.filter_names()
        else:
            self.load()
        self.search.grab_focus()

    def closed(self, *_):
        if self.pending:
            self.pending.set()
            self.pending = None

    def invalidate(self, *_):
        self.closed()
        self.popdown()
        self.names = []
        self.selection.set_model(None)

    def message(self, text):
        self.status.set_label(text)
        self.status.set_visible(bool(text))
        self.scroll.set_visible(not text)

    def load(self, *_):
        if self.pending:
            return
        prefs, key = self.credentials()
        self.names = []
        self.refresh.set_sensitive(False)
        self.message("Loading models…")
        self.pending = pending = Event()

        def worker():
            try:
                token = key or (keyring(prefs) if prefs.use_key else "")
                names = model.list_models(prefs, token, pending.is_set)
                problem = "" if names else "No models available. Enter an ID or reload the list."
            except ValueError as exc:
                names, problem = [], str(exc)
            except Exception:
                names, problem = [], "Couldn’t load models. Enter an ID or try again."
            GLib.idle_add(self.loaded, pending, names, problem)

        Thread(target=worker, daemon=True).start()

    def loaded(self, pending, names, problem):
        if pending is not self.pending:
            return
        self.pending = None
        self.refresh.set_sensitive(True)
        self.names = names
        if problem:
            self.message(problem)
        else:
            self.filter_names()

    def filter_names(self, *_):
        if not self.names:
            return
        query = self.search.get_text().strip().casefold()
        matches = [name for name in self.names if query in name.casefold()]
        current = self.entry.get_text()
        if not query and current in matches:
            matches.remove(current)
            matches.insert(0, current)
        self.selection.set_model(Gtk.StringList.new(matches))
        self.message("" if matches else "No matching models.")

    def select_match(self, *_):
        if self.names:
            # Enter can arrive before the delayed search-changed signal.
            self.filter_names()
            if self.selection.get_selected_item():
                self.choose(None, self.selection.get_selected())

    def choose(self, _, position):
        item = self.selection.get_item(position)
        if self.names and item:
            name = item.get_string()
            self.popdown()
            if self.entry.get_text() != name:
                self.entry.set_text(name)
            self.entry.grab_focus()
