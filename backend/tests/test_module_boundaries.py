"""Regression coverage for integration composition and uncommon failure paths."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.adapters.docker.client import DockerClient
from backend.adapters.docker.context import DockerContext
from backend.adapters.swarm.jobs import NodeJobs
from backend.api_support import ApiError


class ModuleBoundaries(unittest.TestCase):
    def test_services_do_not_import_the_http_host_or_composition_module(self):
        for file in ['docker/client.py','docker/resources.py','docker/lifecycle.py','swarm/stacks.py','swarm/jobs.py','swarm/workflows.py']:
            tree=ast.parse((Path('backend/adapters')/file).read_text())
            for node in ast.walk(tree):
                if isinstance(node,ast.ImportFrom):self.assertNotIn(node.module,{'backend.server','backend.adapters.docker.runtime','flask'},file)

    def test_default_configuration_detects_standalone_and_swarm_using_the_client(self):
        from backend.adapters.docker import runtime
        with patch.object(runtime.context,'demo',False):
            for manager in [False,True]:
                with patch.object(runtime.client,'request',return_value={'Swarm':{'ControlAvailable':manager}}):
                    config=runtime.default_configuration()
                self.assertEqual(config['targets']['local']['swarm'],manager)
                self.assertEqual('secrets' in config['targets']['local']['pages'],manager)

    def test_installation_without_docker_starts_empty(self):
        from backend.adapters.docker import runtime
        with patch.object(runtime.context, 'demo', False), patch.object(runtime.client, 'request', side_effect=ApiError('No socket', 502)):
            self.assertEqual(runtime.default_configuration(), {'targets': {}})

    def test_cleanup_failure_logs_without_hiding_results_or_leaking_job_slots(self):
        jobs=NodeJobs(SimpleNamespace(agent_image='fixture',host_metrics=False),Mock())
        def call(path,method='GET',body=None):
            if path.startswith('/nodes/'):return {'Spec':{'Availability':'active'},'Status':{'State':'ready'}}
            if path=='/services/create':return {'ID':'job'}
            if method=='DELETE':raise ApiError('cleanup unavailable',502)
            raise AssertionError(path)
        with patch.object(jobs,'worker_spec',return_value={}),patch.object(jobs,'await_worker',return_value={'items':[]}),self.assertLogs('backend.adapters.swarm.jobs',level='WARNING'):
            self.assertEqual(jobs.worker_operation('node','volumes',None,call=call),{'items':[]})
        self.assertTrue(jobs.slots.acquire(blocking=False));jobs.slots.release()

    def test_request_target_context_is_isolated_and_restored(self):
        first=DockerContext();second=DockerContext()
        with first.use_target({'socket':'/tmp/first.sock'}):
            self.assertEqual(DockerClient(first).manager_socket(),'/tmp/first.sock')
            self.assertIsNone(second.current_target.get())
        self.assertIsNone(first.current_target.get())

    def test_collection_status_configuration_is_published_to_the_renderer(self):
        from backend.dashboard_core import Dashboard
        from backend.tests.fixtures import memory_inventory
        registry,config=memory_inventory();status={'rows':'hosts','label':'name','error':'failure'}
        config['views']['records']['collection_status']=status
        self.assertEqual(Dashboard(config,registry).public()['targets'][0]['views'][0]['collection_status'],status)

    def test_composed_services_only_use_declared_collaborators_and_methods(self):
        for file in ['docker/client.py','docker/resources.py','docker/lifecycle.py','swarm/stacks.py','swarm/jobs.py','swarm/workflows.py']:
            tree=ast.parse((Path('backend/adapters')/file).read_text())
            for cls in [node for node in tree.body if isinstance(node,ast.ClassDef) and not node.bases]:
                methods={node.name for node in cls.body if isinstance(node,ast.FunctionDef)}
                fields={node.attr for node in ast.walk(cls) if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id=='self' and isinstance(node.ctx,ast.Store)}
                reads={node.attr for node in ast.walk(cls) if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id=='self' and isinstance(node.ctx,ast.Load)}
                self.assertFalse(reads-methods-fields,(file,reads-methods-fields))
