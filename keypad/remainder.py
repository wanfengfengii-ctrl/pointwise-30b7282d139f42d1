from collections import deque


class DigitCursor:
    def __init__(self, digits: str):
        self._remaining = deque(digits)

    def take(self) -> str:
        return self._remaining.popleft()

    def prepend(self, digits: str) -> None:
        self._remaining.extendleft(reversed(digits))

    def has_next(self) -> bool:
        return bool(self._remaining)
