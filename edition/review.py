from dataclasses import dataclass

from edition.drafts import EditionDraft
from edition.routes import validate_route_key
from recordings.revisions import FrozenRecording, load_recording_revision


@dataclass(frozen=True)
class DraftIssue:
    code: str
    menu: str
    key: str | None = None
    reference: str | None = None


@dataclass(frozen=True)
class DraftReview:
    issues: tuple[DraftIssue, ...]
    recordings: dict[str, FrozenRecording]


class DraftRejected(ValueError):
    def __init__(self, issues: tuple[DraftIssue, ...]):
        super().__init__('draft has unresolved review issues')
        self.issues = issues


def reachable_menus(draft: EditionDraft) -> set[str]:
    if draft.root not in draft.menus:
        return set()
    visited = {draft.root}
    pending = [draft.root]
    while pending:
        menu_id = pending.pop()
        for entry in draft.menus[menu_id].entries:
            successor = entry.next_menu
            if successor in draft.menus and successor not in visited:
                visited.add(successor)
                pending.append(successor)
    return visited


def review_draft(db, draft: EditionDraft) -> DraftReview:
    issues = []
    recordings = {}
    missing_revisions = set()
    if draft.root not in draft.menus:
        issues.append(DraftIssue('missing_root', draft.root))

    for menu_id, menu in sorted(draft.menus.items()):
        seen = set()
        for entry in menu.entries:
            if not validate_route_key(entry.key):
                issues.append(DraftIssue('invalid_key', menu_id, entry.key))
            if entry.key in seen:
                issues.append(DraftIssue('duplicate_key', menu_id, entry.key))
            seen.add(entry.key)
            if entry.next_menu not in draft.menus:
                issues.append(DraftIssue('missing_next_menu', menu_id, entry.key, entry.next_menu))
            if entry.revision_id not in recordings and entry.revision_id not in missing_revisions:
                try:
                    recordings[entry.revision_id] = load_recording_revision(db, entry.revision_id)
                except KeyError:
                    missing_revisions.add(entry.revision_id)
            if entry.revision_id in missing_revisions:
                issues.append(DraftIssue('missing_recording', menu_id, entry.key, entry.revision_id))

    if draft.root in draft.menus:
        for menu_id in sorted(draft.menus.keys() - reachable_menus(draft)):
            issues.append(DraftIssue('unreachable_menu', menu_id))
    return DraftReview(tuple(issues), recordings)
