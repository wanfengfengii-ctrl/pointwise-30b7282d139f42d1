from airing.receipts import AiringReceipt, append_receipt
from edition.releases import load_edition_menu
from edition.routes import route_for_key
from recordings.revisions import load_recording_revision
import json


def play_menu(db, call_id: str, edition_id: str, menu_id: str, tick: int) -> AiringReceipt:
    _, prompt = load_edition_menu(db, edition_id, menu_id)
    return append_receipt(db, call_id=call_id, tick=tick, edition_id=edition_id, kind='menu',
                          source_menu=menu_id, announced_menu=prompt.menu_id, prompt=prompt.text)


def play_selection(db, call_id: str, edition_id: str, menu_id: str, key: str,
                   tick: int, *, intro_id: int | None = None,
                   basis_receipt_ids: list[int] | None = None) -> AiringReceipt:
    routes, _ = load_edition_menu(db, edition_id, menu_id)
    entry = route_for_key(routes, key)
    recording = load_recording_revision(db, entry.revision_id)
    _, prompt = load_edition_menu(db, edition_id, entry.next_menu)
    basis = None
    if basis_receipt_ids is not None:
        basis = json.dumps([int(number) for number in basis_receipt_ids])
    return append_receipt(db, call_id=call_id, tick=tick, edition_id=edition_id, kind='recording',
                          source_menu=menu_id, announced_menu=prompt.menu_id, prompt=prompt.text,
                          key=key, revision_id=recording.revision_id,
                          recording_title=recording.title, recording_ticks=recording.ticks,
                          intro_id=intro_id, basis_receipt_ids=basis)
