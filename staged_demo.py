import json

from tests.support import GuideFixture, sample


def staged_draft():
    draft = sample()['draft']
    draft['menus']['root'].append({
        'key': '123', 'revision_id': 'm-steps', 'next_menu': 'root',
    })
    return draft


def speak(guide, request_id, intro_id, *, call_id='listener'):
    return guide.checked('POST', f'/calls/{call_id}/speak',
                         {'request_id': request_id, 'intro_id': intro_id})


def keys(guide, request_id, tick, digits, *, call_id='listener', status=200):
    return guide.checked('POST', f'/calls/{call_id}/keys',
                         {'request_id': request_id, 'tick': tick, 'digits': digits},
                         status=status)


def run(guide):
    edition = guide.install(staged_draft())
    opened = guide.checked('POST', '/calls', {
        'call_id': 'listener', 'edition_id': edition['edition_id'], 'tick': 10, 'staged': True,
    }, status=201)
    first = opened['airings'][0]
    if (first['spoken_key'], first['prompt'], first['intro_id']) != (
            '1', '按 1 听渡口往事', 1):
        raise AssertionError(opened)
    if opened['intro'] != {'intro_id': 1, 'spoken_keys': ['1'], 'policy': 'live'}:
        raise AssertionError(opened['intro'])

    second = speak(guide, 'twelve', 1)['airings'][0]
    if (second['spoken_key'], second['tick']) != ('12', 10):
        raise AssertionError(second)

    pending = keys(guide, 'one', 11, '1')
    if pending['airings'] or pending['window']['prefix'] != '1':
        raise AssertionError(pending)
    selected = keys(guide, 'two', 12, '2')['airings'][0]
    if (selected['key'], selected['revision_id']) != ('12', 'z-boat'):
        raise AssertionError(selected)
    basis = selected['basis_receipt_ids']
    if basis != [first['receipt_id'], second['receipt_id']]:
        raise AssertionError(basis)

    follow = keys(guide, 'seven', 13, '7')['airings'][0]
    if (follow['key'], follow['revision_id']) != ('7', 'a-hall'):
        raise AssertionError(follow)
    if follow.get('intro_id') is not None:
        raise AssertionError('later listening is not part of the introduction')

    closed = guide.checked('POST', '/calls/listener/close', {'request_id': 'end'})
    recap = guide.checked('GET', f"/calls/listener/history?recap_id={closed['recap_id']}")
    replayed = guide.checked('GET',
                             f"/calls/listener/history?receipt_id={selected['receipt_id']}")
    if replayed['airings'][0]['basis_receipt_ids'] != basis:
        raise AssertionError(replayed)
    live_history = guide.checked('GET', '/calls/listener/history')['airings']
    if [row['receipt_id'] for row in recap['airings']] != [
            row['receipt_id'] for row in live_history]:
        raise AssertionError('recap must keep the actual airing order')

    live = guide.checked('POST', '/calls', {
        'call_id': 'live', 'edition_id': edition['edition_id'], 'tick': 10, 'staged': True,
    }, status=201)
    speak(guide, 'live-twelve', 1, call_id='live')
    keys(guide, 'live-one', 11, '1', call_id='live')
    speak(guide, 'live-long', 1, call_id='live')
    waited = keys(guide, 'live-two', 12, '2', call_id='live')
    grew = keys(guide, 'live-three', 13, '3', call_id='live')['airings'][0]
    if waited['airings'] or waited['window']['prefix'] != '12':
        raise AssertionError(waited)
    if (grew['key'], grew['revision_id']) != ('123', 'm-steps'):
        raise AssertionError(grew)
    if len(grew['basis_receipt_ids']) != 3:
        raise AssertionError(grew['basis_receipt_ids'])

    duplicate = speak(guide, 'twelve', 1)
    if duplicate['airings'][0]['receipt_id'] != second['receipt_id']:
        raise AssertionError('committed continuation must replay its original receipt')

    return {
        'edition': edition['edition_id'],
        'open': {'intro': opened['intro'], 'first_line': first['prompt'],
                 'window': opened['window']},
        'spoken': [first['spoken_key'], second['spoken_key']],
        'after_one': pending['window'],
        'first_selection': {'key': selected['key'], 'revision': selected['revision_id'],
                            'basis_receipt_ids': basis},
        'follow_up': {'key': follow['key'], 'revision': follow['revision_id']},
        'live_scope': {'waited': waited['window'],
                       'selection': {'key': grew['key'],
                                     'basis_receipt_ids': grew['basis_receipt_ids']}},
        'recap': [{'kind': row['kind'], 'spoken_key': row.get('spoken_key'),
                   'key': row['key'], 'revision_id': row['revision_id'],
                   'basis_receipt_ids': row.get('basis_receipt_ids')}
                  for row in recap['airings']],
    }


def main():
    with GuideFixture() as guide:
        result = run(guide)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
