from contextlib import closing, contextmanager
import sqlite3

from airing.recap import create_recap_schema
from airing.receipts import create_receipt_schema
from calls.intro import create_intro_schema
from calls.menu import create_call_schema
from edition.drafts import create_draft_schema
from edition.releases import create_edition_schema
from keypad.windows import create_window_schema
from recordings.interviews import create_interview_schema
from recordings.revisions import create_revision_schema


def open_database(path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
    except BaseException:
        db.close()
        raise
    return db


def initialize_database(path) -> None:
    with closing(open_database(path)) as db, write_transaction(db):
        create_interview_schema(db)
        create_revision_schema(db)
        create_draft_schema(db)
        create_edition_schema(db)
        create_call_schema(db)
        create_receipt_schema(db)
        create_window_schema(db)
        create_intro_schema(db)
        create_recap_schema(db)


@contextmanager
def _transaction(db: sqlite3.Connection, begin: str):
    db.execute(begin)
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def read_transaction(db: sqlite3.Connection):
    return _transaction(db, 'BEGIN')


def write_transaction(db: sqlite3.Connection):
    return _transaction(db, 'BEGIN IMMEDIATE')
