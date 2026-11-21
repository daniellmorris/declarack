import unittest
from pathlib import Path
from unittest.mock import Mock

from backend.adapter_registry import discover
from backend.adapters.docker import node_agent
from backend.dashboard_core import Dashboard
from backend.errors import OperationError


class VolumeSizes(unittest.TestCase):
    def test_inventory_does_not_measure_disk_usage(self):
        call = Mock(side_effect=[{'Volumes': [{'Name': 'data', 'Driver': 'local', 'Scope': 'local'}]}, []])
        item = node_agent.run('volumes', None, call)['items'][0]
        self.assertEqual(item['size_status'], 'not_collected')
        self.assertIsNone(item['size_bytes'])
        self.assertIsNone(item['sampled_at'])
        self.assertEqual([c.args[0] for c in call.call_args_list], ['/volumes', '/containers/json?all=true'])

    def test_zero_missing_and_unsupported_usage_are_distinct(self):
        names = ['empty', 'used', 'plugin', 'missing']
        responses = {
            '/volumes': {'Volumes': [{'Name': name, 'Driver': 'local', 'Scope': 'local'} for name in names]},
            '/system/df?type=volume': {'Volumes': [
                {'Name': 'empty', 'UsageData': {'Size': 0}},
                {'Name': 'used', 'UsageData': {'Size': 2500000000}},
                {'Name': 'plugin', 'UsageData': {'Size': -1}}]},
            '/containers/json?all=true': [{'Names': ['/app'], 'Mounts': [{'Type': 'volume', 'Name': 'used'}]}],
        }
        items = node_agent.run('volume-sizes', None, responses.__getitem__)['items']
        self.assertEqual([item['size_bytes'] for item in items], [0, 2500000000, None, None])
        self.assertEqual([item['size_status'] for item in items], ['available', 'available', 'unavailable', 'unavailable'])
        self.assertEqual(items[1]['containers'], ['app'])
        self.assertTrue(all(item['sampled_at'] for item in items))

    def test_size_request_failure_is_not_reported_as_zero(self):
        def call(path):
            if path == '/volumes':
                return {'Volumes': []}
            raise OperationError('Usage collection timed out.', 504)
        with self.assertRaisesRegex(OperationError, 'timed out'):
            node_agent.run('volume-sizes', None, call)

    def test_swarm_sizes_use_read_only_node_jobs_and_preserve_failures(self):
        nodes = ['a' * 25, 'b' * 25]
        responses = {'/info': {'Swarm': {'ControlAvailable': True}}, '/nodes': [
            {'ID': node, 'Description': {'Hostname': str(index)}} for index, node in enumerate(nodes)]}
        def worker(call, target, node, binding, command):
            self.assertEqual(command, ['python', '-m', 'backend.adapters.docker.node_agent', 'volume-sizes'])
            self.assertFalse(binding['write'])
            self.assertEqual(binding['mount_profile'], 'docker_socket')
            if node == nodes[1]:
                raise OperationError('Node unavailable.', 409)
            return {'items': [{'name': 'data', 'size_bytes': 10, 'size_status': 'available'}]}
        registry = discover([Path(__file__).resolve().parents[1] / 'adapters'], {
            'docker_request': lambda path, *args, **kwargs: responses[path], 'swarm_exec': worker})
        dashboard = Dashboard({'targets': {'swarm': {'connection': 'docker_socket', 'socket': '/tmp/docker.sock',
                                                    'swarm': True, 'features': ['volumes']}}}, registry)
        result = dashboard.run('swarm', 'volumes.sizes', {'node_id': 'all'})['nodes']
        self.assertEqual(result[0]['result']['items'][0]['node_id'], nodes[0])
        self.assertEqual(result[1]['error'], 'Node unavailable.')
