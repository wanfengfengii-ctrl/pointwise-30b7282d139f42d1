from dataclasses import asdict, dataclass, replace
import sqlite3

from airing.receipts import AiringReceipt
from calls.menu import LiveCall


WINDOW_TICKS = 4


@dataclass(frozen=True)
class PendingDigitWindow:
    call_id: str
    announcement_id: int
    deadline: int
    prefix: str


def create_window_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS digit_windows (
            call_id TEXT PRIMARY KEY NOT NULL REFERENCES live_calls(call_id),
            announcement_id INTEGER NOT NULL REFERENCES airing_receipts(receipt_id),
            deadline INTEGER NOT NULL,
            prefix TEXT NOT NULL
        )
    ''')


def load_window(db: sqlite3.Connection, call_id: str) -> PendingDigitWindow | None:
    row = db.execute('''
        SELECT call_id, announcement_id, deadline, prefix
        FROM digit_windows WHERE call_id = ?
    ''', (call_id,)).fetchone()
    return None if row is None else PendingDigitWindow(**dict(row))


def start_window(db: sqlite3.Connection, call: LiveCall,
                 receipt: AiringReceipt) -> PendingDigitWindow:
    if (call.closed or call.announcement_id != receipt.receipt_id or call.call_id != receipt.call_id
            or call.edition_id != receipt.edition_id or call.tick != receipt.tick
            or call.current_menu != receipt.announced_menu):
        raise ValueError('a digit window requires the current actual announcement')
    window = PendingDigitWindow(call.call_id, receipt.receipt_id, receipt.tick + WINDOW_TICKS, '')
    db.execute('''
        INSERT INTO digit_windows (call_id, announcement_id, deadline, prefix)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(call_id) DO UPDATE SET announcement_id = excluded.announcement_id,
            deadline = excluded.deadline, prefix = excluded.prefix
    ''', (window.call_id, window.announcement_id, window.deadline, window.prefix))
    return window


def save_prefix(db: sqlite3.Connection, window: PendingDigitWindow,
                prefix: str) -> PendingDigitWindow:
    updated = db.execute('''
        UPDATE digit_windows SET prefix = ? WHERE call_id = ? AND announcement_id = ?
    ''', (prefix, window.call_id, window.announcement_id))
    if not updated.rowcount:
        raise ValueError('digit window is no longer active')
    return replace(window, prefix=prefix)


def discard_window(db: sqlite3.Connection, call_id: str) -> None:
    db.execute('DELETE FROM digit_windows WHERE call_id = ?', (call_id,))


def call_state(call: LiveCall, window: PendingDigitWindow | None) -> dict:
    return {**asdict(call), 'window': None if window is None else asdict(window)}
