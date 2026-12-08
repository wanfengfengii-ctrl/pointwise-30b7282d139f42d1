import argparse
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, unquote, urlsplit

from airing.history import get_airing_history
from airing.receipts import RequestConflict
from calls.closing import close_call
from calls.menu import load_call
from calls.opening import open_call, speak
from calls.storage import initialize_database, open_database, read_transaction, write_transaction
from edition.drafts import load_draft, store_draft
from edition.releases import load_edition, load_edition_menu, publish_edition
from edition.review import DraftRejected, review_draft
from keypad.digits import submit_keys
from calls.intro import intro_status
from keypad.windows import call_state, load_window
from recordings.interviews import load_interview, register_interview
from recordings.provenance import get_recording_origin
from recordings.revisions import freeze_recording


MAX_BODY_BYTES = 1_048_576


class HTTPProblem(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code


def _expect(payload, *fields):
    if set(payload) != set(fields):
        expected = ', '.join(fields) if fields else 'an empty object'
        raise ValueError(f'expected fields: {expected}')


def _edition_payload(db, edition):
    _, prompt = load_edition_menu(db, edition.edition_id, edition.root)
    return {**asdict(edition), 'root_prompt': prompt.text}


def _history_selector(query):
    if not query:
        return {}
    if len(query) != 1:
        raise ValueError('choose one history selector')
    name, values = next(iter(query.items()))
    if (name not in {'receipt_id', 'recap_id'} or len(values) != 1
            or not values[0].isascii() or not values[0].isdecimal()):
        raise ValueError('expected a positive receipt_id or recap_id')
    number = int(values[0])
    if not 0 < number <= (1 << 63) - 1:
        raise ValueError('history number is out of range')
    return {name: number}


def _reject_constant(value):
    raise ValueError(f'{value} is not a JSON value')


class GuideHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle(write=False)

    def do_POST(self):
        self._handle(write=True)

    def _read_payload(self):
        if self.headers.get_content_type() != 'application/json':
            raise HTTPProblem(415, 'unsupported_media_type', 'send application/json')
        length = self.headers.get('Content-Length', '')
        if not length.isascii() or not length.isdecimal():
            raise HTTPProblem(400, 'bad_request', 'a valid Content-Length is required')
        if len(length) > 10 or int(length) > MAX_BODY_BYTES:
            raise HTTPProblem(413, 'body_too_large', 'request exceeds the JSON size limit')
        try:
            payload = json.loads(self.rfile.read(int(length)).decode('utf-8'),
                                 parse_constant=_reject_constant)
        except (ValueError, RecursionError) as error:
            raise HTTPProblem(400, 'bad_request', 'body must be a UTF-8 JSON object') from error
        if not isinstance(payload, dict):
            raise HTTPProblem(400, 'bad_request', 'body must be a JSON object')
        return payload

    def _handle(self, *, write):
        try:
            url = urlsplit(self.path)
            parts = tuple(unquote(segment, errors='strict') for segment in url.path.split('/')[1:])
            query = parse_qs(url.query, keep_blank_values=True, max_num_fields=8)
            transaction = write_transaction if write else read_transaction
            if write and query:
                raise ValueError('POST paths do not accept query parameters')
            payload = self._read_payload() if write else None
            with closing(open_database(self.server.database_path)) as db, transaction(db):
                if write:
                    status, result = self._post(db, parts, payload)
                else:
                    status, result = 200, self._get(db, parts, query)
        except HTTPProblem as error:
            status, result = error.status, {'error': error.code, 'detail': str(error)}
        except DraftRejected as error:
            status = 422
            result = {'error': 'draft_rejected', 'issues': [asdict(issue) for issue in error.issues]}
        except RequestConflict as error:
            status, result = 409, {'error': 'conflict', 'detail': str(error)}
        except KeyError as error:
            status, result = 404, {'error': 'not_found', 'id': error.args[0]}
        except ValueError as error:
            status, result = 422, {'error': 'invalid_input', 'detail': str(error)}
        self._send_json(status, result)

    def _get(self, db, parts, query):
        match parts:
            case ('calls', call_id, 'history'):
                return get_airing_history(db, call_id, **_history_selector(query))
        if query:
            raise ValueError('query parameters are supported on call history')
        match parts:
            case ('interviews', interview_id):
                return asdict(load_interview(db, interview_id))
            case ('recordings', revision_id, 'origin'):
                return asdict(get_recording_origin(db, revision_id))
            case ('drafts', draft_id):
                return load_draft(db, draft_id).to_payload()
            case ('editions', edition_id):
                return _edition_payload(db, load_edition(db, edition_id))
            case ('calls', call_id):
                call = load_call(db, call_id)
                state = call_state(call, load_window(db, call_id))
                status = intro_status(db, call)
                if status is not None:
                    state['intro'] = status
                return state
        raise HTTPProblem(404, 'not_found', 'unknown guide endpoint')

    def _post(self, db, parts, payload):
        match parts:
            case ('interviews',):
                _expect(payload, 'interview_id', 'title', 'transcript', 'ticks')
                return 201, asdict(register_interview(db, **payload))
            case ('recordings',):
                _expect(payload, 'revision_id', 'interview_id', 'title', 'start_tick', 'end_tick')
                recording = freeze_recording(db, **payload)
                origin = get_recording_origin(db, recording.revision_id)
                return 201, {**asdict(recording), 'origin': asdict(origin)}
            case ('drafts', draft_id):
                _expect(payload, 'root', 'menus')
                draft = store_draft(db, draft_id, **payload)
                return 200, draft.to_payload()
            case ('drafts', draft_id, 'review'):
                _expect(payload)
                review = review_draft(db, load_draft(db, draft_id))
                return 200, {'issues': [asdict(issue) for issue in review.issues]}
            case ('drafts', draft_id, 'publish'):
                _expect(payload, 'edition_id')
                edition = publish_edition(db, draft_id, **payload)
                return 201, _edition_payload(db, edition)
            case ('calls',):
                if 'staged' in payload:
                    _expect(payload, 'call_id', 'edition_id', 'tick', 'staged')
                else:
                    _expect(payload, 'call_id', 'edition_id', 'tick')
                return 201, open_call(db, **payload)
            case ('calls', call_id, 'keys'):
                _expect(payload, 'request_id', 'tick', 'digits')
                return 200, submit_keys(db, call_id, **payload)
            case ('calls', call_id, 'speak'):
                _expect(payload, 'request_id', 'intro_id')
                return 200, speak(db, call_id, **payload)
            case ('calls', call_id, 'close'):
                _expect(payload, 'request_id')
                return 200, close_call(db, call_id, **payload)
        raise HTTPProblem(404, 'not_found', 'unknown guide endpoint')

    def _send_json(self, status, result):
        body = json.dumps(result, sort_keys=True, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(database, port=0, handler_class=GuideHandler):
    initialize_database(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler_class)
    server.database_path = database
    return server


def main():
    parser = argparse.ArgumentParser(description='Loopback oral-history telephone guide')
    parser.add_argument('--database', required=True)
    parser.add_argument('--port', type=int, default=8080)
    arguments = parser.parse_args()
    with make_server(arguments.database, arguments.port) as server:
        print(f'Guide listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
