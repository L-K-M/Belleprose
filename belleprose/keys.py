"""Keys are scoped to an exact endpoint, including the path.

Lookups are cached per slot for the life of the process: automatic checks
would otherwise spawn secret-tool after every typing pause. Store and clear
invalidate the slot; changes made outside this process appear after a
restart.
"""

import subprocess
import threading

_cache = {}
_lock = threading.Lock()


def _slot(settings):
    # Reuse the original slot for an imported key, including replacement and removal.
    app = "proofmark" if settings.legacy_key else "belleprose"
    return app, settings.provider, settings.url


def keyring(settings, operation="lookup", value=None):
    app, provider, url = _slot(settings)
    args = ["/usr/bin/secret-tool", operation]
    if operation == "store":
        args += ["--label=Belleprose · " + provider]
    args += ["application", app, "provider", provider, "endpoint", url]
    if operation == "lookup":
        with _lock:
            cached = _cache.get((app, provider, url))
        if cached is not None:
            return cached
    try:
        result = subprocess.run(args, input=value or "", capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("Unlock your login keyring and try again.") from None
    if result.returncode:
        raise ValueError("Check the login keyring or enter a new API key.")
    token = result.stdout.strip()
    with _lock:
        if operation == "lookup":
            _cache[(app, provider, url)] = token
        else:
            _cache.pop((app, provider, url), None)
    return token
