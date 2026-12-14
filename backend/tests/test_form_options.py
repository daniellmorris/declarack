import unittest
from copy import deepcopy
from pathlib import Path

from backend.adapter_registry import discover
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError
from backend.workflow_schema import validate_workflow


class FormOptions(unittest.TestCase):
    def workflow(self):
        return {'fields':[{'key':'parent','label':'Parent'},{'key':'child','label':'Child','type':'select','options_from':{'operation':'read','depends_on':['parent'],'inputs':{'id':'form.parent'},'rows':'items','value':'id','label':'name'}}],'actions':[]}
    def test_dependency_graph_and_option_mapping_validation(self):
        validate_workflow(self.workflow(),'example')
        for change in [{'depends_on':['missing']},{'depends_on':['child']},{'inputs':{'id':'[['}},{'limit':1001},{'manual':'yes'}]:
            workflow=self.workflow();workflow['fields'][1]['options_from'].update(change)
            with self.subTest(change=change),self.assertRaises(ConfigError):validate_workflow(workflow,'bad')
    def test_scalar_constraint_and_pattern_validation(self):
        for field in [{'key':'x','pattern':'['},{'key':'x','min':10,'max':1},{'key':'x','max_length':0}]:
            with self.assertRaises(ConfigError):validate_workflow({'fields':[field],'actions':[]},'bad')
    def test_provider_options_are_enabled_without_requiring_resource_navigation(self):
        dashboard=Dashboard({'targets':{'host':{'connection':'docker_socket','socket':'/tmp/docker.sock','pages':['containers']}}},discover([Path('backend/adapters')],{}))
        self.assertIn('images.list',dashboard.targets['host'][3]);self.assertIn('networks.list',dashboard.targets['host'][3])
        self.assertEqual([feature['id'] for feature in dashboard.public()['targets'][0]['views']],['containers'])
    def test_actions_cannot_be_automatic_option_sources(self):
        registry=discover([Path('backend/adapters')],{})
        feature = deepcopy(registry.views["containers"])
        fields = feature["workflow_by_provider"]["docker_standalone"]["fields"]
        image = next(field for field in fields if field["key"] == "image")
        image["options_from"]["operation"] = "containers.remove"
        registry.views['containers']=feature
        with self.assertRaises(ConfigError):Dashboard({'targets':{'host':{'connection':'docker_socket','socket':'/tmp/docker.sock','pages':['containers']}}},registry)
    def test_on_demand_sources_require_manual_collection(self):
        registry=discover([Path('backend/adapters')],{})
        registry.operations['images.list']={**registry.operations['images.list'],'on_demand':True}
        registry.views['images'].pop('environment',None)
        config={'targets':{'host':{'connection':'docker_socket','socket':'/tmp/docker.sock','pages':['containers']}}}
        with self.assertRaises(ConfigError):Dashboard(config,registry)
        fields = registry.views["containers"]["workflow_by_provider"]["docker_standalone"]["fields"]
        image = next(field for field in fields if field["key"] == "image")
        image["options_from"]["manual"] = True
        self.assertIn('images.list',Dashboard(config,registry).targets['host'][3])
