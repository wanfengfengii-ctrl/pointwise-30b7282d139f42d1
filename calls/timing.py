from dataclasses import replace
import sqlite3

from calls.menu import LiveCall
from keypad.windows import WINDOW_TICKS


def validate_tick(tick: int) -> None:
    if type(tick) is not int or not -(1 << 63) <= tick <= (1 << 63) - 1 - WINDOW_TICKS:
        raise ValueError('tick must be an integer that leaves room for a four-tick window')


def advance_clock(db: sqlite3.Connection, call: LiveCall, tick: int) -> LiveCall:
    validate_tick(tick)
    if tick < call.tick:
        raise ValueError(f'tick must be at least {call.tick}')
    if tick != call.tick:
        db.execute('UPDATE live_calls SET tick = ? WHERE call_id = ?', (tick, call.call_id))
    return replace(call, tick=tick)
