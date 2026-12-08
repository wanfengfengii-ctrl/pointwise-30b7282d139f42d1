from tests.support import GuideCase, emit_scenario, sample


class PublicationTests(GuideCase):
    def test_publish_fixed(self):
        edition = self.guide.install()
        prompt = '按 1 听渡口往事，按 12 听渡船录音'
        self.assertEqual(edition['root_prompt'], prompt)
        before = self.open_call()['airings'][0]
        draft = sample()['draft']
        draft['menus']['root'][0]['revision_id'] = 'm-steps'
        self.post('/drafts/waterfront', draft)
        self.assertEqual(self.get('/drafts/waterfront'), draft)
        after = self.open_call('after-edit')['airings'][0]
        self.assertEqual((before['prompt'], after['prompt']), (prompt, prompt))
        selected = self.keys('select', 11, '12', call_id='after-edit')
        self.assertEqual(selected['airings'][0]['revision_id'], 'z-boat')
        self.assertEqual(selected['current_menu'], 'ferry')

    def test_publish_fixed_restart(self):
        self.guide.install()
        draft = sample()['draft']
        draft['menus']['root'][0] = {'key': '09', 'revision_id': 'm-steps', 'next_menu': 'landing'}
        draft['menus']['landing'] = draft['menus'].pop('ferry')
        self.post('/drafts/waterfront', draft)
        self.post('/drafts/waterfront/publish', {'edition_id': 'ferry-evening'}, 201)
        self.guide.restart()
        self.assertEqual(self.get('/drafts/waterfront'), draft)
        old = self.open_call('old')
        new = self.open_call('new', 'ferry-evening')
        self.assertEqual(old['airings'][0]['prompt'], '按 1 听渡口往事，按 12 听渡船录音')
        self.assertEqual(new['airings'][0]['prompt'], '按 09 听石阶录音，按 1 听渡口往事')
        old_play = self.keys('select', 11, '12', call_id='old')
        new_play = self.keys('select', 11, '09', call_id='new')
        self.assertEqual((old_play['airings'][0]['revision_id'], old_play['current_menu']),
                         ('z-boat', 'ferry'))
        self.assertEqual((new_play['airings'][0]['revision_id'], new_play['current_menu']),
                         ('m-steps', 'landing'))

    def test_publish_fixed_open_errors(self):
        self.guide.install()
        self.assertEqual(self.open_call('missing', 'unknown', status=404)['id'], 'unknown')
        self.get('/calls/missing', 404)
        self.get('/calls/missing/history', 404)
        opened = self.open_call()
        state = self.get('/calls/listener')
        history = self.history()
        self.open_call(tick=20, status=409)
        self.assertEqual(self.get('/calls/listener'), state)
        self.assertEqual(len(self.history()), 1)
        self.assertEqual(self.history(), history)
        self.assertEqual(state['window']['announcement_id'], opened['airings'][0]['receipt_id'])

    def test_excerpt_bounds(self):
        self.guide.install()
        source = self.get('/interviews/pier-source')
        self.assertEqual(source['ticks'], 8)
        request = {'revision_id': 'tail', 'interview_id': 'pier-source', 'title': '末拍',
                   'start_tick': 7, 'end_tick': 9}
        rejected = self.post('/recordings', request, 422)
        self.assertEqual(rejected['error'], 'invalid_input')
        self.get('/recordings/tail/origin', 404)
        for changes, status in (({'interview_id': 'absent'}, 404),
                                ({'start_tick': True}, 422), ({'end_tick': 8.0}, 422),
                                ({'end_tick': 7}, 422), ({'start_tick': -1}, 422)):
            with self.subTest(changes=changes):
                self.post('/recordings', {**request, **changes}, status)
                self.get('/recordings/tail/origin', 404)
        draft = {'root': 'root', 'menus': {'root': [
            {'key': '0', 'revision_id': 'tail', 'next_menu': 'root'},
        ]}}
        self.post('/drafts/tail', draft)
        refusal = self.post('/drafts/tail/publish', {'edition_id': 'tail-day'}, 422)
        self.assertEqual(refusal['issues'], [
            {'code': 'missing_recording', 'menu': 'root', 'key': '0', 'reference': 'tail'},
        ])
        self.get('/editions/tail-day', 404)
        frozen = self.post('/recordings', {**request, 'end_tick': 8}, 201)
        actual = {key: frozen['origin'][key] for key in ('interview_id', 'start_tick', 'end_tick', 'ticks')}
        expected = {'interview_id': 'pier-source', 'start_tick': 7, 'end_tick': 8, 'ticks': 1}
        self.assertEqual(actual, expected)
        self.post('/drafts/tail/publish', {'edition_id': 'tail-day'}, 201)
        self.open_call(edition_id='tail-day')
        airing = self.keys('tail-key', 11, '0')['airings'][0]
        downstream = {'revision_id': airing['revision_id'], 'recording_ticks': airing['recording_ticks']}
        downstream_expected = {'revision_id': 'tail', 'recording_ticks': 1}
        self.assertEqual(downstream, downstream_expected)
        emit_scenario('excerpt_bounds', {'source_ticks': source['ticks'], 'windows': [[7, 9], [7, 8]]},
                      expected, actual, downstream_expected, downstream,
                      ['recordings/excerpts.py', 'recordings/revisions.py', 'edition/review.py',
                       'airing/playout.py'], '手算半开窗 [7,8) 长 1 拍，9 超过尾拍 8。')

    def test_unreachable(self):
        self.guide.install()
        draft = sample()['draft']
        draft['menus']['boat-room'] = [{'key': '9', 'revision_id': 'a-hall', 'next_menu': 'boat-room'}]
        self.post('/drafts/waterfront', draft)
        issue = {'code': 'unreachable_menu', 'menu': 'boat-room', 'key': None, 'reference': None}
        self.assertEqual(self.post('/drafts/waterfront/review', {})['issues'], [issue])
        failure = self.post('/drafts/waterfront/publish', {'edition_id': 'room-day'}, 422)
        self.assertEqual(failure['issues'], [issue])
        self.get('/editions/room-day', 404)
        draft['menus']['ferry'].append({'key': '8', 'revision_id': 'z-boat', 'next_menu': 'boat-room'})
        self.post('/drafts/waterfront', draft)
        self.assertEqual(self.post('/drafts/waterfront/review', {})['issues'], [])
        self.post('/drafts/waterfront/publish', {'edition_id': 'room-day'}, 201)
        self.open_call(edition_id='room-day')
        self.assertEqual(self.keys('enter-room', 11, '128')['current_menu'], 'boat-room')

    def test_unreachable_invalid_routes(self):
        self.guide.install()
        missing_root = sample()['draft']
        missing_root['root'] = 'no-root'
        missing_target = sample()['draft']
        missing_target['menus']['root'][0]['next_menu'] = 'no-dock'
        duplicate = sample()['draft']
        duplicate['menus']['root'].append(dict(duplicate['menus']['root'][1]))
        bad_key = sample()['draft']
        bad_key['menus']['ferry'][0]['key'] = '٧'
        scenarios = (
            (missing_root, 'missing_root', 'no-root', None, None),
            (missing_target, 'missing_next_menu', 'root', '12', 'no-dock'),
            (duplicate, 'duplicate_key', 'root', '1', None),
            (bad_key, 'invalid_key', 'ferry', '٧', None),
        )
        for draft, code, menu, key, reference in scenarios:
            with self.subTest(code=code):
                self.post('/drafts/waterfront', draft)
                failure = self.post('/drafts/waterfront/publish', {'edition_id': 'bad-day'}, 422)
                self.assertIn({'code': code, 'menu': menu, 'key': key, 'reference': reference},
                              failure['issues'])
                self.get('/editions/bad-day', 404)
        self.assertEqual(self.get('/editions/ferry-day')['root'], 'root')
