from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class Interview:
    interview_id: str
    title: str
    transcript: str
    ticks: int


def create_interview_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS interviews (
            interview_id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL,
            transcript TEXT NOT NULL,
            ticks INTEGER NOT NULL CHECK (ticks > 0)
        )
    ''')


def register_interview(db, interview_id, title, transcript, ticks):
    for label, value in (('interview_id', interview_id), ('title', title),
                         ('transcript', transcript)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{label} must be a nonempty string')
    if type(ticks) is not int or not 0 < ticks <= (1 << 63) - 1:
        raise ValueError('interview ticks must be a positive signed 64-bit integer')
    inserted = db.execute('''
        INSERT INTO interviews (interview_id, title, transcript, ticks)
        VALUES (?, ?, ?, ?) ON CONFLICT(interview_id) DO NOTHING
    ''', (interview_id, title, transcript, ticks))
    if not inserted.rowcount:
        raise ValueError('interview_id is already registered')
    return Interview(interview_id, title, transcript, ticks)


def load_interview(db: sqlite3.Connection, interview_id: str) -> Interview:
    row = db.execute('''
        SELECT interview_id, title, transcript, ticks
        FROM interviews WHERE interview_id = ?
    ''', (interview_id,)).fetchone()
    if row is None:
        raise KeyError(interview_id)
    return Interview(**dict(row))
