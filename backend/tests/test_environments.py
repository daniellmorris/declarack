import unittest
from pathlib import Path

from backend.adapter_registry import discover
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError

ROOT = Path(__file__).resolve().parents[2]

class EnvironmentSummaries(unittest.TestCase):
    def registry(self):
        return discover([ROOT / 'backend/adapters'], {'docker_request': lambda *args, **kwargs: []})

    def config(self):
        return {'targets': {
            'lab': {'label': 'Local Docker', 'connection':'docker_socket', 'socket':'/tmp/lab.sock', 'features':['containers']},
            'prod': {'label': 'Production', 'connection':'docker_socket', 'socket':'/tmp/prod.sock', 'swarm':True, 'features':['overview']},
        }}

    def test_public_summaries_follow_enabled_features_without_exposing_connection_settings(self):
        dashboard = Dashboard(self.config(), self.registry())
        targets = dashboard.public()['targets']
        self.assertEqual([target['id'] for target in targets], ['lab','prod'])
        self.assertEqual(targets[0]['features'][0]['environment']['cards'][0]['value'], '$count($)')
        self.assertEqual(targets[1]['features'][0]['operation'], 'overview.read')
        self.assertNotIn('/tmp/', str(targets))
        with self.assertRaises(OperationError):
            dashboard.run('prod','containers.list',{})

    def test_rejects_automatic_expensive_or_parameterized_summaries(self):
        for mode in ('manual','on_demand','inputs','cards'):
            registry = self.registry()
            feature = registry.features['containers']
            if mode == 'manual': feature['manual'] = True
            elif mode == 'on_demand': registry.operations['containers.list']['on_demand'] = True
            elif mode == 'inputs':
                # Use an existing valid parameterized operation rather than invalidating an executor schema.
                feature['operation'] = 'containers.inspect'
            else: feature['environment']['cards'] = [{'label':'Bad','value':42}]
            with self.subTest(mode=mode), self.assertRaises(ConfigError):
                Dashboard(self.config(),registry)
