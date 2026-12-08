from contextlib import closing
from http.client import HTTPConnection, RemoteDisconnected
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest

from calls.http import GuideHandler, make_server


SAMPLE_PATH = Path(__file__).resolve().parents[1] / 'samples' / 'ferry.json'


def sample():
    return json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))


def emit_scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual,
                  code_paths, oracle):
    marker = {
        'case_id': case_id,
        'input': inputs,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': code_paths,
        'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(marker, ensure_ascii=True, sort_keys=True), flush=True)


class DropResponseHandler(GuideHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, status, result):
        if 200 <= status < 300 and self.server.drop_response.is_set():
            self.server.drop_response.clear()
            self.close_connection = True
            return
        super()._send_json(status, result)


class GuideFixture:
    def __enter__(self):
        self.temporary = TemporaryDirectory(prefix='ferry-guide-')
        self.database = Path(self.temporary.name) / 'museum.sqlite3'
        self.server = None
        try:
            self.start()
        except BaseException:
            self.temporary.cleanup()
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            self.stop()
        finally:
            self.temporary.cleanup()

    def start(self):
        self.server = make_server(self.database, handler_class=DropResponseHandler)
        self.server.drop_response = Event()
        self.thread = Thread(target=self.server.serve_forever,
                             kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise RuntimeError('test guide did not stop')
            self.server = None

    def restart(self):
        self.stop()
        self.start()

    def request(self, method, path, payload=None):
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as client:
            if payload is None:
                client.request(method, path)
            else:
                client.request(method, path, json.dumps(payload).encode('utf-8'),
                               {'Content-Type': 'application/json'})
            with client.getresponse() as response:
                return response.status, json.loads(response.read())

    def checked(self, method, path, payload=None, *, status=200):
        received, result = self.request(method, path, payload)
        if received != status:
            raise AssertionError(f'{method} {path}: expected {status}, got {received} {result}')
        return result

    def drop_committed(self, path, payload):
        # The real handler commits before calling the response hook.
        self.server.drop_response.set()
        try:
            self.request('POST', path, payload)
        except RemoteDisconnected:
            if self.server.drop_response.is_set():
                raise AssertionError('disconnected before the drop hook ran')
        else:
            raise AssertionError('expected a committed response to be dropped')
        finally:
            self.server.drop_response.clear()

    def install(self, draft=None, *, edition_id='ferry-day'):
        fixture = sample()
        for interview in fixture['interviews']:
            self.checked('POST', '/interviews', interview, status=201)
        for recording in fixture['recordings']:
            self.checked('POST', '/recordings', recording, status=201)
        self.checked('POST', '/drafts/waterfront', fixture['draft'] if draft is None else draft)
        return self.checked('POST', '/drafts/waterfront/publish', {'edition_id': edition_id}, status=201)


class GuideCase(unittest.TestCase):
    def setUp(self):
        self.guide = self.enterContext(GuideFixture())

    def get(self, path, status=200):
        return self.guide.checked('GET', path, status=status)

    def post(self, path, body, status=200):
        return self.guide.checked('POST', path, body, status=status)

    def open_call(self, call_id='listener', edition_id='ferry-day', tick=10, status=201):
        return self.post('/calls', {'call_id': call_id, 'edition_id': edition_id, 'tick': tick}, status)

    def keys(self, request_id, tick, digits, *, call_id='listener', status=200):
        return self.post(f'/calls/{call_id}/keys', {
            'request_id': request_id, 'tick': tick, 'digits': digits,
        }, status)

    def history(self, call_id='listener'):
        return self.get(f'/calls/{call_id}/history')['airings']

    def close_call(self, request_id='closing', call_id='listener', status=200):
        return self.post(f'/calls/{call_id}/close', {'request_id': request_id}, status)
