"""Public preferences. Credentials live separately in Secret Service."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from urllib.parse import urlsplit

PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "belleprose/settings.json"
LEGACY_PATH = PATH.parent.parent / "proofmark/settings.json"
APP_ID = "ch.lkmc.Belleprose"
PREVIOUS_APP_ID = "ch.adartes.Belleprose"
UUID = "belleprose@lkmc.ch"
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
}
STYLES = {"clear": "Clearer", "brief": "Shorter", "formal": "More formal", "warm": "Friendlier"}


def identity(name):
    return name.casefold().strip().removesuffix(".desktop")


def valid_model_id(value):
    return isinstance(value, str) and 0 < len(value) <= 180 and value.isprintable() and value == value.strip()


def ollama_cloud(value):
    return bool(re.search(r"[:-]cloud(?:$|:)", value, re.I))


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    languages: tuple[str, ...] = ("en_US",)
    grammar: bool = True
    excluded: tuple[str, ...] = ()
    custom_words: tuple[str, ...] = ()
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
            identity(PREVIOUS_APP_ID),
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
        if any(
            not isinstance(w, str)
            or not w
            or len(w) > 64
            or not w.isprintable()
            or w != w.strip()
            for w in self.custom_words
        ) or len({w.casefold() for w in self.custom_words}) != len(self.custom_words):
            raise ValueError("Check the always-ignored words.")
        if self.legacy_key and not self.use_key:
            raise ValueError("Check the saved key for this provider.")
        if (
            any(not isinstance(code, str) or code not in LANGUAGES for code in self.languages)
            or len(set(self.languages)) != len(self.languages)
        ):
            raise ValueError("Check the selected spelling dictionaries.")
        if self.style not in STYLES or self.provider not in PROVIDERS:
            raise ValueError("Choose a provider and rewrite style.")
        if self.provider == "off":
            if self.automatic or self.use_key:
                raise ValueError("Choose a provider first.")
            return self
        self.validate_endpoint()
        if not valid_model_id(self.model):
            raise ValueError("Enter the model ID from your provider.")
        if self.provider == "ollama" and ollama_cloud(self.model):
            raise ValueError("Choose a locally installed Ollama model.")
        if self.remote and self.consent != self.destination:
            raise ValueError("Allow sending text to this provider before continuing.")
        return self

    def validate_endpoint(self):
        """Model discovery can validate a destination before a model is selected."""
        if self.provider not in PROVIDERS or self.provider == "off":
            raise ValueError("Choose a provider first.")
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
        if self.remote and parsed.scheme != "https":
            raise ValueError("Use HTTPS for external providers.")
        return parsed


def load(*, legacy=False):
    """Only the settings window previews a previous installation before Save."""
    try:
        path = LEGACY_PATH if legacy else PATH
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("excluded", []), list):
            raise ValueError
        data["excluded"] = tuple(data.get("excluded", []))
        if "language" in data and "languages" not in data:
            language = data.pop("language")
            data["languages"] = [] if language == "off" else [language]
        if "languages" in data:
            if not isinstance(data["languages"], list):
                raise ValueError
            data["languages"] = tuple(data["languages"])
        if "custom_words" in data:
            if not isinstance(data["custom_words"], list):
                raise ValueError
            data["custom_words"] = tuple(data["custom_words"])
        if legacy:
            data["legacy_key"] = data.get("use_key", False)
        return Settings(**data).validate()
    except FileNotFoundError:
        return Settings()
    except (ValueError, TypeError, OSError, RecursionError):
        raise ValueError(
            "Belleprose paused because its settings could not be read. Save them again."
        ) from None


def ignore_word(word):
    """Add a word to the saved always-ignored words and return the new settings."""
    settings = load()
    if all(word.casefold() != known.casefold() for known in settings.custom_words):
        words = sorted((*settings.custom_words, word), key=str.casefold)
        settings = replace(settings, custom_words=tuple(words))
        save(settings)
    return settings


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
