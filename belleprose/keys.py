"""Keys are scoped to an exact endpoint, including the path.

Concurrent lookups of one slot share a single secret-tool subprocess.
Nothing is retained between calls, so a key replaced or removed in another
process is picked up by the next lookup, exactly as before. Store and clear
detach any in-flight lookup of the slot, so a lookup started afterwards
never receives a result that predates the change, and a completing lookup
never repopulates detached state.
"""

import subprocess
import threading

_inflight = {}
_lock = threading.Lock()


class _Pending:
    """One in-flight lookup, shared by concurrent callers of the same slot."""

    def __init__(self):
        self.event = threading.Event()
        self.token = ""
        self.error = None


def _slot(settings):
    # Reuse the original slot for an imported key, including replacement and removal.
    app = "proofmark" if settings.legacy_key else "belleprose"
    return app, settings.provider, settings.url


def _run(args, value):
    try:
        result = subprocess.run(args, input=value or "", capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("Unlock your login keyring and try again.") from None
    if result.returncode:
        raise ValueError("Check the login keyring or enter a new API key.")
    return result.stdout.strip()


def keyring(settings, operation="lookup", value=None):
    app, provider, url = _slot(settings)
    slot = (app, provider, url)
    args = ["/usr/bin/secret-tool", operation]
    if operation == "store":
        args += ["--label=Belleprose · " + provider]
    args += ["application", app, "provider", provider, "endpoint", url]
    if operation != "lookup":
        # Detach any in-flight lookup of this slot: lookups started after this
        # point must not receive a result that predates the change.
        with _lock:
            _inflight.pop(slot, None)
        return _run(args, value)
    with _lock:
        pending = _inflight.get(slot)
        owner = pending is None
        if owner:
            pending = _inflight[slot] = _Pending()
    if not owner:
        pending.event.wait()
        if pending.error is not None:
            raise pending.error
        return pending.token
    try:
        token = _run(args, value)
    except BaseException as exc:
        with _lock:
            if _inflight.get(slot) is pending:
                del _inflight[slot]
        pending.error = exc
        pending.event.set()
        raise
    with _lock:
        # Identity check: a store/clear may have detached this lookup and a
        # newer one may hold the slot now; never remove or overwrite that.
        if _inflight.get(slot) is pending:
            del _inflight[slot]
    pending.token = token
    pending.event.set()
    return token
