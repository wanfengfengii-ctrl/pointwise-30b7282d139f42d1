from dataclasses import dataclass
from typing import Literal

from edition.routes import MenuRoutes
from keypad.matching import longest_complete_prefix
from keypad.windows import PendingDigitWindow


@dataclass(frozen=True)
class ExpiryDecision:
    kind: Literal['pending', 'selection', 'clear']
    key: str | None = None
    remainder: str = ''


def resolve_expiry(window: PendingDigitWindow, menu: MenuRoutes, tick: int) -> ExpiryDecision:
    if not window.prefix or window.deadline is None or tick < window.deadline:
        return ExpiryDecision('pending')
    key = longest_complete_prefix(menu, window.prefix)
    if key is None:
        return ExpiryDecision('reannounce')
    return ExpiryDecision('selection', key=key, remainder=window.prefix[len(key):])


def resolve_intro_expiry(window: PendingDigitWindow, keys: list[str], tick: int) -> ExpiryDecision:
    if not window.prefix or window.deadline is None or tick < window.deadline:
        return ExpiryDecision('pending')
    complete = max((key for key in keys if window.prefix.startswith(key) and key), key=len,
                   default=None)
    if complete is None:
        return ExpiryDecision('clear')
    return ExpiryDecision('selection', key=complete, remainder=window.prefix[len(complete):])
