from dataclasses import asdict

from airing.receipts import list_receipts, load_receipt, receipt_document
from airing.recap import load_recap
from calls.menu import load_call
from recordings.provenance import get_recording_origin


def _owned_receipt(db, call_id: str, receipt_id: int):
    receipt = load_receipt(db, receipt_id)
    if receipt.call_id != call_id:
        raise KeyError(receipt_id)
    return receipt


def get_airing_history(db, call_id: str, *, receipt_id: int | None = None,
                       recap_id: int | None = None) -> dict:
    load_call(db, call_id)
    if receipt_id is not None and recap_id is not None:
        raise ValueError('choose one history selector')
    if receipt_id is not None:
        receipts = [_owned_receipt(db, call_id, receipt_id)]
    elif recap_id is not None:
        recap = load_recap(db, recap_id)
        if recap.call_id != call_id:
            raise KeyError(recap_id)
        receipts = [_owned_receipt(db, call_id, number) for number in recap.receipt_ids]
    else:
        receipts = list_receipts(db, call_id)

    airings = []
    for receipt in receipts:
        origin = None
        if receipt.revision_id is not None:
            origin = asdict(get_recording_origin(db, receipt.revision_id))
        airings.append({**receipt_document(receipt), 'origin': origin})
    return {'call_id': call_id, 'recap_id': recap_id, 'airings': airings}
