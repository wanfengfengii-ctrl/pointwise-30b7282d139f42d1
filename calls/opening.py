from dataclasses import asdict

from airing.playout import play_menu
from airing.receipts import RequestConflict, append_receipt, find_request_result, store_request_result
from calls import intro as intro_module
from calls.menu import create_live_call, load_call, set_announced_menu
from calls.timing import validate_tick
from edition.releases import load_edition
from keypad.windows import call_state, load_window, start_intro_window, start_window


def open_call(db, call_id: str, edition_id: str, tick: int, staged: bool = False) -> dict:
    if not isinstance(edition_id, str) or not edition_id.strip():
        raise ValueError('edition_id must be a nonempty string')
    if not isinstance(staged, bool):
        raise ValueError('staged must be a boolean')
    validate_tick(tick)
    edition = load_edition(db, edition_id)
    call = create_live_call(db, call_id, edition.edition_id, tick)
    if staged:
        if not intro_module.prompt_lines(db, edition.edition_id, edition.root):
            raise ValueError('a staged call needs a root menu with at least one route')
        intro, receipt = intro_module.begin_intro(db, call, edition.root)
        call = set_announced_menu(db, call, receipt.receipt_id)
        window = start_intro_window(db, call, receipt)
        state = call_state(call, window)
        state['intro'] = intro_module.intro_status(db, call)
        return {**state, 'airings': [intro_module.intro_document(receipt)]}
    receipt = play_menu(db, call.call_id, call.edition_id, edition.root, tick)
    call = set_announced_menu(db, call, receipt.receipt_id)
    window = start_window(db, call, receipt)
    return {**call_state(call, window), 'airings': [asdict(receipt)]}


def speak(db, call_id: str, request_id: str, intro_id: int) -> dict:
    arguments = {'intro_id': intro_id}
    prior = find_request_result(db, 'speak', call_id, request_id, arguments)
    if prior is not None:
        return prior
    if type(intro_id) is not int:
        raise ValueError('intro_id must be an integer')
    call = load_call(db, call_id)
    if call.closed:
        raise RequestConflict('call is closed')
    intro = intro_module.load_intro(db, call_id)
    if intro is None or intro.settled:
        raise RequestConflict('the line-by-line announcement has already ended')
    if intro_id != intro.intro_id:
        raise ValueError('intro_id does not name this call introduction')
    lines = intro_module.prompt_lines(db, call.edition_id, intro.announced_menu)
    order = [key for key, _ in lines]
    spoken = intro_module.effective_lines(db, intro)
    if not spoken:
        raise ValueError('the introduction has no reported prompt to continue from')
    last_key = spoken[-1][1]
    if last_key not in order:
        raise RequestConflict('the root announcement is already complete')
    last_index = order.index(last_key)
    if last_index + 1 >= len(order):
        raise RequestConflict('the root announcement is already complete')
    spoken_key, line = lines[last_index + 1]
    receipt = append_receipt(db, call_id=call.call_id, tick=call.tick,
                             edition_id=call.edition_id, kind='menu',
                             source_menu=intro.announced_menu,
                             announced_menu=intro.announced_menu, prompt=line,
                             intro_id=intro.intro_id, spoken_key=spoken_key)
    intro_module.mark_spoken(db, receipt.receipt_id, call.call_id, intro.intro_id, spoken_key)
    db.execute('''
        UPDATE staged_intros SET last_prompt_receipt_id = ?, last_prompt_key = ?
        WHERE call_id = ?
    ''', (receipt.receipt_id, spoken_key, call_id))
    state = call_state(call, load_window(db, call_id))
    state['intro'] = intro_module.intro_status(db, call)
    result = {**state, 'airings': [intro_module.intro_document(receipt)]}
    store_request_result(db, 'speak', call_id, request_id, arguments, result)
    return result
