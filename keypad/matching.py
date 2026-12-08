from dataclasses import dataclass
from typing import Literal

from edition.routes import MenuRoutes


@dataclass(frozen=True)
class MatchDecision:
    kind: Literal['waiting', 'selection', 'invalid']
    prefix: str = ''
    key: str | None = None
    remainder: str = ''


def longest_complete_prefix(menu: MenuRoutes, digits: str) -> str | None:
    complete = (entry.key for entry in menu.entries if digits.startswith(entry.key))
    return max(complete, key=len, default=None)


def match_digit(menu: MenuRoutes, prefix: str, digit: str) -> MatchDecision:
    candidate = prefix + digit
    if any(len(entry.key) > len(candidate) and entry.key.startswith(candidate)
           for entry in menu.entries):
        return MatchDecision('waiting', prefix=candidate)
    key = longest_complete_prefix(menu, candidate)
    if key is None:
        return MatchDecision('invalid')
    return MatchDecision('selection', key=key, remainder=candidate[len(key):])


def match_intro_key(keys: list[str], prefix: str, digit: str) -> MatchDecision:
    candidate = prefix + digit
    if any(len(key) > len(candidate) and key.startswith(candidate) for key in keys):
        return MatchDecision('waiting', prefix=candidate)
    complete = max((key for key in keys if candidate.startswith(key) and key), key=len,
                   default=None)
    if complete is None:
        return MatchDecision('invalid')
    return MatchDecision('selection', key=complete, remainder=candidate[len(complete):])
