from tests.support import GuideCase, sample


def staged_draft():
    draft = sample()['draft']
    draft['menus']['root'].append(
        {'key': '123', 'revision_id': 'm-steps', 'next_menu': 'root'})
    return draft


def revisions(airings):
    return [row['revision_id'] for row in airings]


class StagedIntroTests(GuideCase):
    def open_staged(self, call_id='listener', tick=10, status=201, edition_id='ferry-day'):
        return self.post('/calls', {'call_id': call_id, 'edition_id': edition_id,
                                    'tick': tick, 'staged': True}, status)

    def speak(self, request_id, intro_id, *, call_id='listener', status=200):
        return self.post(f'/calls/{call_id}/speak',
                         {'request_id': request_id, 'intro_id': intro_id}, status)

    def test_open_reports_first_line_only(self):
        self.guide.install(staged_draft())
        opened = self.open_staged()
        self.assertEqual([row['spoken_key'] for row in opened['airings']], ['1'])
        self.assertEqual(opened['airings'][0]['prompt'], '按 1 听渡口往事')
        self.assertIsNone(opened['airings'][0]['key'])
        self.assertEqual(opened['intro'], {'intro_id': 1, 'spoken_keys': ['1'], 'policy': 'live'})
        self.assertEqual(opened['window']['prefix'], '')
        self.assertIsNone(opened['window']['deadline'])
        self.assertEqual(len(self.history()), 1)

    def test_staged_open_requires_root_routes(self):
        self.guide.install({'root': 'root', 'menus': {'root': []}})
        rejected = self.open_staged(status=422)
        self.assertEqual(rejected['error'], 'invalid_input')
        self.get('/calls/listener', 404)

    def test_speak_continues_in_order(self):
        self.guide.install(staged_draft())
        opened = self.open_staged()
        second = self.speak('first', 1)
        self.assertEqual(second['airings'][0]['spoken_key'], '12')
        self.assertEqual(second['airings'][0]['prompt'], '按 12 听渡船录音')
        self.assertEqual(second['tick'], 10)
        self.assertEqual(second['window']['deadline'], None)
        self.assertEqual(second['intro']['spoken_keys'], ['1', '12'])
        third = self.speak('second', 1)
        self.assertEqual(third['airings'][0]['spoken_key'], '123')
        self.assertEqual(third['intro']['spoken_keys'], ['1', '12', '123'])
        self.assertEqual(len(self.history()), 3)

    def test_speak_requests_are_idempotent(self):
        self.guide.install(staged_draft())
        self.open_staged()
        committed = self.speak('first', 1)
        self.guide.restart()
        self.assertEqual(self.speak('first', 1), committed)
        self.speak('first', 2, status=409)
        self.assertEqual(len(self.history()), 2)
        self.assertEqual(self.speak('second', 1)['airings'][0]['spoken_key'], '123')
        self.assertEqual(len(self.history()), 3)

    def test_speak_conflicts(self):
        self.guide.install(staged_draft())
        self.open_staged()
        other = self.post('/calls', {'call_id': 'other', 'edition_id': 'ferry-day',
                                     'tick': 10}, status=201)
        self.speak('first', 1, call_id='other', status=409)
        self.speak('first', 99, status=422)
        self.speak('twice', 1)
        self.speak('twice', 2, status=409)
        self.assertEqual(len(self.history()), 2)

    def test_speak_ends_after_all_lines(self):
        self.guide.install(staged_draft())
        self.speak('intro', 1, status=422) if False else None
        self.open_staged()
        self.speak('b', 1)
        self.speak('c', 1)
        self.speak('d', 1, status=409)
        self.speak('e', 1, status=409)
        self.assertEqual(len(self.history()), 3)

    def test_first_selection_basis_fixed_then_continue(self):
        self.guide.install(staged_draft())
        opened = self.open_staged()
        self.speak('twelve', 1)
        pending = self.keys('one', 11, '1')
        self.assertEqual(pending['airings'], [])
        self.assertEqual(pending['window']['prefix'], '1')
        self.assertEqual(pending['window']['deadline'], 15)
        selected = self.keys('two', 12, '2')
        self.assertEqual(revisions(selected['airings']), ['z-boat'])
        self.assertEqual(selected['airings'][0]['key'], '12')
        self.assertEqual(selected['intro'] if 'intro' in selected else None, None)
        expected_basis = [opened['airings'][0]['receipt_id'],
                          self.history()[1]['receipt_id']]
        self.assertEqual(selected['airings'][0]['basis_receipt_ids'], expected_basis)
        downstream = self.keys('seven', 13, '7')['airings']
        self.assertEqual([(row['key'], row['revision_id']) for row in downstream],
                         [('7', 'a-hall')])
        self.assertEqual(downstream[0].get('intro_id'), None)

    def test_unreported_key_cannot_be_selected(self):
        self.guide.install(staged_draft())
        self.open_staged()
        self.speak('twelve', 1)
        self.assertEqual(self.keys('one', 11, '1')['window']['prefix'], '1')
        before = self.get('/calls/listener')
        history = self.history()
        rejected = self.keys('bad', 12, '3', status=422)
        self.assertEqual(rejected['error'], 'invalid_input')
        self.assertEqual(self.get('/calls/listener'), before)
        self.assertEqual(self.history(), history)
        # 123 has not been reported yet, so digits 1,2 still spell the reported 12.
        played = self.keys('two', 12, '2')
        self.assertEqual(revisions(played['airings']), ['z-boat'])
        self.assertEqual(played['airings'][0]['key'], '12')

    def test_live_growth_extends_effective_scope(self):
        self.guide.install(staged_draft())
        self.open_staged()
        self.speak('twelve', 1)
        self.keys('one', 11, '1')
        self.speak('long', 1)
        waited = self.keys('two', 12, '2')
        self.assertEqual(waited['airings'], [])
        self.assertEqual(waited['window']['prefix'], '12')
        self.assertEqual(waited['window']['deadline'], 15)
        went_long = self.keys('three', 13, '3')
        self.assertEqual(revisions(went_long['airings']), ['m-steps'])
        self.assertEqual(went_long['airings'][0]['key'], '123')
        basis = went_long['airings'][0]['basis_receipt_ids']
        self.assertEqual(len(basis), 3)
        self.assertEqual(basis, [row['receipt_id'] for row in self.history()[:3]])

    def test_expiry_learns_new_prompt(self):
        self.guide.install(staged_draft())
        self.open_staged()
        self.speak('twelve', 1)
        self.speak('long', 1)
        self.keys('one', 11, '1')
        waited = self.keys('two', 12, '2')
        self.assertEqual(waited['airings'], [])
        self.assertEqual(waited['window']['prefix'], '12')
        self.assertEqual(waited['window']['deadline'], 15)
        due = self.keys('due', 15, '')
        self.assertEqual(revisions(due['airings']), ['z-boat'])
        self.assertEqual(due['airings'][0]['key'], '12')
        self.assertEqual(due['airings'][0]['basis_receipt_ids'],
                         [row['receipt_id'] for row in self.history()[:3]])

    def test_expiry_without_complete_key_clears_and_keeps_reading(self):
        draft = sample()['draft']
        draft['menus']['root'] = [
            {'key': '1234', 'revision_id': 'm-steps', 'next_menu': 'root'},
            {'key': '56', 'revision_id': 'z-boat', 'next_menu': 'ferry'},
            {'key': '9', 'revision_id': 'a-pier', 'next_menu': 'pier'},
        ]
        for route in draft['menus']['pier']:
            route['next_menu'] = 'root'
        self.guide.install(draft)
        self.open_staged()
        self.speak('long', 1)
        self.keys('one', 11, '1')
        self.keys('two', 12, '2')
        self.keys('three', 13, '3')
        self.assertEqual(self.get('/calls/listener')['window']['prefix'], '123')
        self.assertEqual(self.get('/calls/listener')['window']['deadline'], 15)
        cleared = self.keys('stale', 17, '')
        self.assertEqual(cleared['window']['prefix'], '')
        self.assertIsNone(cleared['window']['deadline'])
        self.assertEqual(cleared['airings'], [])
        self.assertEqual(self.get('/calls/listener')['intro']['spoken_keys'], ['1234', '56'])
        still_reading = self.keys('five', 18, '5')
        self.assertEqual(still_reading['airings'], [])
        self.assertEqual(still_reading['window']['prefix'], '5')
        self.assertEqual(still_reading['window']['deadline'], 22)
        played = self.keys('six', 19, '6')
        self.assertEqual(revisions(played['airings']), ['z-boat'])
        self.assertEqual(played['airings'][0]['key'], '56')

    def test_expiry_with_long_complete_key_selects_it(self):
        draft = sample()['draft']
        draft['menus']['root'] = [{'key': '1', 'revision_id': 'a-pier', 'next_menu': 'pier'},
                                  {'key': '1234', 'revision_id': 'm-steps',
                                   'next_menu': 'root'}]
        draft['menus']['pier'].append(
            {'key': '9', 'revision_id': 'z-boat', 'next_menu': 'ferry'})
        self.guide.install(draft)
        self.open_staged()
        self.speak('long', 1)
        self.keys('one', 11, '1')
        self.keys('two', 12, '2')
        self.assertEqual(self.get('/calls/listener')['window']['prefix'], '12')
        due = self.keys('due', 15, '')
        self.assertEqual(revisions(due['airings']), ['a-pier'])
        self.assertEqual(due['airings'][0]['key'], '1')

    def test_no_tail_transfer_on_intro_expiry_selection(self):
        draft = sample()['draft']
        draft['menus']['root'] = [
            {'key': '1', 'revision_id': 'a-pier', 'next_menu': 'pier'},
            {'key': '12', 'revision_id': 'z-boat', 'next_menu': 'ferry'},
            {'key': '1234', 'revision_id': 'm-steps', 'next_menu': 'root'},
        ]
        self.guide.install(draft)
        self.open_staged()
        self.speak('a', 1)
        self.speak('b', 1)
        self.keys('one', 11, '1')
        self.keys('two', 12, '2')
        self.keys('three', 13, '3')
        due = self.keys('due', 15, '7')
        self.assertEqual(revisions(due['airings']), ['z-boat', 'a-hall'])
        self.assertEqual([row['key'] for row in due['airings']], ['12', '7'])
        self.assertEqual(due['airings'][0]['basis_receipt_ids'],
                         [row['receipt_id'] for row in self.history()[:3]])

    def test_invalid_at_deadline_rolls_back(self):
        self.guide.install(staged_draft())
        self.open_staged()
        for request_id in ('a', 'b'):
            self.speak(request_id, 1)
        self.keys('one', 11, '1')
        before = self.get('/calls/listener')
        history = self.history()
        self.keys('bad', 15, '9', status=422)
        self.assertEqual(self.get('/calls/listener'), before)
        self.assertEqual(self.history(), history)
        played = self.keys('bad', 15, '2')
        self.assertEqual(revisions(played['airings']), ['a-pier', 'm-steps'])
        self.assertEqual(played['current_menu'], 'root')

    def test_one_digit_during_intro(self):
        self.guide.install(staged_draft())
        self.open_staged()
        for request_id in ('a', 'b'):
            self.speak(request_id, 1)
        self.keys('batch', 11, '12', status=422)
        self.assertEqual(self.get('/calls/listener')['window']['prefix'], '')
        self.assertEqual(len(self.history()), 3)
        self.keys('sample', 11, '1')
        self.assertEqual(self.get('/calls/listener')['window']['prefix'], '1')

    def test_speak_after_selection_conflicts(self):
        self.guide.install(staged_draft())
        self.open_staged()
        self.speak('a', 1)
        self.keys('select', 11, '1')
        self.keys('complete', 12, '2')
        self.assertEqual(self.get('/calls/listener')['current_menu'], 'ferry')
        self.speak('late', 1, status=409)
        # An already committed continuation keeps replaying after the first selection.
        self.assertEqual(self.speak('a', 1)['airings'][0]['spoken_key'], '12')

    def test_speak_replays_after_close(self):
        self.guide.install(staged_draft())
        self.open_staged()
        committed = self.speak('a', 1)
        closed = self.close_call()
        self.assertEqual(self.speak('a', 1), committed)
        self.speak('new', 1, status=409)
        recap = self.get(f"/calls/listener/history?recap_id={closed['recap_id']}")
        self.assertEqual([row['spoken_key'] for row in recap['airings']], ['1', '12'])

    def test_recap_keeps_first_selection_basis(self):
        self.guide.install(staged_draft())
        self.open_staged()
        self.speak('a', 1)
        self.keys('one', 11, '1')
        selected = self.keys('two', 12, '2')['airings'][0]
        closed = self.close_call()
        receipt = self.get(f"/calls/listener/history?receipt_id={selected['receipt_id']}")
        self.assertEqual(receipt['airings'][0]['basis_receipt_ids'],
                         selected['basis_receipt_ids'])
        self.get('/calls/listener')
        self.assertEqual(self.get('/calls/listener')['intro'] if 'intro' in
                         self.get('/calls/listener') else None, None)
        recap = self.get(f"/calls/listener/history?recap_id={closed['recap_id']}")
        self.assertEqual([row['receipt_id'] for row in recap['airings']],
                         [row['receipt_id'] for row in self.history()])

    def test_normal_calls_unaffected(self):
        self.guide.install()
        opened = self.open_call()
        self.assertNotIn('intro', opened)
        self.assertEqual(opened['window']['deadline'], 14)
        self.assertNotIn('intro', self.get('/calls/listener'))
        self.speak('intro', 1, status=409)


class StagedIntroFixedPolicyTests(GuideCase):
    """The museum's published policy is a module setting; verify the fixed branch too."""

    def setUp(self):
        super().setUp()
        from calls import intro
        self.addCleanup(setattr, intro, 'INTRO_POLICY', intro.INTRO_POLICY)
        intro.INTRO_POLICY = 'fixed'

    def open_staged(self):
        return self.post('/calls', {'call_id': 'listener', 'edition_id': 'ferry-day',
                                    'tick': 10, 'staged': True}, status=201)

    def speak(self, request_id, intro_id):
        return self.post('/calls/listener/speak',
                         {'request_id': request_id, 'intro_id': intro_id})

    def test_fixed_ignores_prompts_reported_after_dial(self):
        self.guide.install(staged_draft())
        opened = self.open_staged()
        self.assertEqual(opened['intro']['policy'], 'fixed')
        self.speak('a', 1)
        self.keys('one', 11, '1')
        self.speak('b', 1)
        waited = self.keys('two', 12, '2')
        self.assertEqual(revisions(waited['airings']), ['z-boat'])
        self.assertEqual(waited['airings'][0]['key'], '12')
        basis = waited['airings'][0]['basis_receipt_ids']
        self.assertEqual(basis, [opened['airings'][0]['receipt_id'],
                                 self.history()[1]['receipt_id']])


class StagedIntroReplayTests(GuideCase):
    def test_speak_replay_after_dropped_response(self):
        self.guide.install(staged_draft())
        self.post('/calls', {'call_id': 'listener', 'edition_id': 'ferry-day',
                            'tick': 10, 'staged': True}, status=201)
        payload = {'request_id': 'lost', 'intro_id': 1}
        self.guide.drop_committed('/calls/listener/speak', payload)
        before = self.history()
        self.guide.restart()
        replay = self.post('/calls/listener/speak', payload)
        self.assertEqual([{field: value for field, value in row.items() if field != 'origin'}
                          for row in before[1:]], replay['airings'])
        self.assertEqual(self.history(), before)
        self.post('/calls/listener/speak', {'request_id': 'lost', 'intro_id': 2}, 409)

    def test_keys_replay_after_dropped_response(self):
        self.guide.install(staged_draft())
        self.post('/calls', {'call_id': 'listener', 'edition_id': 'ferry-day',
                            'tick': 10, 'staged': True}, status=201)
        self.post('/calls/listener/speak', {'request_id': 'a', 'intro_id': 1})
        payload = {'request_id': 'lost', 'tick': 11, 'digits': '1'}
        self.guide.drop_committed('/calls/listener/keys', payload)
        self.guide.restart()
        replay = self.post('/calls/listener/keys', payload)
        self.assertEqual(replay['window']['prefix'], '1')
        self.assertEqual(self.post('/calls/listener/keys', payload), replay)
        self.post('/calls/listener/keys', {'request_id': 'lost', 'tick': 11, 'digits': '2'}, 409)
