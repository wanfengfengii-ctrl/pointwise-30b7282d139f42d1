from tests.support import GuideCase, emit_scenario, sample


def revisions(response):
    return [airing['revision_id'] for airing in response['airings']]


class ListeningTests(GuideCase):
    def test_long_key(self):
        self.guide.install()
        opened = self.open_call()
        pending = self.keys('first', 11, '1')
        self.assertEqual(pending['airings'], [])
        self.assertEqual(pending['window']['prefix'], '1')
        self.assertEqual(pending['window']['deadline'], 14)
        self.assertEqual(pending['window']['announcement_id'], opened['announcement_id'])
        self.assertEqual(len(self.history()), 1)
        result = self.keys('second', 12, '2')
        self.assertEqual(revisions(result), ['z-boat'])
        self.assertEqual(result['current_menu'], 'ferry')
        self.assertEqual(result['window']['deadline'], 16)
        self.assertEqual(result['airings'][0]['key'], '12')
        self.assertEqual([row['revision_id'] for row in self.history()], [None, 'z-boat'])

    def test_long_key_restart_pending(self):
        self.guide.install()
        self.open_call()
        first = self.keys('prefix', 11, '1')
        self.guide.restart()
        state = self.get('/calls/listener')
        self.assertEqual(state['window'], first['window'])
        self.assertEqual((state['tick'], state['window']['prefix'], state['window']['deadline']),
                         (11, '1', 14))
        result = self.keys('complete', 13, '2')
        self.assertEqual(revisions(result), ['z-boat'])
        self.assertEqual(result['airings'][0]['edition_id'], 'ferry-day')

    def test_long_key_batched_remainder(self):
        self.guide.install()
        self.open_call()
        self.keys('prefix', 11, '1')
        result = self.keys('batch', 12, '27')
        expected = [['12', 'z-boat', 'ferry'], ['7', 'a-hall', 'root']]
        actual = [[row['key'], row['revision_id'], row['announced_menu']]
                  for row in result['airings']]
        self.assertEqual(actual, expected)
        history = self.history()
        downstream = {'sequences': [row['sequence'] for row in history], 'menu': result['current_menu']}
        downstream_expected = {'sequences': [1, 2, 3], 'menu': 'root'}
        self.assertEqual(downstream, downstream_expected)
        self.assertEqual([row['receipt_id'] for row in history[1:]],
                         [row['receipt_id'] for row in result['airings']])
        emit_scenario('long_key.batched_remainder', {'open_tick': 10, 'batches': [[11, '1'], [12, '27']]},
                      expected, actual, downstream_expected, downstream,
                      ['keypad/matching.py', 'keypad/remainder.py', 'keypad/digits.py', 'airing/playout.py'],
                      '拍 12 小于 14。键 2 补足 12，只有渡船菜单消费余键 7。')

    def test_long_key_buffered_remainder(self):
        draft = sample()['draft']
        draft['menus']['root'][0]['key'] = '123'
        draft['menus']['pier'] = [
            {'key': '29', 'revision_id': 'a-hall', 'next_menu': 'ferry'},
            {'key': '9', 'revision_id': 'm-steps', 'next_menu': 'root'},
        ]
        self.guide.install(draft)
        self.open_call()
        pending = self.keys('prefix', 11, '12')
        self.assertEqual(pending['window']['prefix'], '12')
        self.assertEqual(pending['airings'], [])
        result = self.keys('mismatch', 12, '9')
        self.assertEqual(revisions(result), ['a-pier', 'a-hall'])
        self.assertEqual([row['key'] for row in result['airings']], ['1', '29'])
        self.assertEqual(result['current_menu'], 'ferry')
        self.assertEqual([row['revision_id'] for row in self.history()], [None, 'a-pier', 'a-hall'])

    def test_long_key_invalid_request(self):
        self.guide.install()
        self.open_call()
        self.keys('prefix', 11, '1')
        prior = self.get('/calls/listener')
        history = self.history()
        for tick, digits in ((12, '2x'), (12, '٢'), (10, '2'), (12, '29')):
            with self.subTest(tick=tick, digits=digits):
                self.assertEqual(self.keys('try', tick, digits, status=422)['error'], 'invalid_input')
                self.assertEqual(self.get('/calls/listener'), prior)
                self.assertEqual(self.history(), history)
        result = self.keys('try', 12, '2')
        self.assertEqual(revisions(result), ['z-boat'])
        self.assertEqual([row['sequence'] for row in self.history()], [1, 2])

    def test_deadline(self):
        self.guide.install()
        self.open_call()
        self.keys('prefix', 11, '1')
        result = self.keys('due', 14, '2')
        actual = [[row['tick'], row['key'], row['revision_id']] for row in result['airings']]
        expected = [[14, '1', 'a-pier'], [14, '2', 'm-steps']]
        self.assertEqual(actual, expected)
        downstream = {'menu': result['current_menu'], 'deadline': result['window']['deadline']}
        downstream_expected = {'menu': 'root', 'deadline': 18}
        self.assertEqual(downstream, downstream_expected)
        self.assertEqual([row['revision_id'] for row in self.history()], [None, 'a-pier', 'm-steps'])
        self.open_call('before')
        self.keys('prefix', 11, '1', call_id='before')
        self.assertEqual(revisions(self.keys('early', 13, '2', call_id='before')), ['z-boat'])
        emit_scenario('deadline', {'open_tick': 10, 'batches': [[11, '1'], [14, '2']]},
                      expected, actual, downstream_expected, downstream,
                      ['calls/timing.py', 'keypad/expiry.py', 'keypad/digits.py', 'airing/playout.py'],
                      '截止为 10+4。先播短键 1，再用渡口菜单收 2，新窗到 14+4。')

    def test_deadline_reannounce(self):
        draft = sample()['draft']
        draft['menus']['root'] = draft['menus']['root'][:1]
        del draft['menus']['pier']
        self.guide.install(draft)
        opened = self.open_call()
        self.assertEqual(self.keys('incomplete', 11, '1')['window']['prefix'], '1')
        before = self.get('/calls/listener')
        self.keys('try-expiry', 14, '9', status=422)
        self.assertEqual(self.get('/calls/listener'), before)
        self.assertEqual(len(self.history()), 1)
        result = self.keys('try-expiry', 40, '')
        self.assertEqual(len(result['airings']), 1)
        reannouncement = result['airings'][0]
        self.assertEqual((reannouncement['kind'], reannouncement['edition_id'], reannouncement['prompt']),
                         ('menu', 'ferry-day', opened['airings'][0]['prompt']))
        self.assertEqual((result['window']['prefix'], result['window']['deadline']), ('', 44))
        self.assertEqual(result['window']['announcement_id'], reannouncement['receipt_id'])
        self.assertNotEqual(reannouncement['receipt_id'], opened['announcement_id'])
        self.assertEqual(revisions(self.keys('new-window', 41, '12')), ['z-boat'])

    def test_deadline_clock_only(self):
        self.guide.install()
        self.open_call()
        first = self.keys('prefix', 11, '1')
        advance = self.keys('advance', 13, '')
        self.assertEqual(advance['tick'], 13)
        self.assertEqual(advance['window'], first['window'])
        self.assertEqual(advance['airings'], [])
        expired = self.keys('expiry', 14, '')
        self.assertEqual(revisions(expired), ['a-pier'])
        self.assertEqual(expired['current_menu'], 'pier')
        self.assertEqual(self.keys('same-tick', 14, '')['airings'], [])
        self.assertEqual([row['revision_id'] for row in self.history()], [None, 'a-pier'])

    def test_replay(self):
        self.guide.install()
        self.open_call()
        self.keys('first', 11, '1')
        payload = {'request_id': 'lost', 'tick': 12, 'digits': '2'}
        self.guide.drop_committed('/calls/listener/keys', payload)
        history = self.history()
        self.assertEqual([row['revision_id'] for row in history], [None, 'z-boat'])
        self.guide.restart()
        result = self.post('/calls/listener/keys', payload)
        self.assertEqual(revisions(result), ['z-boat'])
        self.assertEqual(result['airings'][0]['receipt_id'], history[-1]['receipt_id'])
        self.assertEqual(self.post('/calls/listener/keys', payload), result)
        self.keys('lost', 12, '', status=409)
        self.assertEqual(self.history(), history)

    def test_replay_after_clock_advanced(self):
        self.guide.install()
        self.open_call()
        pending = self.keys('prefix', 11, '1')
        state = self.get('/calls/listener')
        self.assertEqual([item['kind'] for item in self.history()], ['menu'])
        self.get(f"/calls/listener/history?receipt_id={state['announcement_id']}")
        self.assertEqual(self.get('/calls/listener'), state)
        payload = {'request_id': 'lost-batch', 'tick': 12, 'digits': '27'}
        self.guide.drop_committed('/calls/listener/keys', payload)
        committed = self.history()[1:]
        self.assertEqual([row['revision_id'] for row in committed], ['z-boat', 'a-hall'])
        self.assertEqual(self.keys('advance', 13, '12')['current_menu'], 'ferry')
        later_state = self.get('/calls/listener')
        later_history = self.history()
        self.guide.restart()
        replay = self.post('/calls/listener/keys', payload)
        self.assertEqual((replay['tick'], replay['current_menu'], replay['window']['deadline']),
                         (12, 'root', 16))
        self.assertEqual(replay['airings'], [
            {field: value for field, value in row.items() if field != 'origin'} for row in committed
        ])
        self.assertEqual(self.keys('prefix', 11, '1'), pending)
        self.assertEqual(self.keys('lost-batch', 12, '2', status=409)['error'], 'conflict')
        self.assertEqual(self.get('/calls/listener'), later_state)
        self.assertEqual(self.history(), later_history)
