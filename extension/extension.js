import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const BUS = 'ch.lkmc.Belleprose.Service';
const PATH = '/ch/lkmc/Belleprose';
const actions = ['review', 'apply', 'ignore', 'check', 'rewrite', 'pause'];
const kinds = {spelling: 'Spelling', grammar: 'Grammar', model: 'Model', rewrite: 'Rewrite'};
const itemKinds = new Set(Object.keys(kinds));

function validRect(rect) {
    return Array.isArray(rect) && rect.length === 4 &&
        rect.every(value => typeof value === 'number' && Number.isFinite(value));
}

function label(text, style, strength = 1) {
    // The Shell's CSS has no opacity property, so quieter text is set on the actor.
    const widget = new St.Label({text, style_class: style, x_expand: true,
        opacity: Math.round(255 * strength)});
    widget.clutter_text.line_wrap = true;
    widget.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
    widget.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    return widget;
}

function button(title, callback, style = '') {
    const widget = new St.Button({label: title,
        style_class: 'notification-button belleprose-button ' + style,
        accessible_name: title, can_focus: false, reactive: true});
    widget.connect('clicked', callback);
    return widget;
}

export default class Belleprose extends Extension {
    static parseState(raw) {
        if (typeof raw !== 'string')
            return null;
        try {
            const state = JSON.parse(raw);
            if (!state || typeof state !== 'object' || Array.isArray(state) ||
                typeof state.window !== 'string' || !Number.isInteger(state.revision) ||
                state.revision < 0 || !Array.isArray(state.items))
                return null;
            const items = [];
            for (const item of state.items) {
                if (!item || typeof item !== 'object' || Array.isArray(item) ||
                    typeof item.old !== 'string' || typeof item.new !== 'string' ||
                    !itemKinds.has(item.kind))
                    continue;
                items.push({
                    old: item.old,
                    new: item.new,
                    reason: typeof item.reason === 'string' ? item.reason : '',
                    kind: item.kind,
                    rect: validRect(item.rect) ? item.rect : null,
                    options: Array.isArray(item.options)
                        ? item.options.filter(option => typeof option === 'string') : [],
                    sure: item.sure === true,
                });
            }
            return {
                window: state.window,
                revision: state.revision,
                items,
                message: typeof state.message === 'string' ? state.message : '',
                opened: state.opened === true,
                index: Number.isInteger(state.index) ? Math.max(0, state.index) : 0,
                notice: state.notice === true,
                paused: state.paused === true,
                enabled: state.enabled === true,
            };
        } catch {
            return null;
        }
    }

    enable() {
        this._actors = [];
        this._handles = [];
        this._keys = this.getSettings();
        this._alive = true;
        this._index = 0;
        this._timer = 0;
        this._sequence = 0;
        this._noticeOnly = false;
        this._signals = [
            [global.display, 'notify::focus-window', () => this._focus()],
            [Main.overview, 'showing', () => this._focus(true)],
            [Main.overview, 'hidden', () => this._focus()],
            [Main.sessionMode, 'updated', () => this._focus()],
            [global.stage, 'captured-event', (_stage, event) => {
                if (this._open && event.type() === Clutter.EventType.KEY_PRESS &&
                    event.get_key_symbol() === Clutter.KEY_Escape) {
                    this._close();
                    return Clutter.EVENT_STOP;
                }
                return Clutter.EVENT_PROPAGATE;
            }],
        ].map(([obj, event, cb]) => [obj, obj.connect(event, cb)]);
        for (const action of actions) {
            Main.wm.addKeybinding('belleprose-' + action, this._keys,
                Meta.KeyBindingFlags.IGNORE_AUTOREPEAT, Shell.ActionMode.NORMAL,
                () => this._action(action));
        }
        this._subscription = Gio.DBus.session.signal_subscribe(BUS, BUS, 'Update', PATH, null,
            Gio.DBusSignalFlags.NONE, (_bus, _sender, _path, _iface, _name, params) => {
                if (!this._alive)
                    return;
                let state;
                try {
                    state = Belleprose.parseState(params.deepUnpack()[0]);
                } catch {
                    return;
                }
                if (!state || !this._window || state.window !== this._token)
                    return;
                if (state.revision !== this._state?.revision) {
                    // After Ignore the service says where to continue.
                    this._index = state.index ?? 0;
                    this._open = state.opened;
                    // A message without a model result is a notice: never mix it with Apply and Ignore.
                    this._noticeOnly = !state.items.length || state.notice === true;
                } else if (state.message !== this._state.message) {
                    if (state.message) {
                        this._open = state.opened;
                        this._noticeOnly = state.notice === true || !state.items.length;
                    } else {
                        this._noticeOnly = false;
                    }
                }
                this._state = state;
                this._index = Math.min(this._index, Math.max(0, state.items.length - 1));
                if (!state.items.length && !state.message)
                    this._open = false;
                this._draw();
            });
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, BUS, Gio.BusNameWatcherFlags.AUTO_START,
            () => this._focus(), () => this._clear());
        this._focus();
    }

    _call(method, signature, args) {
        Gio.DBus.session.call(BUS, PATH, BUS, method, new GLib.Variant(signature, args),
            null, Gio.DBusCallFlags.NONE, 4000, null, (bus, result) => {
                try {
                    bus.call_finish(result);
                } catch {
                    if (this._alive && method === 'Action')
                        Main.notify('Belleprose', 'Start the Belleprose service and try again.');
                }
            });
    }

    _detach() {
        for (const id of this._handles)
            this._window.disconnect(id);
        this._handles = [];
        this._window = null;
    }

    _focus(hidden = false) {
        if (!this._alive)
            return;
        this._detach();
        this._clear();
        this._token = String(++this._sequence);
        const win = hidden || Main.overview.visible || Main.sessionMode.isLocked
            ? null : global.display.focus_window;
        let app = '';
        if (win) {
            this._window = win;
            app = Shell.WindowTracker.get_default().get_window_app(win)?.get_id()
                ?? win.get_gtk_application_id() ?? win.get_wm_class() ?? '';
            for (const signal of ['position-changed', 'size-changed'])
                this._handles.push(win.connect(signal, () => this._draw()));
        }
        this._call('Window', '(sis)', [this._token, win?.get_pid() ?? 0, app]);
    }

    _action(action) {
        if (action === 'review') {
            if (!this._state?.items.length) {
                if (this._state?.message) {
                    this._open = true;
                    this._draw();
                } else {
                    this._call('Action', '(sui)', ['review', 0, 0]);
                }
                return;
            }
            if (!this._open && this._state.message) {
                // A badge that shows "!" leads to the message, not to the first suggestion.
                this._noticeOnly = this._open = true;
                this._draw();
                return;
            }
            this._show(this._open && !this._noticeOnly ? (this._index + 1) % this._state.items.length : 0);
            return;
        }
        // A notice hides the suggestions, so there is nothing to apply or ignore.
        if ((action === 'ignore' || action.startsWith('apply')) &&
            (!this._open || this._noticeOnly || !this._state?.items.length))
            return;
        this._call('Action', '(sui)', [action, this._state?.revision ?? 0, this._index]);
    }

    _show(index) {
        if (this._open && this._noticeOnly) {
            // Choosing a suggestion answers the notice. A check in progress goes on.
            if (!this._state.message.endsWith('…'))
                this._action('dismiss');
            this._state = {...this._state, message: ''};
        }
        this._noticeOnly = false;
        this._index = index;
        this._open = true;
        this._draw();
    }

    _close() {
        this._open = false;
        if (this._noticeOnly && this._state?.message) {
            this._action('dismiss');
            if (!this._state.items.length) {
                this._clear();
                return;
            }
            // The underlines stay; the service confirms with the same items and no message.
            this._noticeOnly = false;
            this._state = {...this._state, message: ''};
        }
        this._draw();
    }

    _removeActors() {
        if (this._timer)
            GLib.Source.remove(this._timer);
        this._timer = 0;
        for (const actor of this._actors)
            actor.destroy();
        this._actors = [];
    }

    _clear() {
        this._removeActors();
        this._state = null;
        this._open = false;
        this._noticeOnly = false;
        this._index = 0;
    }

    _place(actor, x, y) {
        this._actors.push(actor);
        actor.set_position(Math.round(x), Math.round(y));
        Main.layoutManager.addChrome(actor);
    }

    _draw() {
        this._removeActors();
        if (!this._state || !this._window || this._window !== global.display.focus_window ||
            Main.overview.visible || Main.sessionMode.isLocked)
            return;
        const {items, message} = this._state;
        if (!items.length && !message)
            return;
        const frame = this._window.get_frame_rect();
        const area = Main.layoutManager.getWorkAreaForMonitor(this._window.get_monitor());
        const scale = St.ThemeContext.get_for_stage(global.stage).scale_factor;
        let anchor = null;
        let count = 0;
        items.forEach((item, i) => {
            if (!item.rect)
                return;
            const [dx, dy, width, height] = item.rect;
            const x = frame.x + dx;
            const y = frame.y + dy + height;
            if (dx < 0 || dy < 0 || dx + width > frame.width || dy + height > frame.height ||
                x < area.x || y < area.y || x + width > area.x + area.width || y > area.y + area.height)
                return;
            // The visible line is thin. Its button reaches a little above and below, centred on it.
            const thickness = 3 * scale;
            const [lineWidth, hitWidth] = [Math.max(width, 5), Math.max(width, 12 * scale)];
            const hitHeight = 11 * scale;
            const visual = new St.Widget({width: lineWidth, height: thickness,
                style_class: 'belleprose-line' + (item.kind === 'spelling' ? ' belleprose-spell' : ''),
                x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
            const line = new St.Button({child: visual, width: hitWidth, height: hitHeight,
                style_class: 'belleprose-hit' +
                    (this._open && !this._noticeOnly && i === this._index ? ' belleprose-hit-selected' : ''),
                reactive: true, accessible_name: 'Review ' + item.old});
            line.connect('clicked', () => this._show(i));
            this._place(line, x - (hitWidth - lineWidth) / 2, y - (hitHeight - thickness) / 2);
            if (!this._noticeOnly && i === this._index)
                anchor = {x, y, height};
            count++;
        });
        if (!this._open && count === items.length && !message)
            return;
        const right = area.x + area.width - 8 * scale;
        const bottom = area.y + area.height - 8 * scale;
        const x = anchor?.x ?? Math.min(frame.x + frame.width, right) - 70 * scale;
        const y = anchor?.y ?? Math.max(frame.y, area.y) + 44 * scale;
        // As wide as its content, up to 366 px and the work area. "max-width" counts the content
        // only: the padding and border of .belleprose-sheet take 30 px.
        let room = Math.min(336 * scale, area.width - 46 * scale);
        let card;
        if (this._open) {
            card = this._card(this._noticeOnly ? null : items[this._index],
                this._noticeOnly ? message : '', items);
        } else {
            const accessibleName = message ? 'Show message' : items.length === 1
                ? 'Review 1 suggestion' : `Review ${items.length} suggestions`;
            card = new St.Button({label: message ? '!' : String(items.length),
                style_class: 'belleprose-badge', reactive: true, accessible_name: accessibleName});
            card.connect('clicked', () => this._action('review'));
        }
        this._place(card, 0, 0);
        if (this._open) {
            // Large system text makes the buttons wider. They must not stick out of the card.
            const buttons = card.get_last_child().get_preferred_width(-1)[1];
            room = Math.min(Math.max(room, buttons), area.width - 46 * scale);
            card.style = 'max-width: ' + Math.ceil(room / scale) + 'px;';
        }
        if (card._options) {
            // The row of further spellings keeps to the card's width; the first ones are the closest.
            while (card._options.get_n_children() > 1 &&
                card._options.get_preferred_width(-1)[1] > room)
                card._options.get_last_child().destroy();
        }
        const width = card.get_preferred_width(-1)[1];
        const height = card.get_preferred_height(width)[1];
        const top = y + 7 * scale + height > bottom
            ? y - (anchor?.height ?? 0) - height - 6 * scale : y + 7 * scale;
        card.set_position(Math.round(Math.max(area.x + 8, Math.min(x, right - width))),
            Math.round(Math.max(area.y + 8, Math.min(top, bottom - height))));
        if (message && !message.endsWith('…') && this._open && this._noticeOnly) {
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 5500, () => {
                this._timer = 0;
                this._close();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _card(item, message, items) {
        const total = items.length;
        // The Shell's own popover and notification-button styles keep the card in step with the
        // system style, light or dark, and with the accent colour.
        const sheet = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL,
            style_class: 'belleprose-sheet popup-menu-content', reactive: true});
        const content = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL,
            style_class: 'belleprose-copy'});
        if (message)
            content.add_child(label(message, 'belleprose-reason'));
        if (item) {
            const about = new St.BoxLayout();
            about.add_child(label(kinds[item.kind] ?? 'Suggestion', 'belleprose-kind', 0.65));
            if (total > 1)
                about.add_child(new St.Label({text: `${this._index + 1} of ${total}`,
                    style_class: 'belleprose-count', opacity: Math.round(255 * 0.65)}));
            content.add_child(about);
            // A struck-through sentence is hard to compare, so a rewrite only dims the original.
            content.add_child(label(item.old,
                item.kind === 'rewrite' ? 'belleprose-original' : 'belleprose-original belleprose-replaced', 0.65));
            content.add_child(label(item.new, 'belleprose-proposal'));
            if (item.reason)
                content.add_child(label(item.reason, 'belleprose-reason', 0.8));
            if (item.options?.length) {
                // Further spellings from the dictionary; each one applies on click.
                const options = new St.BoxLayout({style_class: 'belleprose-options'});
                item.options.forEach((option, n) => options.add_child(
                    button(option, () => this._action('apply:' + (n + 1)), 'belleprose-option')));
                content.add_child(options);
                sheet._options = options;
            }
        }
        const scroll = new St.ScrollView({style: 'max-height: 220px;', overlay_scrollbars: true});
        scroll.set_policy(St.PolicyType.NEVER, St.PolicyType.AUTOMATIC);
        scroll.set_child(content);
        sheet.add_child(scroll);
        const row = new St.BoxLayout({style_class: 'belleprose-buttons'});
        if (item) {
            row.add_child(button('Apply', () => this._action('apply'), 'belleprose-accept'));
            row.add_child(button('Ignore', () => this._action('ignore')));
            if (total > 1)
                row.add_child(button('Next', () => this._action('review')));
            // Leaves distant dictionary guesses alone, so it needs at least two others.
            if (items.filter(other => other.sure).length > 1)
                row.add_child(button('Apply all', () => this._action('apply_all')));
        } else if (!message.endsWith('…')) {
            row.add_child(button('Settings', () => {
                Gio.DesktopAppInfo.new('ch.lkmc.Belleprose.desktop')?.launch([], null);
                this._close();
            }));
        }
        // Closing sits apart at the end of the row, as an icon, so the row holds only actions.
        row.add_child(new Clutter.Actor({x_expand: true}));
        const close = new St.Button({icon_name: 'window-close-symbolic',
            style_class: 'notification-button belleprose-close', accessible_name: 'Close',
            can_focus: false, reactive: true});
        close.connect('clicked', () => this._close());
        row.add_child(close);
        sheet.add_child(row);
        return sheet;
    }

    disable() {
        this._alive = false;
        this._call('Window', '(sis)', ['', 0, '']);
        Gio.bus_unwatch_name(this._watch);
        Gio.DBus.session.signal_unsubscribe(this._subscription);
        for (const [obj, id] of this._signals)
            obj.disconnect(id);
        for (const action of actions)
            Main.wm.removeKeybinding('belleprose-' + action);
        this._detach();
        this._clear();
        this._keys = null;
    }
}
