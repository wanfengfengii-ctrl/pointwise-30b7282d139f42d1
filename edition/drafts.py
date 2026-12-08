from dataclasses import asdict, dataclass
import json
import sqlite3

from edition.routes import MenuRoutes, RouteEntry


@dataclass(frozen=True)
class EditionDraft:
    draft_id: str
    root: str
    menus: dict[str, MenuRoutes]

    def to_payload(self) -> dict:
        return {
            'root': self.root,
            'menus': {
                menu_id: [asdict(entry) for entry in menu.entries]
                for menu_id, menu in self.menus.items()
            },
        }


def create_draft_schema(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS edition_drafts (
            draft_id TEXT PRIMARY KEY NOT NULL,
            document TEXT NOT NULL
        )
    ''')


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _parse_draft(draft_id, root, menus):
    if not _nonempty(draft_id) or not _nonempty(root) or not isinstance(menus, dict):
        raise ValueError('draft and root need identifiers and menus must be an object')
    parsed = {}
    for menu_id, entries in menus.items():
        if not _nonempty(menu_id) or not isinstance(entries, list):
            raise ValueError('each named menu must contain a route array')
        routes = []
        for index, entry in enumerate(entries):
            if (not isinstance(entry, dict) or set(entry) != {'key', 'revision_id', 'next_menu'}
                    or not isinstance(entry['key'], str)
                    or not _nonempty(entry['revision_id']) or not _nonempty(entry['next_menu'])):
                raise ValueError(f'invalid route shape in menu {menu_id!r} at index {index}')
            routes.append(RouteEntry(**entry))
        parsed[menu_id] = MenuRoutes(menu_id, tuple(routes))
    return EditionDraft(draft_id, root, parsed)


def store_draft(db: sqlite3.Connection, draft_id: str, root: str, menus: dict) -> EditionDraft:
    draft = _parse_draft(draft_id, root, menus)
    db.execute('''
        INSERT INTO edition_drafts (draft_id, document) VALUES (?, ?)
        ON CONFLICT(draft_id) DO UPDATE SET document = excluded.document
    ''', (draft_id, json.dumps(draft.to_payload(), sort_keys=True)))
    return draft


def load_draft(db: sqlite3.Connection, draft_id: str) -> EditionDraft:
    row = db.execute('SELECT document FROM edition_drafts WHERE draft_id = ?',
                     (draft_id,)).fetchone()
    if row is None:
        raise KeyError(draft_id)
    return _parse_draft(draft_id, **json.loads(row['document']))
