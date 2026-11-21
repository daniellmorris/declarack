import unittest
from pathlib import Path

from backend.adapter_registry import discover
from backend.adapters.docker import node_agent
from backend.dashboard_core import Dashboard
from backend.errors import OperationError


class RawInspect(unittest.TestCase):
    def dashboard(self, features, swarm=False):
        self.calls = []
        self.full = {'ID': 'a' * 64, 'Config': {'Env': ['PASSWORD=unmasked-fixture']},
                     'DriverOptions': {'custom': 'value'}, 'FutureDockerField': {'nested': [1, 2]}}
        def request(path, *args, **kwargs):
            self.calls.append(path)
            return {'Swarm': {'ControlAvailable': True}} if path == '/info' else self.full
        registry = discover([Path(__file__).resolve().parents[1] / 'adapters'],
                            {'docker_request': request, 'agent_run': node_agent.run})
        return Dashboard({'targets': {'engine': {'connection': 'docker_socket', 'socket': '/tmp/docker.sock',
                                                 'swarm': swarm, 'features': features}}}, registry)

    def test_standalone_inspect_is_complete_and_unmasked(self):
        dashboard = self.dashboard(['containers', 'images', 'networks', 'volumes'])
        for resource in ['containers', 'images', 'networks']:
            with self.subTest(resource=resource):
                result = dashboard.run('engine', resource + '.raw', {'id': 'a' * 64})
                self.assertEqual(result, self.full)
                self.assertEqual(result['Config']['Env'], ['PASSWORD=unmasked-fixture'])
        result = dashboard.run('engine', 'volumes.raw', {'name': 'data'})
        self.assertEqual(self.calls[-1], '/volumes/data')
        self.assertEqual(result, self.full)

    def test_swarm_inspect_preserves_arbitrary_fields(self):
        dashboard = self.dashboard(['services', 'nodes', 'tasks', 'configs', 'secrets'], swarm=True)
        for resource in ['services', 'nodes', 'tasks', 'configs', 'secrets']:
            operation = ('swarm.' if resource in ['services', 'nodes', 'tasks'] else '') + resource + '.raw'
            with self.subTest(resource=resource):
                self.assertEqual(dashboard.run('engine', operation, {'id': 'a' * 64}), self.full)
                self.assertEqual(self.calls[-1], '/' + resource + '/' + 'a' * 64)

    def test_disabled_features_do_not_enable_inspection(self):
        dashboard = self.dashboard(['networks'])
        with self.assertRaises(OperationError):
            dashboard.run('engine', 'containers.raw', {'id': 'a' * 64})
