from dataclasses import dataclass
import sqlite3

from recordings.excerpts import select_excerpt
from recordings.interviews import load_interview


@dataclass(frozen=True)
class FrozenRecording:
    revision_id: str
    interview_id: str
    title: str
    start_tick: int
    end_tick: int
    ticks: int


def create_revision_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS recording_revisions (
            revision_id TEXT PRIMARY KEY NOT NULL,
            interview_id TEXT NOT NULL REFERENCES interviews(interview_id),
            title TEXT NOT NULL,
            start_tick INTEGER NOT NULL CHECK (start_tick >= 0),
            end_tick INTEGER NOT NULL CHECK (end_tick > start_tick)
        )
    ''')


def freeze_recording(db, revision_id, interview_id, title, start_tick, end_tick):
    for label, value in (('revision_id', revision_id), ('interview_id', interview_id),
                         ('title', title)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{label} must be a nonempty string')
    original = load_interview(db, interview_id)
    window = select_excerpt(original, start_tick, end_tick)
    inserted = db.execute('''
        INSERT INTO recording_revisions (revision_id, interview_id, title, start_tick, end_tick)
        VALUES (?, ?, ?, ?, ?) ON CONFLICT(revision_id) DO NOTHING
    ''', (revision_id, interview_id, title, window.start_tick, window.end_tick))
    if not inserted.rowcount:
        raise ValueError('revision_id is already frozen')
    return FrozenRecording(revision_id, interview_id, title, window.start_tick,
                           window.end_tick, window.ticks)


def load_recording_revision(db: sqlite3.Connection, revision_id: str) -> FrozenRecording:
    row = db.execute('''
        SELECT revision_id, interview_id, title, start_tick, end_tick,
               end_tick - start_tick AS ticks
        FROM recording_revisions WHERE revision_id = ?
    ''', (revision_id,)).fetchone()
    if row is None:
        raise KeyError(revision_id)
    return FrozenRecording(**dict(row))
