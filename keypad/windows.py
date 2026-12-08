from dataclasses import asdict, dataclass, replace
import sqlite3

from airing.receipts import AiringReceipt
from calls.menu import LiveCall


WINDOW_TICKS = 4


@dataclass(frozen=True)
class PendingDigitWindow:
    call_id: str
    announcement_id: int
    deadline: int | None
    prefix: str


def create_window_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS digit_windows (
            call_id TEXT PRIMARY KEY NOT NULL REFERENCES live_calls(call_id),
            announcement_id INTEGER NOT NULL REFERENCES airing_receipts(receipt_id),
            deadline INTEGER,
            prefix TEXT NOT NULL
        )
    ''')
    columns = db.execute('PRAGMA table_info(digit_windows)').fetchall()
    if next(row for row in columns if row['name'] == 'deadline')['notnull']:
        # Line-by-line introductions keep a window with an empty prefix and no deadline.
        db.execute('ALTER TABLE digit_windows RENAME TO digit_windows_old')
        db.execute('''
            CREATE TABLE digit_windows (
                call_id TEXT PRIMARY KEY NOT NULL REFERENCES live_calls(call_id),
                announcement_id INTEGER NOT NULL REFERENCES airing_receipts(receipt_id),
                deadline INTEGER,
                prefix TEXT NOT NULL
            )
        ''')
        db.execute('''
            INSERT INTO digit_windows (call_id, announcement_id, deadline, prefix)
            SELECT call_id, announcement_id, deadline, prefix FROM digit_windows_old
        ''')
        db.execute('DROP TABLE digit_windows_old')


def load_window(db: sqlite3.Connection, call_id: str) -> PendingDigitWindow | None:
    row = db.execute('''
        SELECT call_id, announcement_id, deadline, prefix
        FROM digit_windows WHERE call_id = ?
    ''', (call_id,)).fetchone()
    return None if row is None else PendingDigitWindow(**dict(row))


def start_window(db: sqlite3.Connection, call: LiveCall,
                 receipt: AiringReceipt) -> PendingDigitWindow:
    return _write_window(db, call, receipt, receipt.tick + WINDOW_TICKS)


def start_intro_window(db: sqlite3.Connection, call: LiveCall,
                       receipt: AiringReceipt) -> PendingDigitWindow:
    return _write_window(db, call, receipt, None)


def _write_window(db: sqlite3.Connection, call: LiveCall, receipt: AiringReceipt,
                  deadline: int | None) -> PendingDigitWindow:
    if (call.closed or call.announcement_id != receipt.receipt_id or call.call_id != receipt.call_id
            or call.edition_id != receipt.edition_id or call.tick != receipt.tick
            or call.current_menu != receipt.announced_menu):
        raise ValueError('a digit window requires the current actual announcement')
    window = PendingDigitWindow(call.call_id, receipt.receipt_id, deadline, '')
    db.execute('''
        INSERT INTO digit_windows (call_id, announcement_id, deadline, prefix)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(call_id) DO UPDATE SET announcement_id = excluded.announcement_id,
            deadline = excluded.deadline, prefix = excluded.prefix
    ''', (window.call_id, window.announcement_id, window.deadline, window.prefix))
    return window


def save_pending(db: sqlite3.Connection, window: PendingDigitWindow, *,
                 prefix: str, deadline: int | None) -> PendingDigitWindow:
    updated = db.execute('''
        UPDATE digit_windows SET prefix = ?, deadline = ?
        WHERE call_id = ? AND announcement_id = ?
    ''', (prefix, deadline, window.call_id, window.announcement_id))
    if not updated.rowcount:
        raise ValueError('digit window is no longer active')
    return replace(window, prefix=prefix, deadline=deadline)


def discard_window(db: sqlite3.Connection, call_id: str) -> None:
    db.execute('DELETE FROM digit_windows WHERE call_id = ?', (call_id,))


def call_state(call: LiveCall, window: PendingDigitWindow | None, *,
               intro: dict | None = None) -> dict:
    state = {**asdict(call), 'window': None if window is None else asdict(window)}
    if intro is not None:
        state['intro'] = intro
    return state
