import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from backend.adapter_registry import discover
from backend.configuration_loader import configuration_snapshot
from backend.configuration_store import FolderSettings
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError
from backend.integration_templates import catalog, preview, validate


class IntegrationTemplates(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup);self.root=Path(self.directory.name)
        self.config=self.root/'config';self.config.mkdir();self.key=self.root/'identity';self.key.touch();self.hosts=self.root/'known_hosts';self.hosts.touch()
        self.base={'targets':{'existing':{'connection':'docker_socket','socket':'/tmp/docker.sock','pages':['containers']}},'environments':{'existing-group':{'label':'Existing environment','targets':['existing']}}}
        self.base['credentials']={'ssh':{'type':'ssh','username':'root','private_key':{'file':str(self.key)},'known_hosts':{'file':str(self.hosts)}}}
        (self.config/'00-base.yaml').write_text(yaml.safe_dump(self.base))
        self.registry=discover([Path('backend/adapters')],{})
        self.dashboard=Dashboard(self.base,self.registry);self.settings=FolderSettings(self.config,writable=True)
    def body(self,template='docker.local',id='new-target'):
        definition=self.dashboard.integration_templates[template]
        values={field['key']:field.get('default','') for field in definition.get('fields',[])}
        values.update(id=id,label='New integration')
        if 'host' in values:values.update(host='example.com',ssh_credential='ssh')
        if 'remote_socket' in values:values['remote_socket']='/run/custom-docker.sock'
        return {'template':template,'values':values,'environment':'existing-group','revision':self.settings.read()['revision']}
    def test_all_installed_templates_render_valid_namespaced_configuration_without_network_access(self):
        definitions=catalog(self.dashboard,self.settings)['templates'];self.assertEqual(len(definitions),10)
        for item in definitions:
            with self.subTest(template=item['id']):
                result,candidate=preview(self.dashboard,self.settings,self.body(item['id']))
                fragment=yaml.safe_load(result['yaml']);target=fragment['targets']['new-target']
                self.assertEqual(fragment['environments']['existing-group']['targets'],['existing','new-target'])
                self.assertIn('existing',candidate.targets);self.assertIn('new-target',candidate.targets)
                if 'remote_socket' in self.body(item['id'])['values']:self.assertEqual(target['ssh_tunnel']['remote_socket'],'/run/custom-docker.sock')
                if item['id'].startswith('http.'):
                    self.assertTrue(all(key.startswith('new-target.') for key in fragment['views']))
        self.assertEqual(len(list(self.config.rglob('*.yaml'))),1)
    def test_catalog_exposes_allowed_credential_types_without_secret_values(self):
        templates = {item["id"]: item for item in catalog(self.dashboard, self.settings)["templates"]}
        docker_ssh = templates["docker.ssh"]["fields"]
        field = next(field for field in docker_ssh if field["key"] == "ssh_credential")
        self.assertEqual(field["credential_types"], ["ssh"])
        self.assertEqual(field["choices"], {"ssh": "ssh"})
        self.assertNotIn(str(self.key), repr(field))
        self.assertNotIn(str(self.hosts), repr(field))

    def test_preview_save_and_reload_are_separate_and_revision_checked(self):
        body=self.body();result,candidate=preview(self.dashboard,self.settings,body)
        saved=self.settings.create(result['path'],result['yaml'],result['revision'],self.dashboard)
        self.assertNotIn('new-target',self.dashboard.targets)
        reloaded=Dashboard(configuration_snapshot(self.config)['config'],self.registry)
        self.assertIn('new-target',reloaded.targets);self.assertEqual(saved['created_path'],result['path'])
        with self.assertRaises(OperationError):preview(self.dashboard,self.settings,body)
    def test_existing_target_and_definition_collisions_never_overwrite(self):
        with self.assertRaises(OperationError):preview(self.dashboard,self.settings,self.body(id='existing'))
        body=self.body();body['path']='00-base.yaml'
        with self.assertRaises(OperationError):preview(self.dashboard,self.settings,body)
        self.assertEqual(yaml.safe_load((self.config/'00-base.yaml').read_text()),self.base)
    def test_unsafe_parameters_paths_and_invalid_mapping_expressions_rejected(self):
        bodies=[]
        for value in ['../escape','bad id','auth:\n  password: value']:
            body=self.body();body['values']['id']=value;bodies.append(body)
        for path in ['/tmp/new.yaml','../escape.yaml']:
            body=self.body();body['path']=path;bodies.append(body)
        body=self.body('http.api');body['values']['rows']='[[';bodies.append(body)
        body=self.body('ssh.host');body['values']['port']=70000;bodies.append(body)
        for body in bodies:
            with self.subTest(body=body),self.assertRaises(OperationError):preview(self.dashboard,self.settings,body)
    def test_new_environment_and_late_overrides_are_checked(self):
        body=self.body();body['environment']='new.group'
        result,candidate=preview(self.dashboard,self.settings,body)
        self.assertEqual(next(group for group in candidate.environments if group['id']=='new.group')['targets'],['new-target'])
        (self.config/'zzz-late.yaml').write_text('environments:\n  existing-group:\n    targets: [existing]\n')
        body=self.body()
        with self.assertRaisesRegex(OperationError,'later file overrides'):preview(self.dashboard,self.settings,body)
    def test_templates_are_data_not_yaml_or_shell_interpolation(self):
        body=self.body();body['values']['label']='a: true\nauth:\n  username: injected'
        result,_=preview(self.dashboard,self.settings,body)
        fragment=yaml.safe_load(result['yaml'])
        self.assertNotIn('auth',fragment);self.assertEqual(fragment['targets']['new-target']['label'],body['values']['label'])
        bad=deepcopy(self.dashboard.integration_templates['docker.local']);bad['document']['auth']={}
        with self.assertRaises(ConfigError):validate(bad,'bad')
        with self.assertRaises(OperationError):preview(self.dashboard,FolderSettings(self.config,writable=False),self.body())
    def test_generated_file_order_preserves_membership_when_second_id_sorts_earlier(self):
        first,_=preview(self.dashboard,self.settings,self.body(id='z-first'))
        self.settings.create(first['path'],first['yaml'],first['revision'],self.dashboard)
        second,candidate=preview(self.dashboard,self.settings,self.body(id='a-second'))
        self.assertLess(first['path'],second['path'])
        self.assertEqual(next(group for group in candidate.environments if group['id']=='existing-group')['targets'],['existing','z-first','a-second'])
