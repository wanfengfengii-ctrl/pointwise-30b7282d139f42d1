from dataclasses import asdict, dataclass
import json
import sqlite3

from edition.drafts import load_draft
from edition.prompts import MenuPrompt, build_menu_prompt
from edition.review import DraftRejected, review_draft
from edition.routes import MenuRoutes, RouteEntry


@dataclass(frozen=True)
class EditionSnapshot:
    edition_id: str
    draft_id: str
    root: str


def create_edition_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS editions (
            edition_id TEXT PRIMARY KEY NOT NULL,
            draft_id TEXT NOT NULL REFERENCES edition_drafts(draft_id),
            root TEXT NOT NULL
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS edition_menus (
            edition_id TEXT NOT NULL REFERENCES editions(edition_id),
            menu_id TEXT NOT NULL,
            prompt TEXT NOT NULL,
            routes TEXT NOT NULL,
            PRIMARY KEY (edition_id, menu_id)
        )
    ''')


def publish_edition(db: sqlite3.Connection, draft_id: str, edition_id: str) -> EditionSnapshot:
    if not isinstance(edition_id, str) or not edition_id.strip():
        raise ValueError('edition_id must be a nonempty string')
    draft = load_draft(db, draft_id)
    review = review_draft(db, draft)
    if review.issues:
        raise DraftRejected(review.issues)

    inserted = db.execute('''
        INSERT INTO editions (edition_id, draft_id, root) VALUES (?, ?, ?)
        ON CONFLICT(edition_id) DO NOTHING
    ''', (edition_id, draft_id, draft.root))
    if not inserted.rowcount:
        raise ValueError('edition_id is already published')
    for menu_id, menu in sorted(draft.menus.items()):
        prompt = build_menu_prompt(menu, review.recordings)
        routes = sorted(menu.entries, key=lambda entry: entry.key)
        db.execute('''
            INSERT INTO edition_menus (edition_id, menu_id, prompt, routes)
            VALUES (?, ?, ?, ?)
        ''', (edition_id, menu_id, prompt.text, json.dumps([asdict(entry) for entry in routes])))
    return EditionSnapshot(edition_id, draft_id, draft.root)


def load_edition(db: sqlite3.Connection, edition_id: str) -> EditionSnapshot:
    row = db.execute('''
        SELECT edition_id, draft_id, root FROM editions WHERE edition_id = ?
    ''', (edition_id,)).fetchone()
    if row is None:
        raise KeyError(edition_id)
    return EditionSnapshot(**dict(row))


def load_edition_menu(db: sqlite3.Connection, edition_id: str,
                      menu_id: str) -> tuple[MenuRoutes, MenuPrompt]:
    row = db.execute('''
        SELECT prompt, routes FROM edition_menus WHERE edition_id = ? AND menu_id = ?
    ''', (edition_id, menu_id)).fetchone()
    if row is None:
        raise KeyError(menu_id)
    entries = tuple(RouteEntry(**route) for route in json.loads(row['routes']))
    return MenuRoutes(menu_id, entries), MenuPrompt(menu_id, row['prompt'])
