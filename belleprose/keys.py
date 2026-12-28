"""Keys are scoped to an exact endpoint, including the path.

Concurrent lookups of one slot share a single secret-tool subprocess.
Nothing is retained between calls, so a key replaced or removed in another
process is picked up by the next lookup, exactly as before. Store and clear
detach in-flight lookups of the slot at both ends of the write: a lookup
that started before the write keeps its own result, as without coalescing,
while a lookup that started during the write must not deliver a result that
may predate the write's commit after the write returns, so its callers
retry with a fresh subprocess instead.
"""

import subprocess
import threading

_inflight = {}
_writing = {}
_lock = threading.Lock()


class _Pending:
    """One in-flight lookup, shared by concurrent callers of the same slot."""

    def __init__(self, during_write):
        self.event = threading.Event()
        self.token = ""
        self.error = None
        # Whether a write of this slot was already running when the lookup started.
        self.during_write = during_write
        # Set when a write detaches this lookup: the result may predate that
        # write's commit, so it must not be delivered and callers retry.
        self.retry = False


def _slot(settings):
    # Reuse the original slot for an imported key, including replacement and removal.
    app = "proofmark" if settings.legacy_key else "belleprose"
    return app, settings.provider, settings.url


def _detach(pending):
    """Mark a detached lookup so its result is never delivered; callers retry."""
    pending.retry = True
    pending.event.set()


def _run(slot, operation, value):
    app, provider, url = slot
    args = ["/usr/bin/secret-tool", operation]
    if operation == "store":
        args += ["--label=Belleprose · " + provider]
    args += ["application", app, "provider", provider, "endpoint", url]
    try:
        result = subprocess.run(args, input=value or "", capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("Unlock your login keyring and try again.") from None
    if result.returncode:
        raise ValueError("Check the login keyring or enter a new API key.")
    return result.stdout.strip()


def keyring(settings, operation="lookup", value=None):
    slot = _slot(settings)
    if operation != "lookup":
        with _lock:
            _writing[slot] = _writing.get(slot, 0) + 1
            # Detach earlier lookups so lookups started during the write never
            # attach to a result that predates it. A lookup that itself started
            # during an earlier write is detached for retry as well.
            pending = _inflight.pop(slot, None)
            if pending is not None and pending.during_write:
                _detach(pending)
        try:
            return _run(slot, operation, value)
        finally:
            with _lock:
                _writing[slot] -= 1
                if not _writing[slot]:
                    del _writing[slot]
                # Detach lookups that started during this write: their
                # subprocess may have read the keyring before the write
                # committed, so the result must not reach a caller after the
                # write returns. Any lookup still registered here started after
                # this write began, so all of them retry with a fresh lookup.
                pending = _inflight.pop(slot, None)
                if pending is not None:
                    _detach(pending)
    while True:
        with _lock:
            pending = _inflight.get(slot)
            owner = pending is None
            if owner:
                pending = _inflight[slot] = _Pending(_writing.get(slot, 0) > 0)
        if not owner:
            pending.event.wait()
            if pending.error is not None:
                raise pending.error
            if pending.retry:
                continue
            return pending.token
        try:
            token = _run(slot, operation, value)
        except BaseException as exc:
            with _lock:
                if _inflight.get(slot) is pending:
                    del _inflight[slot]
                    pending.error = exc
                    pending.event.set()
                    raise
                if not pending.retry:
                    # Detached at a write start: this lookup began before that
                    # write, so its own error is delivered as without coalescing.
                    pending.error = exc
                    pending.event.set()
                    raise
                pending.event.set()
            continue
        with _lock:
            if _inflight.get(slot) is pending:
                del _inflight[slot]
                pending.token = token
                pending.event.set()
                return token
            if not pending.retry:
                # Detached at a write start: this lookup began before that
                # write, so delivering its own result matches uncached behavior.
                pending.token = token
                pending.event.set()
                return token
            pending.event.set()
        # Detached by a write that was already running: the result may predate
        # that write's commit, so retry instead of delivering it after the write.
