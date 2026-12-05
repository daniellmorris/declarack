import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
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
        self.config = {'targets': {'host': {'connection': 'docker_socket', 'socket': '/tmp/docker.sock', 'pages': []}}}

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
        self.config['environments'] = {'prod': {'targets': ['host'], 'pages': ['containers']}}
        with self.assertRaises(ConfigError): self.load()
        self.config['environments'] = {'prod': {'pages': ['missing']}}
        with self.assertRaises(ConfigError): self.load()

    def test_connection_and_operation_checks_need_no_visible_views(self):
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

    def add_check(self, key):
        self.dashboard.checks[key] = {
            **self.definition, 'id': key, 'inputs': {'name': key},
        }

    def test_slow_scheduled_probe_does_not_block_fast_check_or_status(self):
        from backend.ssh_transport import current_pool
        self.definition['inputs'] = {'name': 'slow'}
        self.add_check('fast')
        entered, release, fast_done = threading.Event(), threading.Event(), threading.Event()
        pools = []
        def execute(target, binding, inputs):
            pools.append(current_pool.get())
            if inputs['name'] == 'slow':
                entered.set()
                if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        original = self.engine.run
        def run(key, **kwargs):
            original(key, **kwargs)
            if key == 'fast':fast_done.set()
        self.engine.run = run
        self.engine.start()
        try:
            self.assertTrue(entered.wait(3))
            self.assertTrue(fast_done.wait(3), 'Fast check was blocked by a slow probe')
            self.assertEqual(len(self.engine.status('fast')['history']), 1)
            self.assertEqual(self.engine.status('health')['history'], [])
            self.assertEqual(len({id(pool) for pool in pools}), 2)
            self.assertTrue(all(pool is not current_pool.get() for pool in pools))
        finally:
            release.set(); self.engine.stop.set(); self.engine.thread.join(3)
        self.assertFalse(self.engine.thread.is_alive())

    def test_scheduler_does_not_queue_every_due_check_behind_busy_workers(self):
        self.engine.max_workers = 2
        for key in range(12):self.add_check('extra'+str(key))
        entered, release, overflow = threading.Event(), threading.Event(), threading.Event()
        probes, submissions, guard = [], [], threading.Lock()
        def execute(*args):
            with guard:
                probes.append(True)
                if len(probes) == 2:entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        class Pool(ThreadPoolExecutor):
            def submit(pool, *args, **kwargs):
                submissions.append(True)
                if len(submissions) > 2:overflow.set()
                return super().submit(*args, **kwargs)
        self.execute.side_effect = execute
        with patch('backend.checks.ThreadPoolExecutor', Pool):
            self.engine.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertFalse(overflow.wait(0.2), 'Scheduler queued excess due checks')
                self.assertEqual(len(submissions), 2)
            finally:
                self.engine.stop.set(); release.set(); self.engine.thread.join(3)
        self.assertFalse(self.engine.thread.is_alive())

    def test_same_check_cannot_overlap_manual_or_scheduled_run(self):
        entered, release = threading.Event(), threading.Event()
        def execute(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.engine.run, 'health')
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaises(OperationError) as busy:self.engine.run('health')
                self.assertEqual(busy.exception.status, 409)
                self.engine.run('health', scheduled=True)
                self.assertEqual(self.execute.call_count, 1)
                self.assertEqual(self.engine.status('health')['history'], [])
                self.engine.pause('health', True)
            finally:release.set()
            future.result(timeout=3)
        result = self.engine.status('health')
        self.assertEqual(result['check']['state'], 'paused')
        self.assertEqual(len(result['history']), 1)
        self.assertEqual(result['check']['successes'], 1)

    def test_manual_and_scheduled_checks_share_bounded_worker_capacity(self):
        self.engine.max_workers = 2
        self.definition['inputs'] = {'name': 'health'}
        self.add_check('second'); self.add_check('third')
        entered, release = threading.Event(), threading.Event()
        count, guard = [], threading.Lock()
        def execute(target, binding, inputs):
            with guard:
                count.append(inputs['name'])
                if len(count) == 2:entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.engine.run, key) for key in ('health', 'second')]
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaises(OperationError) as busy:self.engine.run('third')
                self.assertEqual(busy.exception.status, 409)
                self.engine.run('third', scheduled=True)
                self.assertEqual(self.engine.status('third')['history'], [])
                self.assertEqual(len(count), 2)
            finally:release.set()
            for future in futures:future.result(timeout=3)
        self.engine.run('third', scheduled=True)
        self.assertEqual(len(self.engine.status('third')['history']), 1)
        self.assertEqual(self.engine.running, set())

    def test_changed_inflight_definition_does_not_persist_stale_result(self):
        entered, release = threading.Event(), threading.Event()
        def execute(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.engine.run, 'health')
            try:
                self.assertTrue(entered.wait(3))
                self.dashboard.checks = {'health': {**self.definition, 'revision': 'two'}}
                self.assertEqual(self.engine.status('health')['check']['revision'], 'two')
            finally:release.set()
            future.result(timeout=3)
        status = self.engine.status('health')
        self.assertEqual(status['history'], [])
        self.assertEqual(status['check']['successes'], 0)

    def test_scheduler_retains_lease_while_active_workers_finish(self):
        import fcntl
        entered, release = threading.Event(), threading.Event()
        def execute(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        self.engine.start()
        try:
            self.assertTrue(entered.wait(3))
            self.engine.stop.set()
            with (Path(self.directory.name)/'checks.lock').open('a') as lease:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            release.set(); self.engine.stop.set(); self.engine.thread.join(3)
        self.assertFalse(self.engine.thread.is_alive())
        with (Path(self.directory.name)/'checks.lock').open('a') as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_shutdown_drains_manual_runs_before_releasing_scheduler_lease(self):
        import fcntl
        entered, release, scanned = threading.Event(), threading.Event(), threading.Event()
        def execute(*args):
            entered.set()
            if not release.wait(5):raise RuntimeError('test probe was not released')
            return {'ready': True}
        self.execute.side_effect = execute
        original = self.engine.status
        def status(*args):
            result = original(*args); scanned.set(); return result
        self.engine.status = status
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.engine.run, 'health')
            try:
                self.assertTrue(entered.wait(3))
                self.engine.start()
                self.assertTrue(scanned.wait(3))
                self.engine.stop.set(); self.engine.thread.join(0.2)
                self.assertTrue(self.engine.thread.is_alive(), 'Scheduler released lease before manual run finished')
                with (Path(self.directory.name)/'checks.lock').open('a') as lease:
                    with self.assertRaises(BlockingIOError):fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(OperationError):self.engine.run('health')
            finally:
                release.set(); self.engine.stop.set()
                if self.engine.thread:self.engine.thread.join(3)
            future.result(timeout=3)
        self.assertFalse(self.engine.thread.is_alive())
