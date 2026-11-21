"""Framework contracts exercised without Docker or resource-shaped fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.dashboard_core import Registry, Dashboard, ConfigError, OperationError, arguments, input_schema, discover


def definitions():
    registry=Registry()
    registry.connection('memory',lambda settings:settings,lambda state:'memory')
    registry.executor('memory.read','memory',lambda binding,schema:None,lambda target,binding,inputs:inputs)
    config={'targets':{'workspace':{'connection':'memory','features':['records']}},
      'operations':{'teams':{'bindings':{'memory':{'executor':'memory.read'}}},
        'records':{'bindings':{'memory':{'executor':'memory.read','inputs':{'team':{'type':'string','pattern':'product|platform'}}}}}},
      'features':{'records':{'title':'Records','operation':'records','rows':'items','columns':[],
        'selector':{'operation':'teams','input':'team','label':'Team','rows':'payload.teams','value':'slug','text':'title','all':{'value':'all','label':'Every team'}}}}}
    return registry,config


class GenericCapabilities(unittest.TestCase):
    def test_arbitrary_selector_and_provider_scoped_all_choice(self):
        registry,config=definitions();dashboard=Dashboard(config,registry)
        selector=dashboard.public()['targets'][0]['features'][0]['selector']
        self.assertEqual(selector['input'],'team');self.assertEqual(selector['rows'],'payload.teams')
        self.assertNotIn('all',selector)
        self.assertEqual(dashboard.run('workspace','records',{'team':'product'}),{'team':'product'})
        with self.assertRaises(OperationError):dashboard.run('workspace','records',{'team':'all'})

    def test_selector_validation_rejects_undeclared_inputs_bad_mappings_and_mutating_lookups(self):
        for mutate in [lambda c:c['features']['records']['selector'].update(input='host'),
                       lambda c:c['features']['records']['selector'].update(rows='('),
                       lambda c:c['operations']['teams']['bindings']['memory'].update(method='POST')]:
            registry,config=definitions();mutate(config)
            with self.assertRaises(ConfigError):Dashboard(config,registry)

    def test_generic_string_constraints_and_defaults(self):
        schema=input_schema({'slug':{'type':'string','pattern':'[a-z]+','min_length':2,'max_length':5,'default':'team'}},'test')
        self.assertEqual(arguments(schema,{}),{'slug':'team'})
        for value in ['x','TOOLONG','a/b','sixsix']:
            with self.assertRaises(OperationError):arguments(schema,{'slug':value})
        for schema in [{'type':'docker_id'},{'type':'string','pattern':'('},{'type':'string','min_length':6,'max_length':2}]:
            with self.assertRaises(ConfigError):input_schema({'value':schema},'test')

    def test_connector_binds_its_own_target_identity(self):
        registry,config=definitions()
        registry.connectors.clear()
        registry.connection('memory',lambda settings:settings,lambda state:'memory',bind=lambda state,name,config:{**state,'identity':name})
        self.assertEqual(Dashboard(config,registry).targets['workspace'][1]['identity'],'workspace')

    def test_terminal_transport_roles_must_be_declared(self):
        registry,config=definitions()
        config['features']['records']['actions']=[{'label':'Terminal','operation':'records','terminal':{'read':'teams','write':'teams','resize':'teams','close':'teams'}}]
        with self.assertRaisesRegex(ConfigError,'transport operations'):Dashboard(config,registry)

    def test_ssh_terminal_command_and_sessions_are_target_scoped(self):
        from backend.dashboard_core import CURRENT_TARGET
        registry=discover([Path('backend/adapters')],{})
        executor=registry.executors['ssh.terminal']
        target=['ssh','-T','--','host.example']
        with patch('backend.terminal_sessions.terminals.run',return_value={'session':'fixture'}) as run:
            token=CURRENT_TARGET.set('first')
            try:executor.execute(target,{'operation':'open'},{'shell':'/bin/sh','cols':80,'rows':24})
            finally:CURRENT_TARGET.reset(token)
            self.assertEqual(run.call_args.kwargs['command'],['ssh','-tt','--','host.example','/bin/sh'])
            first=run.call_args.args[0]
            token=CURRENT_TARGET.set('second')
            try:executor.execute(target,{'operation':'read'},{'session':'fixture'})
            finally:CURRENT_TARGET.reset(token)
            self.assertNotEqual(first,run.call_args.args[0])

    def test_file_tree_advertises_provider_limits_and_pagination(self):
        from backend.file_tree import browse
        with TemporaryDirectory() as root:
            result=browse(root)
            self.assertEqual(result['capabilities'],{'read_only':True,'max_file_bytes':65536,'symlinks':False})
            self.assertEqual(result['previous_offset'],0)

    def test_pty_requires_an_adapter_command_and_cannot_cross_target_scope(self):
        from backend.terminal_sessions import Terminals
        with patch('backend.terminal_sessions.threading.Thread'):sessions=Terminals()
        with self.assertRaisesRegex(OperationError,'adapter'):sessions.run('scope','open',{'cols':80,'rows':24})
        sessions.sessions['fixture']={'scope':'first'}
        with self.assertRaisesRegex(OperationError,'expired'):sessions.run('second','read',{'session':'fixture'})

    def test_node_helper_entrypoint_runs_without_importing_the_http_server(self):
        import os, subprocess, sys, json
        result=subprocess.run([sys.executable,'-m','backend.adapters.docker.node_agent','volumes'],env={**os.environ,'DOCKER_SOCKET':'/tmp/declarack-nonexistent-test.sock','DECLARACK_MODE':''},capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(result.stdout.startswith('declarack-result:'),result.stdout)
        self.assertIn('error',json.loads(result.stdout.split(':',1)[1]))
