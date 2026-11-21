import unittest
from pathlib import Path

from backend.adapter_registry import discover
from backend.adapters.swarm.inventory import service_containers, stack_resources
from backend.dashboard_core import Dashboard
from backend.errors import OperationError


class SwarmInventory(unittest.TestCase):
    def setUp(self):
        self.service = {'ID': 'a'*25, 'Spec': {'Name': 'app_web', 'Labels': {'com.docker.stack.namespace': 'app'},
            'TaskTemplate': {'Networks': [{'Target': 'net-external'}], 'ContainerSpec': {
                'Configs': [{'ConfigID': 'cfg-external'}], 'Secrets': [{'SecretID': 'secret-external'}],
                'Mounts': [{'Type': 'volume', 'Source': 'app_data'}, {'Type': 'bind', 'Source': '/host'}]}}}}
        self.task = {'ID': 't'*25, 'ServiceID': self.service['ID'], 'NodeID': 'n'*25,
                     'DesiredState': 'running', 'Status': {'State': 'running', 'ContainerStatus': {'ContainerID': 'c'*64}}}
        self.responses = {'/services?status=true': [self.service], '/tasks': [self.task],
            '/nodes': [{'ID': 'n'*25, 'Description': {'Hostname': 'worker-1'}}],
            '/networks': [{'Id': 'net-external', 'Name': 'shared'}, {'Id': 'owned', 'Name': 'app_default', 'Labels': {'com.docker.stack.namespace': 'app'}}, {'Id': 'other', 'Name': 'other'}],
            '/configs': [{'ID': 'cfg-external', 'Spec': {'Name': 'shared-config'}}],
            '/secrets': [{'ID': 'secret-external', 'Spec': {'Name': 'shared-secret'}}]}

    def test_stack_associates_owned_and_external_resources(self):
        result = stack_resources(self.responses.__getitem__, 'app')
        self.assertEqual(len(result['services']), 1)
        self.assertEqual(result['tasks'][0]['container_id'], 'c'*64)
        self.assertEqual(result['tasks'][0]['node'], 'worker-1')
        self.assertEqual([n['ownership'] for n in result['networks']], ['External reference', 'Stack-owned'])
        self.assertEqual(result['configs'][0]['name'], 'shared-config')
        self.assertEqual(result['secrets'][0]['name'], 'shared-secret')
        self.assertEqual([v['name'] for v in result['volumes']], ['app_data'])
        self.assertFalse(result['errors'])

    def test_pending_tasks_and_service_filtering(self):
        pending = {**self.task, 'ID': 'p'*25, 'Status': {'State': 'pending'}, 'NodeID': None}
        def call(path):
            if path.startswith('/tasks?'):
                return [self.task, pending, {**self.task, 'ServiceID': 'another'}]
            return self.responses[path]
        result = service_containers(call, self.service['ID'])['items']
        self.assertEqual(len(result), 2)
        self.assertIsNone(result[1]['container_id'])
        self.assertEqual(result[1]['node'], 'Unassigned')

    def test_partial_resource_failure_retains_other_groups(self):
        def call(path):
            if path == '/secrets': raise OperationError('temporarily unavailable', 502)
            return self.responses[path]
        result = stack_resources(call, 'app')
        self.assertTrue(result['networks'])
        self.assertTrue(result['services'])
        self.assertEqual(result['errors'][0]['resource'], 'secrets')

    def test_related_operations_are_allowlisted_only_with_feature(self):
        root = Path(__file__).resolve().parents[1] / 'adapters'
        registry = discover([root], {})
        dashboard = Dashboard({'targets': {'local': {'connection': 'docker_socket', 'socket': '/tmp/socket',
                                                     'swarm': True, 'features': ['stacks']}}}, registry)
        allowed = dashboard.targets['local'][3]
        self.assertIn('stacks.resources', allowed)
        self.assertIn('swarm.services.containers', allowed)
        self.assertNotIn('swarm.services.remove', allowed)
