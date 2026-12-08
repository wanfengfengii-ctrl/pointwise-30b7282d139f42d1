from tests.support import GuideCase, emit_scenario


class RecapTests(GuideCase):
    def test_recap_closed(self):
        self.guide.install()
        self.open_call()
        self.keys('played', 11, '127')
        pending = self.keys('pending', 12, '1')
        self.assertEqual(pending['window']['prefix'], '1')
        before = self.history()
        closed = self.close_call()
        state = self.get('/calls/listener')
        self.assertTrue(state['closed'])
        self.assertIsNone(state['window'])
        self.assertEqual((state['tick'], state['current_menu']), (12, 'root'))
        self.keys('fresh', 14, '2', status=409)
        recap = self.get(f"/calls/listener/history?recap_id={closed['recap_id']}")
        self.assertEqual(recap['airings'], before)
        self.assertEqual(self.history(), before)
        receipt = self.get(f"/calls/listener/history?receipt_id={before[1]['receipt_id']}")
        self.assertEqual(receipt['airings'], [before[1]])

    def test_recap_closed_close_replay(self):
        self.guide.install()
        self.open_call()
        self.open_call('other')
        played = self.keys('played', 11, '12')
        pending = self.keys('pending', 12, '', call_id='listener')
        closed = self.close_call()
        self.guide.restart()
        self.assertEqual(self.close_call(), closed)
        self.assertEqual(self.close_call('another-close'), closed)
        self.assertEqual(self.close_call(call_id='other', status=409)['error'], 'conflict')
        self.assertFalse(self.get('/calls/other')['closed'])
        self.assertEqual(self.keys('played', 11, '12'), played)
        self.assertEqual(self.keys('pending', 12, ''), pending)
        self.keys('played', 11, '1', status=409)
        self.keys('new', 13, '7', status=409)
        self.assertEqual([row['revision_id'] for row in self.history()], [None, 'z-boat'])

    def test_recap_closed_same_tick_order(self):
        self.guide.install()
        opened = self.open_call()
        result = self.keys('same-tick', 11, '127')
        self.assertEqual([row['tick'] for row in result['airings']], [11, 11])
        pending = self.keys('unsettled', 11, '1')
        self.assertEqual(pending['window']['prefix'], '1')
        expected_ids = [opened['announcement_id']] + [row['receipt_id'] for row in result['airings']]
        live = self.history()
        self.assertEqual([row['receipt_id'] for row in live], expected_ids)
        closed = self.close_call()
        self.guide.restart()
        recap = self.get(f"/calls/listener/history?recap_id={closed['recap_id']}")
        self.assertEqual([row['receipt_id'] for row in recap['airings']], expected_ids)
        actual = [row['revision_id'] for row in recap['airings']]
        expected = [None, 'z-boat', 'a-hall']
        self.assertEqual(actual, expected)
        self.assertEqual(recap['airings'], live)
        self.assertEqual([row['sequence'] for row in recap['airings']], [1, 2, 3])

    def test_recap_origin(self):
        self.guide.install()
        first = self.get('/recordings/a-pier/origin')
        second = self.get('/recordings/z-boat/origin')
        self.assertEqual(first['transcript'], second['transcript'])
        self.assertNotEqual(first['interview_id'], second['interview_id'])
        self.open_call()
        selected = self.keys('play-boat', 11, '12')['airings'][0]
        closed = self.close_call()
        self.guide.restart()
        receipt = self.get(f"/calls/listener/history?receipt_id={selected['receipt_id']}")['airings'][0]
        recap = self.get(f"/calls/listener/history?recap_id={closed['recap_id']}")
        actual = receipt['origin']
        expected = {'revision_id': 'z-boat', 'interview_id': 'boat-source',
                    'interview_title': '船工访谈', 'transcript': '渡口的灯亮到末班船。',
                    'start_tick': 2, 'end_tick': 6, 'ticks': 4}
        self.assertEqual(actual, expected)
        self.assertEqual(receipt['revision_id'], 'z-boat')
        self.assertEqual(recap['airings'][1], receipt)
        self.assertIsNone(recap['airings'][0]['origin'])
        emit_scenario('recap_origin', {'digits': '12', 'same_transcript': first['transcript']},
                      expected, actual, expected, recap['airings'][1]['origin'],
                      ['airing/playout.py', 'airing/recap.py', 'airing/history.py',
                       'recordings/provenance.py'],
                      '样例的根键 12 绑定船工访谈的冻结修订，原拍窗 [2,6) 长 4 拍。')

    def test_recap_origin_ownership(self):
        self.guide.install()
        self.open_call()
        self.open_call('other')
        selected = self.keys('play', 11, '12', call_id='other')['airings'][0]
        other = self.close_call('other-close', 'other')
        reduced = self.get(f"/calls/listener/history?receipt_id={selected['receipt_id']}", 404)
        self.assertEqual(reduced['id'], selected['receipt_id'])
        self.get(f"/calls/listener/history?recap_id={other['recap_id']}", 404)
        self.get('/calls/listener/history?receipt_id=0', 422)
        self.get('/calls/listener/history?receipt_id=1&recap_id=1', 422)
        found = self.get(f"/calls/other/history?recap_id={other['recap_id']}")
        self.assertEqual(found['airings'][-1]['receipt_id'], selected['receipt_id'])
