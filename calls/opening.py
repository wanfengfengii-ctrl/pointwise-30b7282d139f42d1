from dataclasses import asdict

from airing.playout import play_menu
from calls.menu import create_live_call, set_announced_menu
from calls.timing import validate_tick
from edition.releases import load_edition
from keypad.windows import call_state, start_window


def open_call(db, call_id: str, edition_id: str, tick: int) -> dict:
    if not isinstance(edition_id, str) or not edition_id.strip():
        raise ValueError('edition_id must be a nonempty string')
    validate_tick(tick)
    edition = load_edition(db, edition_id)
    call = create_live_call(db, call_id, edition.edition_id, tick)
    receipt = play_menu(db, call.call_id, call.edition_id, edition.root, tick)
    call = set_announced_menu(db, call, receipt.receipt_id)
    window = start_window(db, call, receipt)
    return {**call_state(call, window), 'airings': [asdict(receipt)]}
