from dataclasses import dataclass
import os

from airing.receipts import AiringReceipt, append_receipt, receipt_document
from edition.releases import load_edition, load_edition_menu
from keypad.windows import WINDOW_TICKS
from recordings.revisions import load_recording_revision


# The museum publishes one house policy for every staged opening.
INTRO_POLICY = os.environ.get('MUSEUM_INTRO_POLICY', 'live')


@dataclass(frozen=True)
class LineIntro:
    call_id: str
    edition_id: str
    intro_id: int
    policy: str
    last_prompt_receipt_id: int
    last_prompt_key: str
    announced_menu: str
    settled: bool


def create_intro_schema(db) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS staged_intros (
            call_id TEXT PRIMARY KEY NOT NULL REFERENCES live_calls(call_id),
            edition_id TEXT NOT NULL REFERENCES editions(edition_id),
            intro_id INTEGER NOT NULL,
            policy TEXT NOT NULL CHECK (policy IN ('fixed', 'live')),
            last_prompt_receipt_id INTEGER NOT NULL,
            last_prompt_key TEXT NOT NULL,
            announced_menu TEXT NOT NULL,
            settled INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1))
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS intro_receipt_marks (
            receipt_id INTEGER PRIMARY KEY NOT NULL REFERENCES airing_receipts(receipt_id),
            call_id TEXT NOT NULL REFERENCES live_calls(call_id),
            intro_id INTEGER NOT NULL,
            spoken_key TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS intro_window_scopes (
            call_id TEXT PRIMARY KEY NOT NULL REFERENCES live_calls(call_id),
            scope_receipt_id INTEGER NOT NULL
        )
    ''')


def prompt_lines(db, edition_id: str, menu_id: str) -> list[tuple[str, str]]:
    routes, _ = load_edition_menu(db, edition_id, menu_id)
    lines = []
    for entry in routes.entries:
        recording = load_recording_revision(db, entry.revision_id)
        lines.append((entry.key, f'按 {entry.key} 听{recording.title}'))
    return lines


def line_for_key(db, edition_id: str, menu_id: str, key: str) -> str:
    for spoken_key, line in prompt_lines(db, edition_id, menu_id):
        if spoken_key == key:
            return line
    raise KeyError(key)


def load_intro(db, call_id: str) -> LineIntro | None:
    row = db.execute('''
        SELECT call_id, edition_id, intro_id, policy, last_prompt_receipt_id,
               last_prompt_key, announced_menu, settled
        FROM staged_intros WHERE call_id = ?
    ''', (call_id,)).fetchone()
    if row is None:
        return None
    values = dict(row)
    values['settled'] = bool(values['settled'])
    return LineIntro(**values)


def begin_intro(db, call, root: str) -> tuple[LineIntro, AiringReceipt]:
    if INTRO_POLICY not in ('fixed', 'live'):
        raise ValueError('the museum intro policy must be fixed or live')
    lines = prompt_lines(db, call.edition_id, root)
    if not lines:
        raise ValueError('a staged call needs a root menu with storable routes')
    first_key, first_line = lines[0]
    receipt = append_receipt(db, call_id=call.call_id, tick=call.tick,
                             edition_id=call.edition_id, kind='menu',
                             source_menu=root,
                             announced_menu=root, prompt=first_line,
                             intro_id=1, spoken_key=first_key)
    mark_spoken(db, receipt.receipt_id, call.call_id, 1, first_key)
    intro = LineIntro(call.call_id, call.edition_id, 1, INTRO_POLICY,
                      receipt.receipt_id, first_key, root, False)
    db.execute('''
        INSERT INTO staged_intros (call_id, edition_id, intro_id, policy,
            last_prompt_receipt_id, last_prompt_key, announced_menu, settled)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0)
    ''', (intro.call_id, intro.edition_id, intro.intro_id, intro.policy,
          intro.last_prompt_receipt_id, intro.last_prompt_key, intro.announced_menu))
    return intro, receipt


def settle_intro(db, call_id: str) -> None:
    db.execute('UPDATE staged_intros SET settled = 1 WHERE call_id = ?', (call_id,))


def mark_spoken(db, receipt_id: int, call_id: str, intro_id: int, spoken_key: str) -> None:
    db.execute('INSERT INTO intro_receipt_marks (receipt_id, call_id, intro_id, spoken_key) '
               'VALUES (?, ?, ?, ?)', (receipt_id, call_id, intro_id, spoken_key))


def mark_window_scope(db, call_id: str, receipt_id: int) -> None:
    """Remember the first key window's reported range; later windows never widen it."""
    db.execute('''
        INSERT INTO intro_window_scopes (call_id, scope_receipt_id) VALUES (?, ?)
        ON CONFLICT(call_id) DO NOTHING
    ''', (call_id, receipt_id))


def window_scope(db, call_id: str) -> int | None:
    row = db.execute('SELECT scope_receipt_id FROM intro_window_scopes WHERE call_id = ?',
                     (call_id,)).fetchone()
    return None if row is None else row['scope_receipt_id']


def spoken_marks(db, intro: LineIntro) -> list[tuple[int, str]]:
    rows = db.execute('''
        SELECT receipt_id, spoken_key FROM intro_receipt_marks
        WHERE call_id = ? AND intro_id = ? ORDER BY receipt_id
    ''', (intro.call_id, intro.intro_id)).fetchall()
    return [(row['receipt_id'], row['spoken_key']) for row in rows]


def effective_lines(db, intro: LineIntro) -> list[tuple[int, str]]:
    """Prompts that may decide keys: every spoken line, or the fixed opening scope."""
    marks = spoken_marks(db, intro)
    if intro.policy != 'fixed':
        return marks
    scope = window_scope(db, intro.call_id)
    if scope is None:
        return marks
    return [mark for mark in marks if mark[0] <= scope]


def effective_keys(db, intro: LineIntro) -> list[str]:
    return [key for _, key in effective_lines(db, intro)]


def effective_receipt_ids(db, intro: LineIntro) -> list[int]:
    return [receipt_id for receipt_id, _ in effective_lines(db, intro)]


def intro_status(db, call) -> dict | None:
    if call.closed:
        return None
    intro = load_intro(db, call.call_id)
    if intro is None or intro.settled:
        return None
    edition = load_edition(db, call.edition_id)
    if call.current_menu != edition.root:
        return None
    return {'intro_id': intro.intro_id,
            'spoken_keys': [key for _, key in spoken_marks(db, intro)],
            'policy': intro.policy}


def intro_document(receipt: AiringReceipt) -> dict:
    return receipt_document(receipt)
