"""Published API inventory and the exact first-call tutorial against real auth hooks."""

import contextlib
import io
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask
from werkzeug.serving import make_server

from backend import server
from backend.adapter_registry import Registry
from backend.auth.store import Accounts
from backend.dashboard_core import Dashboard
from backend.storage import Storage
from tools import api_reference

ROOT = Path(__file__).resolve().parents[2]


class APIReference(unittest.TestCase):
    def test_committed_reference_matches_registered_routes_and_metadata(self):
        specification, markdown = api_reference.documents()
        destination = ROOT / 'docs/site/api'
        self.assertEqual(json.loads((destination / 'openapi.json').read_text()), specification)
        self.assertEqual((destination / 'endpoints.md').read_text(), markdown)
        def references(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key == '$ref':
                        self.assertTrue(item.startswith('#/'))
                        node = specification
                        for part in item[2:].split('/'):
                            node = node[part]
                    else:
                        references(item)
            elif isinstance(value, list):
                for item in value:
                    references(item)

        references(specification)
        identifiers = []
        for path, methods in specification['paths'].items():
            self.assertTrue(path.startswith('/api/v1/'))
            for method, operation in methods.items():
                identifiers.append(operation['operationId'])
                names = {p['name'] for p in operation['parameters'] if p.get('in') == 'path'}
                self.assertEqual(names, set(re.findall(r'\{([^}]+)\}', path)))
                parameter_ids = [(p.get('in'), p.get('name')) if '$ref' not in p else p['$ref'] for p in operation['parameters']]
                self.assertEqual(len(parameter_ids), len(set(parameter_ids)), path)
                headers = [p.get('$ref', '').rsplit('/', 1)[-1] for p in operation['parameters']]
                if method.upper() in api_reference.WRITES:
                    self.assertIn('Action', headers)
                    if path != '/api/v1/auth/login':
                        self.assertTrue('CSRF' in headers or 'OptionalCSRF' in headers)
                if path not in {'/api/v1/auth/login', '/api/v1/auth/session'}:
                    expected = [{'Session': []}, {}] if operation['operationId'].rsplit('_', 1)[0] in api_reference.ANONYMOUS_READS else [{'Session': []}]
                    self.assertEqual(operation['security'], expected)
        self.assertEqual(len(identifiers), len(set(identifiers)))
        run = specification['paths']['/api/v1/targets/{target_id}/operations/{operation}/run']['post']
        self.assertEqual(run['responses']['200']['content']['application/json']['schema']['required'], ['result'])

    def test_new_route_without_contract_description_fails_generation(self):
        app = Flask(__name__)
        app.add_url_rule('/api/v1/new', endpoint='undocumented', view_func=lambda: {})
        with patch.object(api_reference, 'app', app), self.assertRaisesRegex(ValueError, 'Add API documentation'):
            api_reference.documents()

    def test_first_call_tutorial_logs_in_discovers_runs_and_revokes_cookie(self):
        registry = Registry()
        registry.connection('fixture', lambda value: value, lambda value: 'fixture')
        registry.executor('fixture.read', 'fixture', lambda binding, schema: None,
                          lambda state, binding, inputs: {'items': [{'id': 'api', 'name': 'Training API'}]})
        registry.operations = {'tutorial.apps.list': {'bindings': {'fixture': {'executor': 'fixture.read'}}}}
        registry.views = {'tutorial.apps': {'title': 'Applications', 'operation': 'tutorial.apps.list',
                                           'rows': 'items', 'columns': [{'label': 'Name', 'value': 'name'}]}}
        dashboard = Dashboard({'targets': {'training': {'connection': 'fixture', 'pages': ['tutorial.apps']}}}, registry)
        tutorial = (ROOT / 'docs/site/tutorials/http-api.md').read_text()
        example = re.search(r'```python\n(.*?)\n```', tutorial, re.S).group(1)
        with tempfile.TemporaryDirectory() as directory:
            storage = Storage(directory)
            try:
                accounts = Accounts(storage)
                accounts.bootstrap(lambda: ('admin', 'disposable-api-example-password'))
                with patch.multiple(server, ACCOUNTS=accounts, DASHBOARD=dashboard, DEMO=False, SETTINGS=None):
                    http = make_server('127.0.0.1', 0, server.app)
                    thread = threading.Thread(target=http.serve_forever, daemon=True)
                    thread.start()
                    try:
                        output = io.StringIO()
                        namespace = {}
                        with patch('builtins.input', side_effect=[f'http://127.0.0.1:{http.server_port}', 'admin']), patch('getpass.getpass', return_value='disposable-api-example-password'), contextlib.redirect_stdout(output):
                            exec(compile(example, 'published-first-call.py', 'exec'), namespace)
                        self.assertIn("Visible targets: ['training']", output.getvalue())
                        self.assertIn('Training API', output.getvalue())
                        self.assertFalse(namespace['request']('/api/v1/auth/session')['authenticated'])
                    finally:
                        http.shutdown()
                        thread.join(timeout=5)
                        http.server_close()
            finally:
                storage.engine.dispose()
