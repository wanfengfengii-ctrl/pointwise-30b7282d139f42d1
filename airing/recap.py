from dataclasses import dataclass
import json
import sqlite3

from airing.receipts import list_receipts


@dataclass(frozen=True)
class RecapSnapshot:
    recap_id: int
    call_id: str
    receipt_ids: tuple[int, ...]


def create_recap_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS call_recaps (
            recap_id INTEGER PRIMARY KEY,
            call_id TEXT NOT NULL UNIQUE REFERENCES live_calls(call_id),
            receipt_ids TEXT NOT NULL
        )
    ''')


def _snapshot(row: sqlite3.Row) -> RecapSnapshot:
    return RecapSnapshot(row['recap_id'], row['call_id'], tuple(json.loads(row['receipt_ids'])))


def seal_recap(db: sqlite3.Connection, call_id: str) -> RecapSnapshot:
    row = db.execute('''
        SELECT recap_id, call_id, receipt_ids FROM call_recaps WHERE call_id = ?
    ''', (call_id,)).fetchone()
    if row is not None:
        return _snapshot(row)
    receipt_ids = tuple(receipt.receipt_id for receipt in list_receipts(db, call_id))
    if not receipt_ids:
        raise ValueError('a recap requires an actual airing')
    inserted = db.execute('INSERT INTO call_recaps (call_id, receipt_ids) VALUES (?, ?)',
                          (call_id, json.dumps(receipt_ids)))
    return RecapSnapshot(inserted.lastrowid, call_id, receipt_ids)


def load_recap(db: sqlite3.Connection, recap_id: int) -> RecapSnapshot:
    row = db.execute('''
        SELECT recap_id, call_id, receipt_ids FROM call_recaps WHERE recap_id = ?
    ''', (recap_id,)).fetchone()
    if row is None:
        raise KeyError(recap_id)
    return _snapshot(row)
