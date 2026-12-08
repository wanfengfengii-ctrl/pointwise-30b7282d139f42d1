from dataclasses import asdict, dataclass
import json
import sqlite3


class RequestConflict(ValueError):
    pass


@dataclass(frozen=True)
class AiringReceipt:
    receipt_id: int
    call_id: str
    sequence: int
    tick: int
    edition_id: str
    kind: str
    source_menu: str
    announced_menu: str
    prompt: str
    key: str | None
    revision_id: str | None
    recording_title: str | None
    recording_ticks: int | None
    intro_id: int | None = None
    spoken_key: str | None = None
    basis_receipt_ids: str | None = None


_RECEIPT_FIELDS = (
    'receipt_id', 'call_id', 'sequence', 'tick', 'edition_id', 'kind', 'source_menu',
    'announced_menu', 'prompt', 'key', 'revision_id', 'recording_title', 'recording_ticks',
)


def _ensure_column(db: sqlite3.Connection, table: str, name: str, declaration: str) -> None:
    columns = {row['name'] for row in db.execute(f'PRAGMA table_info({table})')}
    if name not in columns:
        db.execute(f'ALTER TABLE {table} ADD COLUMN {name} {declaration}')


def create_receipt_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS airing_receipts (
            receipt_id INTEGER PRIMARY KEY,
            call_id TEXT NOT NULL REFERENCES live_calls(call_id),
            sequence INTEGER NOT NULL,
            tick INTEGER NOT NULL,
            edition_id TEXT NOT NULL REFERENCES editions(edition_id),
            kind TEXT NOT NULL CHECK (kind IN ('menu', 'recording')),
            source_menu TEXT NOT NULL,
            announced_menu TEXT NOT NULL,
            prompt TEXT NOT NULL,
            key TEXT,
            revision_id TEXT REFERENCES recording_revisions(revision_id),
            recording_title TEXT,
            recording_ticks INTEGER,
            intro_id INTEGER,
            spoken_key TEXT,
            basis_receipt_ids TEXT,
            UNIQUE (call_id, sequence),
            CHECK ((kind = 'recording' AND revision_id IS NOT NULL AND key IS NOT NULL
                    AND recording_title IS NOT NULL AND recording_ticks > 0
                    AND recording_ticks IS NOT NULL)
                OR (kind = 'menu' AND revision_id IS NULL AND key IS NULL
                    AND recording_title IS NULL AND recording_ticks IS NULL))
        )
    ''')
    for name, declaration in (
        ('intro_id', 'INTEGER'),
        ('spoken_key', 'TEXT'),
        ('basis_receipt_ids', 'TEXT'),
    ):
        _ensure_column(db, 'airing_receipts', name, declaration)
    db.execute('''
        CREATE TABLE IF NOT EXISTS request_results (
            operation TEXT NOT NULL,
            scope TEXT NOT NULL,
            request_id TEXT NOT NULL,
            arguments TEXT NOT NULL,
            result TEXT NOT NULL,
            PRIMARY KEY (operation, scope, request_id)
        )
    ''')


def append_receipt(db: sqlite3.Connection, *, call_id: str, tick: int, edition_id: str,
                   kind: str, source_menu: str, announced_menu: str, prompt: str,
                   key: str | None = None, revision_id: str | None = None,
                   recording_title: str | None = None,
                   recording_ticks: int | None = None,
                   intro_id: int | None = None, spoken_key: str | None = None,
                   basis_receipt_ids: str | None = None) -> AiringReceipt:
    row = db.execute('''
        SELECT COALESCE(MAX(sequence), 0) + 1 AS next_sequence
        FROM airing_receipts WHERE call_id = ?
    ''', (call_id,)).fetchone()
    sequence = row['next_sequence']
    inserted = db.execute('''
        INSERT INTO airing_receipts (call_id, sequence, tick, edition_id, kind, source_menu,
            announced_menu, prompt, key, revision_id, recording_title, recording_ticks,
            intro_id, spoken_key, basis_receipt_ids)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (call_id, sequence, tick, edition_id, kind, source_menu, announced_menu, prompt,
          key, revision_id, recording_title, recording_ticks, intro_id, spoken_key,
          basis_receipt_ids))
    return load_receipt(db, inserted.lastrowid)


def _receipt_from_row(row: sqlite3.Row) -> AiringReceipt:
    data = {field: row[field] for field in _RECEIPT_FIELDS}
    data['intro_id'] = row['intro_id']
    data['spoken_key'] = row['spoken_key']
    basis = row['basis_receipt_ids']
    data['basis_receipt_ids'] = json.loads(basis) if basis is not None else None
    return AiringReceipt(**data)


def list_receipts(db: sqlite3.Connection, call_id: str) -> list[AiringReceipt]:
    rows = db.execute('SELECT * FROM airing_receipts WHERE call_id = ? ORDER BY sequence',
                      (call_id,))
    return [_receipt_from_row(row) for row in rows]


def load_receipt(db: sqlite3.Connection, receipt_id: int) -> AiringReceipt:
    row = db.execute('SELECT * FROM airing_receipts WHERE receipt_id = ?', (receipt_id,)).fetchone()
    if row is None:
        raise KeyError(receipt_id)
    return _receipt_from_row(row)


INTRO_FIELDS = ('intro_id', 'spoken_key', 'basis_receipt_ids')


def receipt_document(receipt: AiringReceipt) -> dict:
    """A receipt as reported: intro fields appear only on receipts that carry them."""
    document = asdict(receipt)
    for field in INTRO_FIELDS:
        if document[field] is None:
            document.pop(field)
    return document


def _encode(document: dict) -> str:
    return json.dumps(document, sort_keys=True, separators=(',', ':'), allow_nan=False)


def find_request_result(db: sqlite3.Connection, operation: str, scope: str, request_id: str,
                        arguments: dict) -> dict | None:
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError('request_id must be a nonempty string')
    row = db.execute('''
        SELECT arguments, result FROM request_results
        WHERE operation = ? AND scope = ? AND request_id = ?
    ''', (operation, scope, request_id)).fetchone()
    if row is None:
        return None
    if row['arguments'] != _encode(arguments):
        raise RequestConflict('request_id was committed with different arguments')
    return json.loads(row['result'])


def store_request_result(db: sqlite3.Connection, operation: str, scope: str, request_id: str,
                         arguments: dict, result: dict) -> None:
    db.execute('''
        INSERT INTO request_results (operation, scope, request_id, arguments, result)
        VALUES (?, ?, ?, ?, ?)
    ''', (operation, scope, request_id, _encode(arguments), _encode(result)))
