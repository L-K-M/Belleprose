from dataclasses import dataclass


@dataclass(frozen=True)
class Edit:
    """Half-open Python character offsets into the checked string."""

    start: int
    end: int
    replacement: str
    reason: str
    kind: str
    options: tuple[str, ...] = ()  # further replacements, best first after ``replacement``
    sure: bool = True  # False for a distant guess, which "Apply all" leaves alone
