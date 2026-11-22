import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import yaml

from backend import server
from backend.checks import CheckEngine
from backend.errors import ConfigError, OperationError


class CheckConfiguration(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(); self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)/'config.yaml'
        self.config = {'targets': {'host': {'connection': 'docker_socket', 'socket': '/tmp/docker.sock', 'features': []}}}

    def load(self):
        self.path.write_text(yaml.safe_dump(self.config))
        return server.load_dashboard(self.path)

    def test_optional_environment_membership_and_legacy_fallback(self):
        self.assertEqual(self.load().environments[1]['targets'], ['host'])
        self.config['environments'] = {}
        self.assertEqual([entry['id'] for entry in self.load().environments], ['root'])
        self.config['environments'] = {'prod': {'targets': ['host']}, 'shared': {'targets': ['host']}}
        self.assertEqual(len(self.load().environments), 3)
        self.config['environments']['prod']['targets'] = ['missing']
        with self.assertRaises(ConfigError): self.load()

    def test_environment_references_and_feature_ownership(self):
        self.config['environments'] = {'prod': {'targets': ['host'], 'features': ['containers']}}
        with self.assertRaises(ConfigError): self.load()
        self.config['environments'] = {'prod': {'pages': ['missing']}}
        with self.assertRaises(ConfigError): self.load()

    def test_connection_and_operation_checks_need_no_visible_features(self):
        self.config['environments'] = {}
        self.config['checks'] = {'socket': {'target': 'host', 'every': '1m'}, 'inventory': {'target': 'host', 'operation': 'containers.list', 'healthy': '$count($) >= 0'}}
        dashboard = self.load()
        self.assertEqual(dashboard.checks['socket']['every'], 60)
        self.assertFalse(dashboard.targets['host'][3])
        self.assertEqual(dashboard.checks['inventory']['operation'], 'containers.list')
        self.config['checks']['socket']['target'] = 'missing'
        with self.assertRaises(ConfigError): self.load()

    def test_invalid_schedule_threshold_expression_and_action_rejected(self):
        for extra in ({'every': 0}, {'every': True}, {'failure_threshold': 0}, {'enabled': 'yes'},
                      {'operation': 'containers.list', 'healthy': '['}, {'operation': 'missing'}, {'healthy': 'true'}):
            self.config['checks'] = {'test': {'target': 'host', **extra}}
            with self.subTest(extra=extra), self.assertRaises(ConfigError): self.load()
        # An arbitrary action cannot become a scheduled operation by naming it.
        self.config['operations'] = {'destroy': {'bindings': {'docker': {'executor': 'docker.request', 'path': '/containers/x', 'method': 'DELETE'}}}}
        self.config['checks'] = {'test': {'target': 'host', 'operation': 'destroy'}}
        with self.assertRaises(ConfigError): self.load()


class CheckStorage(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(); self.addCleanup(self.directory.cleanup)
        self.execute = Mock(return_value={'ready': False})
        self.definition = {'id': 'health', 'title': 'Health', 'target': 'hidden', 'operation': 'read', 'inputs': {}, 'healthy': 'ready',
                           'every': 60, 'failure_threshold': 2, 'recovery_threshold': 2, 'enabled': True, 'revision': 'one'}
        self.dashboard = SimpleNamespace(checks={'health': self.definition}, targets={'hidden': ({}, {}, 'http', {})},
                                         operations={'read': {'bindings': {'http': {'executor': 'query'}}}},
                                         registry=SimpleNamespace(executors={'query': SimpleNamespace(execute=self.execute)}), probe=Mock())
        self.engine = CheckEngine(self.directory.name, lambda: self.dashboard)

    def test_threshold_transitions_history_and_restart_persistence(self):
        self.engine.run('health')
        self.assertEqual(self.engine.status('health')['check']['state'], 'unknown')
        self.engine.run('health')
        self.assertEqual(self.engine.status('health')['check']['state'], 'failing')
        self.execute.return_value = {'ready': True}
        self.engine.run('health')
        self.assertEqual(self.engine.status('health')['check']['state'], 'failing')
        self.engine.run('health')
        restarted = CheckEngine(self.directory.name, lambda: self.dashboard)
        details = restarted.status('health')
        self.assertEqual(details['check']['state'], 'healthy')
        self.assertEqual(len(details['history']), 4)
        self.assertEqual(sum(row['transition'] for row in details['history']), 2)
        self.assertIsNotNone(details['check']['last_success'])
        restarted.pause('health', True)
        self.assertEqual(self.engine.status('health')['check']['state'], 'paused')
        with self.assertRaises(OperationError): self.engine.run('health')
        self.engine.pause('health', False)
        self.assertEqual(self.engine.status('health')['check']['state'], 'healthy')

    def test_scheduled_due_time_errors_and_revision_reset(self):
        self.engine.run('health', scheduled=True)
        self.engine.run('health', scheduled=True)
        self.assertEqual(self.execute.call_count, 1)
        self.execute.side_effect = RuntimeError('Unavailable')
        self.engine.run('health')
        self.assertEqual(self.engine.status('health')['check']['state'], 'failing')
        self.assertEqual(self.engine.status('health')['check']['message'], 'Unavailable')
        self.definition['revision'] = 'two'
        self.assertEqual(self.engine.status('health')['check']['state'], 'unknown')
        self.assertEqual(len(self.engine.status('health')['history']), 2)

    def test_non_boolean_and_removed_inflight_check(self):
        self.execute.return_value = {'ready': 'yes'}
        self.engine.run('health')
        self.assertIn('true or false', self.engine.status('health')['check']['message'])
        def remove(*args):
            self.dashboard.checks = {}
            return {'ready': True}
        self.execute.side_effect = remove
        self.engine.run('health')
        self.assertEqual(self.engine.status()['checks'], [])
        with self.assertRaises(OperationError): self.engine.status('health')

    def test_connection_checks_and_bounded_history(self):
        self.definition.update(operation=None, failure_threshold=1, recovery_threshold=1)
        for _ in range(102): self.engine.run('health')
        self.assertEqual(len(self.engine.status('health')['history']), 100)
        self.assertEqual(self.dashboard.probe.call_count, 102)
        self.assertFalse(self.execute.called)

    def test_check_api_run_pause_history(self):
        with patch.object(server, 'CHECK_ENGINE', self.engine), patch.object(server, 'DEMO', True):
            client = server.app.test_client()
            self.assertEqual(client.get('/api/v1/checks').status_code, 200)
            headers = {'X-Declarack-Action': '1'}
            self.assertEqual(client.post('/api/v1/checks/health/run', json={}, headers=headers).status_code, 200)
            response = client.post('/api/v1/checks/health/pause', json={}, headers=headers)
            self.assertEqual(response.get_json()['check']['state'], 'paused')
            self.assertEqual(client.get('/api/v1/checks/health').get_json()['history'][0]['ok'], 0)

    def test_scheduler_runs_without_browser_and_stops(self):
        import threading
        completed = threading.Event()
        original = self.engine.run
        def run(*args, **kwargs):
            original(*args, **kwargs)
            completed.set()
        self.engine.run = run
        self.engine.start()
        self.addCleanup(self.engine.stop.set)
        self.assertTrue(completed.wait(3), 'Scheduler never ran')
        self.engine.stop.set()
        self.engine.thread.join(timeout=3)
        self.assertFalse(self.engine.thread.is_alive())
        self.assertEqual(len(self.engine.status('health')['history']), 1)
