import json

from tests.support import GuideFixture, emit_scenario


def main():
    with GuideFixture() as guide:
        edition = guide.install()
        opened = guide.checked('POST', '/calls', {
            'call_id': 'demo', 'edition_id': edition['edition_id'], 'tick': 10,
        }, status=201)
        keys_path = '/calls/demo/keys'
        pending = guide.checked('POST', keys_path, {'request_id': 'prefix', 'tick': 11, 'digits': '1'})
        if (pending['airings'] or pending['window']['prefix'] != '1'
                or pending['window']['deadline'] != 14
                or pending['window']['announcement_id'] != opened['announcement_id']):
            raise AssertionError(f'unexpected pending window: {pending}')

        batch = {'request_id': 'batch', 'tick': 12, 'digits': '27'}
        guide.drop_committed(keys_path, batch)
        before = guide.checked('GET', '/calls/demo/history')['airings']
        guide.restart()
        replay = guide.checked('POST', keys_path, batch)
        actual = [[item['key'], item['revision_id']] for item in replay['airings']]
        expected = [['12', 'z-boat'], ['7', 'a-hall']]
        if actual != expected or replay['current_menu'] != 'root':
            raise AssertionError(f'unexpected batch result: {replay}')
        if [item['receipt_id'] for item in replay['airings']] != [item['receipt_id'] for item in before[1:]]:
            raise AssertionError('replay did not return original receipts')
        if guide.checked('GET', '/calls/demo/history')['airings'] != before:
            raise AssertionError('replay altered actual airing history')

        closed = guide.checked('POST', '/calls/demo/close', {'request_id': 'end'})
        recap = guide.checked('GET', f"/calls/demo/history?recap_id={closed['recap_id']}")
        origin = recap['airings'][1]['origin']
        downstream = {'menu': replay['current_menu'], 'interview': origin['interview_id'],
                      'window': [origin['start_tick'], origin['end_tick']],
                      'sequences': [item['sequence'] for item in recap['airings']]}
        downstream_expected = {'menu': 'root', 'interview': 'boat-source', 'window': [2, 6],
                               'sequences': [1, 2, 3]}
        if recap['airings'] != before or downstream != downstream_expected:
            raise AssertionError(f'unexpected recap: {recap}')
        emit_scenario('long_key.batched_remainder', {'open_tick': 10, 'batches': [[11, '1'], [12, '27']]},
                      expected, actual, downstream_expected, downstream,
                      ['keypad/digits.py', 'keypad/remainder.py', 'airing/receipts.py',
                       'airing/history.py', 'recordings/provenance.py'],
                      '拍 12 完成原菜单的 12 并在渡船菜单解释 7。样例把渡船录音固定到船工访谈 [2,6)。')
        print(json.dumps({'edition': edition, 'open': opened, 'pending': pending,
                          'replayed_batch': replay, 'recap': recap}, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
