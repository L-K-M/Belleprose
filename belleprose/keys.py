"""Keys are scoped to an exact endpoint, including the path."""

import subprocess


def keyring(settings, operation="lookup", value=None):
    args = ["/usr/bin/secret-tool", operation]
    if operation == "store":
        args += ["--label=Belleprose · " + settings.provider]
    # Reuse the original slot for an imported key, including replacement and removal.
    app = "proofmark" if settings.legacy_key else "belleprose"
    args += ["application", app, "provider", settings.provider, "endpoint", settings.url]
    try:
        result = subprocess.run(args, input=value or "", capture_output=True, text=True, timeout=45)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise ValueError("Unlock your login keyring and try again.") from None
    if result.returncode:
        if operation == "clear" and result.returncode == 1 and not result.stderr.strip():
            return ""
        raise ValueError("Check the login keyring or enter a new API key.")
    return result.stdout.strip()
