from dataclasses import dataclass
from typing import Literal

from edition.routes import MenuRoutes
from keypad.matching import longest_complete_prefix
from keypad.windows import PendingDigitWindow


@dataclass(frozen=True)
class ExpiryDecision:
    kind: Literal['pending', 'selection', 'reannounce']
    key: str | None = None
    remainder: str = ''


def resolve_expiry(window: PendingDigitWindow, menu: MenuRoutes, tick: int) -> ExpiryDecision:
    if tick < window.deadline:
        return ExpiryDecision('pending')
    key = longest_complete_prefix(menu, window.prefix)
    if key is None:
        return ExpiryDecision('reannounce')
    return ExpiryDecision('selection', key=key, remainder=window.prefix[len(key):])
