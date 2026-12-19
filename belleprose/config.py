"""Public preferences. Credentials live separately in Secret Service."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit

PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "belleprose/settings.json"
LEGACY_PATH = PATH.parent.parent / "proofmark/settings.json"
APP_ID = "ch.adartes.Belleprose"
UUID = "belleprose@adartes.ch"
# Provider display name, complete API URL, protocol
PROVIDERS = {
    "off": ("Off", "", ""),
    "ollama": ("Ollama", "http://127.0.0.1:11434/api/chat", "ollama"),
    "llama": ("llama.cpp", "http://127.0.0.1:8080/v1/chat/completions", "chat"),
    "openai": ("OpenAI", "https://api.openai.com/v1/chat/completions", "chat"),
    "anthropic": ("Anthropic", "https://api.anthropic.com/v1/messages", "messages"),
    "venice": ("Venice", "https://api.venice.ai/api/v1/chat/completions", "chat"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", "chat"),
    "custom": ("OpenAI compatible", "", "chat"),
}
LOCAL = {"ollama", "llama"}
LANGUAGES = {
    "en_US": "English (US)",
    "en_GB": "English (UK)",
    "de_DE": "German",
    "de_CH": "German (Switzerland)",
    "fr_FR": "French",
    "es_ES": "Spanish",
    "it_IT": "Italian",
    "off": "Off",
}
STYLES = {"clear": "Clearer", "brief": "Shorter", "formal": "More formal", "warm": "Friendlier"}


def identity(name):
    return name.casefold().strip().removesuffix(".desktop")


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    language: str = "en_US"
    grammar: bool = True
    excluded: tuple[str, ...] = ()
    provider: str = "off"
    url: str = ""
    model: str = ""
    consent: str = ""
    automatic: bool = False
    style: str = "clear"
    use_key: bool = False
    legacy_key: bool = False

    @property
    def remote(self):
        return self.provider not in LOCAL | {"off"} and urlsplit(self.url).hostname not in (
            "127.0.0.1",
            "::1",
        )

    @property
    def destination(self):
        return f"{self.provider}|{self.url}|{self.model}|{'auto' if self.automatic else 'manual'}"

    def allows(self, *names):
        excluded = {identity(item) for item in self.excluded} | {
            identity(APP_ID),
            "belleprose",
            "proofmark",
            "ch.adartes.proofmark",
            "gnome-shell",
        }
        return self.enabled and not any(identity(name) in excluded for name in names)

    def validate(self):
        if any(type(getattr(self, k)) is not type(v) for k, v in vars(Settings()).items()):
            raise ValueError("Check your settings and try saving again.")
        if any(not isinstance(x, str) for x in self.excluded):
            raise ValueError("Enter a list of application names.")
        if self.legacy_key and not self.use_key:
            raise ValueError("Check the saved key for this provider.")
        if self.language not in LANGUAGES or self.style not in STYLES or self.provider not in PROVIDERS:
            raise ValueError("Choose a language, provider and rewrite style.")
        if self.provider == "off":
            if self.automatic or self.use_key:
                raise ValueError("Choose a provider first.")
            return self
        if not self.model.strip() or not self.model.isprintable() or len(self.model) > 180:
            raise ValueError("Enter the model ID from your provider.")
        if self.provider not in LOCAL | {"custom"} and self.url != PROVIDERS[self.provider][1]:
            raise ValueError("Use the selected provider’s API address.")
        try:
            parsed = urlsplit(self.url)
            port = parsed.port
        except ValueError:
            raise ValueError("Check the API address and port.") from None
        if (
            not parsed.hostname
            or parsed.scheme not in {"http", "https"}
            or port == 0
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.strip("/")
            or not re.fullmatch(r"[!-~]+", self.url)
            or "\\" in self.url
        ):
            raise ValueError("Enter the complete API address without credentials or query parameters.")
        if self.provider in LOCAL:
            if parsed.hostname not in {"127.0.0.1", "::1"}:
                raise ValueError("For a local server, use 127.0.0.1 or [::1].")
            if self.provider == "ollama" and re.search(r"[:-]cloud(?:$|:)", self.model, re.I):
                raise ValueError("Choose a locally installed Ollama model.")
        if self.remote:
            if parsed.scheme != "https":
                raise ValueError("Use HTTPS for external providers.")
            if self.consent != self.destination:
                raise ValueError("Allow sending text to this provider before continuing.")
        return self


def load(*, legacy=False):
    """Only the settings window previews a previous installation before Save."""
    try:
        path = LEGACY_PATH if legacy else PATH
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("excluded", []), list):
            raise ValueError
        data["excluded"] = tuple(data.get("excluded", []))
        if legacy:
            data["legacy_key"] = data.get("use_key", False)
        return Settings(**data).validate()
    except FileNotFoundError:
        return Settings()
    except (ValueError, TypeError, OSError, RecursionError):
        raise ValueError(
            "Belleprose paused because its settings could not be read. Save them again."
        ) from None


def save(settings):
    settings.validate()
    PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PATH.parent, mode="w", encoding="utf-8", delete=False) as file:
        try:
            json.dump(asdict(settings), file, indent=2)
            file.flush()
            os.replace(file.name, PATH)
        finally:
            Path(file.name).unlink(missing_ok=True)
