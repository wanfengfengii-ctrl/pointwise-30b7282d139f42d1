from dataclasses import asdict

from airing.playout import play_menu, play_selection
from airing.receipts import RequestConflict, find_request_result, receipt_document, store_request_result
from calls import intro as intro_module
from calls.menu import load_call, set_announced_menu
from calls.timing import advance_clock
from edition.releases import load_edition_menu
from keypad.expiry import resolve_expiry, resolve_intro_expiry
from keypad.matching import match_digit, match_intro_key
from keypad.remainder import DigitCursor
from keypad.windows import call_state, load_window, save_pending, start_window


def validate_digits(digits: str) -> None:
    if not isinstance(digits, str) or any(digit not in '0123456789' for digit in digits):
        raise ValueError('digits must be a string containing only ASCII digits')


def _after_airing(db, call, receipt):
    call = set_announced_menu(db, call, receipt.receipt_id)
    window = start_window(db, call, receipt)
    routes, _ = load_edition_menu(db, call.edition_id, call.current_menu)
    return call, window, routes


def _document(receipt):
    return receipt_document(receipt)


def _state(db, call, window, airings):
    state = call_state(call, window)
    status = intro_module.intro_status(db, call)
    if status is not None:
        state['intro'] = status
    state['airings'] = [item if isinstance(item, dict) else _document(item)
                        for item in airings]
    return state


def _consume_menu(db, call_id, call, window, routes, cursor, airings):
    prefix = window.prefix
    while cursor.has_next():
        digit = cursor.take()
        decision = match_digit(routes, prefix, digit)
        if decision.kind == 'waiting':
            prefix = decision.prefix
            continue
        if decision.kind == 'invalid':
            raise ValueError(f'digits {prefix + digit!r} have no route in menu {routes.menu_id!r}')
        receipt = play_selection(db, call_id, call.edition_id, call.current_menu, decision.key,
                                 call.tick)
        airings.append(receipt)
        call, window, routes = _after_airing(db, call, receipt)
        prefix = window.prefix
        cursor.prepend(decision.remainder)
    if prefix != window.prefix:
        window = save_pending(db, window, prefix=prefix, deadline=window.deadline)
    return call, window


def _consume_intro(db, call_id, call, window, intro, cursor, airings):
    """Take one-digit keys against the prompts actually reported in this run."""
    prefix = window.prefix
    while cursor.has_next():
        digit = cursor.take()
        keys = intro_module.effective_keys(db, intro)
        decision = match_intro_key(keys, prefix, digit)
        if decision.kind == 'waiting':
            if not prefix:
                deadline = call.tick + intro_module.WINDOW_TICKS
                intro_module.mark_window_scope(db, call_id, intro.last_prompt_receipt_id)
            else:
                deadline = window.deadline
            window = save_pending(db, window, prefix=decision.prefix, deadline=deadline)
            prefix = decision.prefix
            continue
        if decision.kind == 'invalid':
            raise ValueError(
                f'digits {prefix + digit!r} were not reported by the root announcement')
        basis = intro_module.effective_receipt_ids(db, intro)
        receipt = play_selection(db, call_id, call.edition_id, call.current_menu,
                                 decision.key, call.tick, intro_id=intro.intro_id,
                                 basis_receipt_ids=basis)
        airings.append(intro_module.intro_document(receipt))
        intro_module.settle_intro(db, call_id)
        call, window, routes = _after_airing(db, call, receipt)
        cursor.prepend(decision.remainder)
        return _consume_menu(db, call_id, call, window, routes, cursor, airings)
    if prefix != window.prefix:
        window = save_pending(db, window, prefix=prefix, deadline=window.deadline)
    return call, window


def _submit_intro(db, call_id, call, window, intro, cursor, airings):
    decision = resolve_intro_expiry(window, intro_module.effective_keys(db, intro), call.tick)
    if decision.kind == 'selection':
        basis = intro_module.effective_receipt_ids(db, intro)
        receipt = play_selection(db, call_id, call.edition_id, call.current_menu,
                                 decision.key, call.tick, intro_id=intro.intro_id,
                                 basis_receipt_ids=basis)
        airings.append(intro_module.intro_document(receipt))
        intro_module.settle_intro(db, call_id)
        call, window, routes = _after_airing(db, call, receipt)
        # An expired tail is dropped; only digits still in this request follow on.
        return _consume_menu(db, call_id, call, window, routes, cursor, airings)
    if decision.kind == 'clear':
        # A cleared prefix keeps the opening scope: only prompts reported before
        # this request began may decide the keys that follow.
        window = save_pending(db, window, prefix='', deadline=None)
        intro = intro_module.load_intro(db, call_id)
    return _consume_intro(db, call_id, call, window, intro, cursor, airings)


def _submit_menu(db, call_id, call, window, tick, cursor, airings):
    # Only the window present on entry can expire in this request.
    routes, _ = load_edition_menu(db, call.edition_id, call.current_menu)
    expiry = resolve_expiry(window, routes, tick)
    if expiry.kind != 'pending':
        if expiry.kind == 'selection':
            receipt = play_selection(db, call_id, call.edition_id, call.current_menu,
                                     expiry.key, tick)
            cursor.prepend(expiry.remainder)
        else:
            receipt = play_menu(db, call_id, call.edition_id, call.current_menu, tick)
        airings.append(receipt)
        call, window, routes = _after_airing(db, call, receipt)
    return _consume_menu(db, call_id, call, window, routes, cursor, airings)


def submit_keys(db, call_id: str, request_id: str, tick: int, digits: str) -> dict:
    arguments = {'tick': tick, 'digits': digits}
    prior = find_request_result(db, 'keys', call_id, request_id, arguments)
    if prior is not None:
        return prior
    validate_digits(digits)
    call = load_call(db, call_id)
    if call.closed:
        raise RequestConflict('call is closed')
    window = load_window(db, call_id)
    if window is None or window.announcement_id != call.announcement_id:
        raise ValueError('the call has no window for its current announcement')
    intro = intro_module.load_intro(db, call_id)
    intro_open = (intro is not None and not intro.settled
                  and call.current_menu == intro.announced_menu)
    if intro_open and len(digits) > 1:
        raise ValueError('a line-by-line introduction accepts one ASCII digit at a time')
    call = advance_clock(db, call, tick)
    cursor = DigitCursor(digits)
    airings = []

    if intro_open:
        call, window = _submit_intro(db, call_id, call, window, intro, cursor, airings)
    else:
        call, window = _submit_menu(db, call_id, call, window, tick, cursor, airings)

    result = _state(db, call, window, airings)
    store_request_result(db, 'keys', call_id, request_id, arguments, result)
    return result
