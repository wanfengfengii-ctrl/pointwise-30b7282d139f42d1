from airing.recap import seal_recap
from airing.receipts import find_request_result, store_request_result
from calls.menu import load_call
from keypad.windows import discard_window


def close_call(db, call_id: str, request_id: str) -> dict:
    arguments = {'call_id': call_id}
    prior = find_request_result(db, 'close', '', request_id, arguments)
    if prior is not None:
        return prior
    call = load_call(db, call_id)
    if not call.closed:
        db.execute('UPDATE live_calls SET closed = 1 WHERE call_id = ?', (call_id,))
        discard_window(db, call_id)
    recap = seal_recap(db, call_id)
    result = {'call_id': call_id, 'recap_id': recap.recap_id}
    store_request_result(db, 'close', '', request_id, arguments, result)
    return result
