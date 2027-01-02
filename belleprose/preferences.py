"""Native settings window. All changes take effect together on Save."""

from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from time import sleep

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GioUnix, GLib, Gtk

from . import __version__, config, model
from .config import LANGUAGES, LOCAL, PROVIDERS, STYLES
from .keys import keyring
from .model_picker import ModelPicker

FLATPAK = Path("/.flatpak-info").is_file()
APP_BATCH_SIZE = 25
PACKAGES = {
    "en_US": "hunspell-en-US",
    "en_GB": "hunspell-en-GB",
    "de_DE": "hunspell-de",
    "de_CH": "hunspell-de",
    "fr_FR": "hunspell-fr",
    "es_ES": "hunspell-es",
    "it_IT": "hunspell-it",
}
if Path("/etc/debian_version").is_file():
    PACKAGES.update(en_US="hunspell-en-us", en_GB="hunspell-en-gb", de_DE="hunspell-de-de", de_CH="hunspell-de-ch")


def missing_dictionary(code):
    if FLATPAK:
        return f"Add {code[:2]} to your Flatpak languages and update the GNOME runtime."
    return f"Install {PACKAGES[code]} to use this dictionary."


def combo(title, mapping, value):
    row = Adw.ComboRow(title=title, model=Gtk.StringList.new(list(mapping.values())))
    row.set_selected(list(mapping).index(value))
    return row


def selected(row, mapping):
    return list(mapping)[row.get_selected()]


def desktop_info(name):
    if name.endswith(".desktop") and "/" not in name:
        try:
            return GioUnix.DesktopAppInfo.new(name)
        except TypeError:
            # PyGObject raises when the launcher is no longer installed.
            pass
    return None


def visible_apps(excluded):
    """Installed visible apps that are not already excluded, sorted by display name."""
    apps = []
    for info in Gio.AppInfo.get_all():
        name = info.get_id()
        if name and name not in excluded and info.should_show():
            apps.append(info)
    return sorted(apps, key=lambda info: info.get_display_name().casefold())


def app_matches(title, subtitle, query):
    return query.strip().casefold() in f"{title} {subtitle}".casefold()


def group(page, title, *rows, description=""):
    section = Adw.PreferencesGroup(title=title, description=description)
    for row in rows:
        section.add(row)
    page.add(section)
    return section


def action(title, callback, **kwargs):
    row = Adw.ActionRow(title=title, activatable=True, **kwargs)
    row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
    row.connect("activated", callback)
    return row


def extension_status(enable=False):
    try:

        def call(name):
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            return bus.call_sync(
                "org.gnome.Shell",
                "/org/gnome/Shell",
                "org.gnome.Shell.Extensions",
                name,
                GLib.Variant("(s)", (config.UUID,)),
                None,
                Gio.DBusCallFlags.NONE,
                2500,
                None,
            ).unpack()[0]

        info = call("GetExtensionInfo")
        if not info:
            if FLATPAK:
                return "Install the Belleprose extension on your GNOME desktop, then sign out and back in."
            if enable:
                # Newly installed extensions are discovered at the next Shell startup.
                shell = Gio.Settings.new("org.gnome.shell")
                ids = shell.get_strv("enabled-extensions")
                if config.UUID not in ids:
                    shell.set_strv("enabled-extensions", [*ids, config.UUID])
                disabled = shell.get_strv("disabled-extensions")
                shell.set_strv("disabled-extensions", [x for x in disabled if x != config.UUID])
            return "Sign out and back in so GNOME can load the Belleprose extension."
        if enable and info.get("state") != 1:
            # The enable call starts loading the extension asynchronously.
            # Only Save's worker may wait here, never the GTK main loop.
            call("EnableExtension")
            for delay in (0.05, 0.1, 0.2, 0.4, 0.8):
                sleep(delay)
                info = call("GetExtensionInfo")
                if info.get("state") == 1:
                    break
        if info.get("state") == 1:
            return ""
        return "Enable Belleprose in GNOME Extensions to see suggestions."
    except GLib.Error:
        return "Open Belleprose in a GNOME desktop session to enable the extension."


class Preferences(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Belleprose", default_width=568, default_height=680)
        error = ""
        importing = not config.PATH.exists() and config.LEGACY_PATH.is_file()
        try:
            self.saved = config.load(legacy=importing)
        except ValueError as exc:
            self.saved, error = config.Settings(), str(exc)
        prefs = self.saved
        self.busy = False
        self.saving = False  # True while Save writes; a running sample request does not block Save
        self.job = None  # the running worker; a cancelled one is dropped by its result
        self.stop = Event()
        self.closing = False
        self.leave = False  # close the window as soon as the running save has worked
        self.dirty = False
        self.dialog = None
        self.set_icon_name(config.APP_ID)
        bar = Adw.HeaderBar()
        self.save_button = Gtk.Button(label="Save", css_classes=["suggested-action"])
        self.save_button.connect("clicked", lambda *_: self.run(save=True))
        bar.pack_end(self.save_button)
        # GNOME keeps secondary actions together in one primary menu.
        entries = Gio.Menu()
        entries.append("Keyboard shortcuts", "win.shortcuts")
        entries.append("About Belleprose", "win.about")
        menu = Gio.Menu()
        menu.append_section(None, entries)
        menu_button = Gtk.MenuButton(
            icon_name="open-menu-symbolic", tooltip_text="Main menu", primary=True, menu_model=menu
        )
        bar.pack_end(menu_button)
        for name, callback in (("shortcuts", self.shortcuts), ("about", self.about)):
            entry = Gio.SimpleAction.new(name)
            entry.connect("activate", callback)
            self.add_action(entry)
        self.toolbar = Adw.ToolbarView()
        self.toolbar.add_top_bar(bar)
        self.page = Adw.PreferencesPage()
        self.toolbar.set_content(self.page)
        self.toasts = Adw.ToastOverlay(child=self.toolbar)
        self.set_content(self.toasts)
        self.banner = Adw.Banner()
        self.toolbar.add_top_bar(self.banner)
        if importing:
            self.warn(error or "Review your Proofmark settings and click Save to use them in Belleprose.")
        elif error:
            self.warn(error)
        elif prefs.enabled:
            # extension_status() waits on a synchronous D-Bus call; never block
            # the GTK main loop with it, not even while opening the window.
            Thread(target=self.extension_notice, daemon=True).start()

        self.enabled = Adw.SwitchRow(
            title="Check as I type",
            active=prefs.enabled,
            subtitle="Read nearby text in the focused field. Skip password fields and excluded apps.",
        )
        self.grammar = Adw.SwitchRow(
            title="English grammar",
            subtitle="Flag common slips such as agreement, doubled words and missing apostrophes.",
            active=prefs.grammar,
        )
        self.spelling = Adw.ExpanderRow(title="Spelling dictionaries")
        self.languages = {}
        self.setup_dictionaries(prefs.languages)
        self.guide = action(
            "Keyboard shortcuts",
            self.shortcuts,
            subtitle="Click an underline or press Super + Alt + P to review a suggestion.",
        )
        group(self.page, "", self.enabled, self.spelling, self.grammar, self.guide)

        self.exceptions = set(prefs.excluded)
        self.exclusions = group(self.page, "Excluded apps")
        self.add_app = action("Exclude an app", self.choose_app)
        self.exclusions.add(self.add_app)
        self.app_rows = []
        self.render_apps()

        self.words = set(prefs.custom_words)
        self.words_group = group(
            self.page,
            "Always ignored words",
            description="Spelling and grammar suggestions skip these words and phrases.",
        )
        self.word_entry = Adw.EntryRow(title="Add a word or phrase")
        self.word_add = Gtk.Button(label="Add", valign=Gtk.Align.CENTER)
        self.word_add.connect(
            "clicked", lambda *_: self.ignore_word(self.word_entry.get_text(), True)
        )
        self.word_entry.connect("entry-activated", lambda row: self.ignore_word(row.get_text(), True))
        self.word_entry.add_suffix(self.word_add)
        self.words_group.add(self.word_entry)
        self.word_rows = []
        self.render_words()

        self.provider = combo("Provider", {k: v[0] for k, v in PROVIDERS.items()}, prefs.provider)
        self.url = Adw.EntryRow(title="API endpoint", text=prefs.url)
        self.model = Adw.EntryRow(title="Model ID", text=prefs.model)
        self.picker = ModelPicker(self.model, self.credentials)
        self.model.add_suffix(self.picker)
        self.key = Adw.PasswordEntryRow(title="API key")
        self.forget = Adw.SwitchRow(
            title="Remove saved key",
            subtitle="Saving will disconnect this provider and delete its key from the keyring.",
        )
        self.style = combo("Rewrite style", STYLES, prefs.style)
        self.automatic = Adw.SwitchRow(
            title="Check with the model as I type",
            active=prefs.automatic,
            subtitle="Check the current sentence after a typing pause.",
        )
        self.consent = Adw.SwitchRow(title="Allow sending text", use_markup=False)
        self.test = action(
            "Test connection",
            lambda *_: self.run(save=False),
            subtitle="Send only the sample “I has a pen.”",
        )
        self.model_group = group(
            self.page,
            "Language model",
            self.provider,
            self.url,
            self.key,
            self.forget,
            self.model,
            self.style,
            self.automatic,
            self.consent,
            self.test,
        )
        self.provider.connect("notify::selected", self.provider_changed)
        for row in (self.url, self.model):
            row.connect("changed", self.destination_changed)
        self.automatic.connect("notify::active", self.destination_changed)
        self.url.connect("changed", lambda *_: self.key.set_text(""))
        self.url.connect("changed", self.picker.invalidate)
        self.key.connect("changed", self.picker.invalidate)
        self.forget.connect("notify::active", self.forget_changed)
        self.refresh_provider()
        self.consent.set_active(bool(prefs.consent and prefs.consent == prefs.destination))
        for rows, signal in (
            ((self.url, self.model, self.key), "changed"),
            ((self.style, self.provider), "notify::selected"),
            ((self.enabled, self.grammar, self.automatic, self.consent, self.forget), "notify::active"),
        ):
            for row in rows:
                row.connect(signal, self.modified)
        self.connect("close-request", self.close_request)
        self.save_button.set_sensitive(importing or bool(error))

    def setup_dictionaries(self, selected_codes):
        import enchant

        available = {code for code in LANGUAGES if enchant.dict_exists(code)}
        for code in sorted(LANGUAGES, key=lambda c: c not in available):
            name = LANGUAGES[code]
            if code in available or code in selected_codes:
                row = Adw.SwitchRow(title=name, active=code in selected_codes)
                self.languages[code] = row
                row.connect("notify::active", self.dictionary_changed)
            else:
                row = Adw.ActionRow(title=name)
            if code not in available:
                row.set_subtitle(missing_dictionary(code))
            self.spelling.add_row(row)
        self.update_summary()

    def active_languages(self):
        return tuple(code for code, row in self.languages.items() if row.get_active())

    def update_summary(self):
        names = [LANGUAGES[code] for code in self.active_languages()]
        self.spelling.set_subtitle(", ".join(names) or "Off")

    def dictionary_changed(self, *_):
        self.update_summary()
        self.modified()

    def modified(self, *_):
        self.dirty = True
        self.save_button.set_sensitive(True)
        self.warn("")

    def warn(self, message):
        self.banner.set_title(message)
        self.banner.set_revealed(bool(message))

    def extension_notice(self):
        notice = extension_status()
        GLib.idle_add(self.show_notice, notice)

    def show_notice(self, message):
        # The answer can be late: a closed window, a running or finished save (which asks again)
        # and any other message all take precedence.
        if message and self.get_visible() and self.job is None and not self.banner.get_revealed():
            self.warn(message)
        return False

    def close_request(self, *_):
        if self.busy:
            if self.saving:
                # Closing the last window ends the app, and the save with it. Wait for its result.
                self.leave = True
                return True
            # Drop the sample request. Unsaved changes still get their question.
            self.busy = False
            self.job = None
            self.stop.set()
            self.test.set_sensitive(not self.forget.get_active())
            self.warn("")
        if not self.dirty:
            self.closing = True
            return False
        dialog = Adw.AlertDialog(heading="Save changes?", body="Unsaved settings will be lost.")
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("discard", "Discard")
        dialog.add_response("save", "Save")
        dialog.set_default_response("save")
        dialog.set_close_response("cancel")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)

        def finish(_, result):
            if result == "discard":
                self.closing = True
                self.destroy()
            elif result == "save":
                self.run(save=True, close=True)

        dialog.connect("response", finish)
        dialog.present(self)
        return True

    def show_dialog(self, title, child, height=500):
        self.dialog = Adw.Dialog(title=title, content_width=430, content_height=height)
        toolbar = Adw.ToolbarView(content=child)
        toolbar.add_top_bar(Adw.HeaderBar())
        self.dialog.set_child(toolbar)
        self.dialog.present(self)

    def about(self, *_):
        Adw.AboutDialog(
            application_name="Belleprose",
            application_icon=config.APP_ID,
            version=__version__,
            comments="Check spelling and English grammar in GNOME text fields.",
            developer_name="Belleprose developers",
            license_type=Gtk.License.CUSTOM,
            license="The Unlicense: free and unencumbered software released into the public domain.",
            website="https://github.com/L-K-M/Belleprose",
            issue_url="https://github.com/L-K-M/Belleprose/issues",
        ).present(self)

    def shortcuts(self, *_):
        page = Adw.PreferencesPage()
        keys = group(
            page,
            "Hold Super + Alt",
            description="Change them in GNOME Settings, under Keyboard.",
        )
        for title, key in (
            ("Review or show next", "P"),
            ("Apply suggestion", "Return"),
            ("Ignore suggestion", "I"),
            ("Check with model", "C"),
            ("Rewrite", "R"),
            ("Pause or resume", "B"),
        ):
            row = Adw.ActionRow(title=title)
            row.add_suffix(Gtk.ShortcutLabel(accelerator=key))
            keys.add(row)
        close = Adw.ActionRow(title="Close the suggestion")
        close.add_suffix(Gtk.ShortcutLabel(accelerator="Escape"))
        group(
            page,
            "In a suggestion",
            close,
            Adw.ActionRow(
                title="Model shortcuts",
                subtitle="They check your selection, or the sentence at the cursor.",
            ),
        )
        self.show_dialog("Keyboard shortcuts", page, height=650)

    def render_apps(self):
        for row in self.app_rows:
            self.exclusions.remove(row)
        self.app_rows.clear()
        for name in sorted(self.exceptions):
            info = desktop_info(name)
            row = Adw.ActionRow(title=info.get_display_name() if info else name, use_markup=False)
            if info:
                row.set_subtitle(name)
            button = Gtk.Button(
                icon_name="list-remove-symbolic",
                css_classes=["flat"],
                tooltip_text="Stop excluding " + row.get_title(),
                valign=Gtk.Align.CENTER,
            )
            button.connect("clicked", lambda _, app=name: self.exclude(app, False))
            row.add_suffix(button)
            self.exclusions.add(row)
            self.app_rows.append(row)

    def exclude(self, name, add):
        if add:
            if not name.strip():
                return
            self.exceptions.add(name.strip())
            self.dialog.close()
        else:
            self.exceptions.remove(name)
        self.modified()
        self.render_apps()

    def render_words(self):
        for row in self.word_rows:
            self.words_group.remove(row)
        self.word_rows.clear()
        for word in sorted(self.words, key=str.casefold):
            row = Adw.ActionRow(title=word, use_markup=False)
            button = Gtk.Button(
                icon_name="list-remove-symbolic",
                css_classes=["flat"],
                tooltip_text="Stop ignoring " + word,
                valign=Gtk.Align.CENTER,
            )
            button.connect("clicked", lambda _, w=word: self.ignore_word(w, False))
            row.add_suffix(button)
            self.words_group.add(row)
            self.word_rows.append(row)

    def ignore_word(self, word, add):
        word = word.strip()
        if add:
            if not word:
                return
            if len(word) > 64 or not word.isprintable():
                self.warn("Enter an ignored word or phrase of up to 64 characters.")
                return
            if any(w.casefold() == word.casefold() for w in self.words):
                self.word_entry.set_text("")
                return
            self.words.add(word)
            self.word_entry.set_text("")
        else:
            self.words.discard(word)
        self.modified()
        self.render_words()

    def choose_app(self, *_):
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        search = Gtk.SearchEntry(placeholder_text="Search apps or enter an exact app ID")
        box.append(search)
        apps = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        scroll = Gtk.ScrolledWindow(vexpand=True, child=apps, hscrollbar_policy=Gtk.PolicyType.NEVER)
        empty = Gtk.Label(label="Loading apps…", css_classes=["dim-label"])
        empty.set_halign(Gtk.Align.CENTER)
        empty.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay(child=scroll)
        overlay.add_overlay(empty)
        box.append(overlay)
        infos = visible_apps(self.exceptions)
        rows = []

        def row_matches(row):
            return app_matches(
                row.get_title() or "", row.get_subtitle() or "", search.get_text()
            )

        apps.set_filter_func(row_matches)
        exact = Gtk.Button(label="Exclude this exact name", sensitive=False)
        exact.connect("clicked", lambda *_: self.exclude(search.get_text(), True))
        box.append(exact)

        loading = True

        def update_empty():
            if any(row_matches(row) for row in rows):
                empty.set_visible(False)
                return
            if loading:
                empty.set_label("Loading apps…")
            elif search.get_text().strip():
                empty.set_label("No installed apps match this search.")
            else:
                empty.set_label("No other installed apps are available.")
            empty.set_visible(True)

        def filter_apps(*_):
            apps.invalidate_filter()
            name = search.get_text().strip()
            # The button names what it will do, once there is something to exclude.
            exact.set_label(f"Exclude “{name}”" if name else "Exclude this exact name")
            exact.set_sensitive(bool(name))
            update_empty()

        search.connect("search-changed", filter_apps)
        self.show_dialog("Exclude an app", box)
        dialog = self.dialog
        search.grab_focus()
        state = {"source": 0, "index": 0}

        def load_batch():
            nonlocal loading
            state["source"] = 0
            if self.dialog is not dialog or not dialog.get_visible():
                return GLib.SOURCE_REMOVE
            end = min(state["index"] + APP_BATCH_SIZE, len(infos))
            for info in infos[state["index"]:end]:
                name = info.get_id()
                row = Adw.ActionRow(
                    title=info.get_display_name(), subtitle=name, activatable=True, use_markup=False
                )
                if info.get_icon():
                    row.add_prefix(Gtk.Image(gicon=info.get_icon(), pixel_size=28))
                row.connect("activated", lambda _, item=name: self.exclude(item, True))
                apps.append(row)
                rows.append(row)
            state["index"] = end
            loading = state["index"] < len(infos)
            apps.invalidate_filter()
            update_empty()
            if loading:
                state["source"] = GLib.idle_add(load_batch)
            return GLib.SOURCE_REMOVE

        state["source"] = GLib.idle_add(load_batch)

    def provider_changed(self, *_):
        provider = selected(self.provider, PROVIDERS)
        self.picker.invalidate()
        self.key.set_text("")
        self.forget.set_active(False)
        self.automatic.set_active(False)
        self.url.set_text(self.saved.url if provider == self.saved.provider else PROVIDERS[provider][1])
        self.model.set_text(self.saved.model if provider == self.saved.provider else "")
        self.destination_changed()

    def destination_changed(self, *_):
        self.consent.set_active(False)
        self.refresh_provider()

    def forget_changed(self, *_):
        self.picker.invalidate()
        self.model.set_sensitive(not self.forget.get_active())
        self.key.set_sensitive(not self.forget.get_active())
        self.test.set_sensitive(not self.forget.get_active())
        self.key.set_text("")

    def refresh_provider(self):
        provider = selected(self.provider, PROVIDERS)
        on = provider != "off"
        url = self.url.get_text().strip()
        same = provider == self.saved.provider and url == self.saved.url and self.saved.use_key
        for row in (self.model, self.style, self.automatic, self.test, self.key):
            row.set_visible(on)
        title = "API key (optional)" if provider in LOCAL | {"custom"} else "API key"
        self.key.set_title("Saved API key (type to replace)" if same else title)
        self.forget.set_visible(bool(same and on))
        if not same:
            self.forget.set_active(False)
        self.url.set_visible(provider in LOCAL | {"custom"})
        try:
            remote = config.Settings(provider=provider, url=url).remote
        except ValueError:
            remote = True
        self.consent.set_visible(on and remote)
        scope = (
            "Also send the current sentence after typing pauses. " if self.automatic.get_active() else ""
        )
        self.consent.set_subtitle(
            f"Send the selection or current sentence to {url or 'the configured endpoint'}. "
            + scope
            + "Provider fees and retention policies may apply."
        )
        if not on:
            description = "Spelling and English grammar run on this device."
        elif remote:
            description = "Use Super + Alt + C to proofread or Super + Alt + R to rewrite."
        else:
            description = "Use a local model. Check that your server keeps requests on this device."
        self.model_group.set_description(description)
        self.automatic.set_subtitle(
            "Send the current sentence after a typing pause."
            if remote
            else "Check the current sentence after a typing pause."
        )

    def credentials(self):
        provider = selected(self.provider, PROVIDERS)
        url = self.url.get_text().strip()
        key = self.key.get_text().strip()
        saved = self.saved
        keep = (
            saved.provider == provider
            and url == saved.url
            and saved.use_key
            and not self.forget.get_active()
        )
        return config.Settings(
            provider=provider,
            url=url,
            use_key=keep or bool(key),
            legacy_key=keep and saved.legacy_key,
        ), key

    def values(self):
        connection, _ = self.credentials()
        prefs = replace(
            connection,
            enabled=self.enabled.get_active(),
            grammar=self.grammar.get_active(),
            languages=self.active_languages(),
            excluded=tuple(sorted(self.exceptions)),
            custom_words=tuple(sorted(self.words, key=str.casefold)),
            style=selected(self.style, STYLES),
            model=self.model.get_text().strip(),
            automatic=self.automatic.get_active(),
        )
        if self.forget.get_active():
            return replace(
                prefs, provider="off", url="", model="", automatic=False, use_key=False
            ).validate()
        if self.consent.get_active():
            prefs = replace(prefs, consent=prefs.destination)
        if prefs.provider not in LOCAL | {"off", "custom"} and not prefs.use_key:
            raise ValueError("Enter the API key for this provider.")
        return prefs.validate()

    def run(self, save, close=False):
        if self.busy and self.saving:
            return
        if save and self.word_entry.get_text().strip():
            # A word that was typed but not added yet belongs to the changes, too.
            self.ignore_word(self.word_entry.get_text(), True)
            if self.word_entry.get_text():
                return
        try:
            prefs = self.values()
            if save and prefs.languages:
                import enchant

                for code in prefs.languages:
                    if not enchant.dict_exists(code):
                        self.spelling.set_expanded(True)
                        self.languages[code].grab_focus()
                        raise ValueError(missing_dictionary(code))
        except ValueError as exc:
            self.warn(str(exc))
            return
        key = self.key.get_text().strip()
        forget = self.forget.get_active()
        job = object()
        self.busy, self.saving, self.job, self.leave = True, save, job, close
        self.stop.set()  # a sample request that has not been sent yet is no longer needed
        self.stop = stop = Event()
        if save:
            # Nothing changes under a save in progress.
            self.toolbar.set_sensitive(False)
        else:
            # A sample request can take a while; the form stays usable and Save still works.
            self.test.set_sensitive(False)
        self.warn("Saving…" if save else "Checking the sample…")

        def worker():
            problem, notice = "", ""
            try:
                if save:
                    if key:
                        keyring(prefs, "store", key)
                    if forget:
                        keyring(self.saved, "clear")
                    config.save(prefs)
                    if prefs.enabled:
                        notice = extension_status(True)
                else:
                    token = key or (keyring(prefs) if prefs.use_key else "")
                    model.check(prefs, "I has a pen.", key=token, cancelled=stop.is_set)
            except ValueError as exc:
                problem = str(exc)
            except Exception:
                problem = "Couldn’t save settings." if save else "Couldn’t test the connection."
            GLib.idle_add(finish, problem, notice, job)

        def finish(problem, notice, job):
            if job is not self.job or self.closing:
                return  # cancelled by Save, by closing, or overtaken; the window is gone
            self.busy = self.saving = False
            self.toolbar.set_sensitive(True)
            self.test.set_sensitive(not self.forget.get_active())
            if problem:
                self.warn(problem)
                return
            if save:
                self.saved = prefs
                if forget:
                    self.provider.set_selected(0)
                self.key.set_text("")
                self.forget.set_active(False)
                self.refresh_provider()
                self.save_button.set_sensitive(False)
                self.dirty = False
            self.warn(notice)
            if save and self.leave and not notice:
                self.closing = True
                self.destroy()
            elif not notice:
                self.toasts.add_toast(
                    Adw.Toast(title="Settings saved" if save else "The model responded.")
                )

        Thread(target=worker, daemon=True).start()


def main():
    app = Adw.Application(application_id=config.APP_ID)
    app.connect("activate", lambda a: (a.get_active_window() or Preferences(a)).present())
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
