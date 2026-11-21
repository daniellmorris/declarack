import copy
import unittest
from pathlib import Path

import yaml

from backend.adapter_registry import discover
from backend.configuration_store import FileSettings
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError

ROOT = Path(__file__).resolve().parents[2]

class CustomPages(unittest.TestCase):
    def config(self):
        return {'targets': {
            'lab': {'label':'Lab','connection':'docker_socket','socket':'/tmp/lab.sock','features':['containers','images']},
            'production': {'connection':'docker_socket','socket':'/tmp/prod.sock','swarm':True,'features':['services','volumes','host_metrics']},
        }, 'pages': {'operations': {
            'title':'Operations','sources': {
                'local':{'target':'lab','operation':'containers.list'},
                'services':{'target':'production','operation':'swarm.services.list'},
            },'cards':[{'label':'Workloads','sources':['local','services'],'value':'$count(data.local) + $count(data.services)'}],
            'panels':[{'title':'Production services','sources':['services'],'rows':'data.services','target':'production','feature':'services','row_id':'ID',
                       'columns':[{'label':'Name','value':'Spec.Name'}]}],
        }}}

    def load(self, config):
        return Dashboard(config, discover([ROOT/'backend/adapters'], {}))

    def test_sources_reuse_target_permissions_and_public_data_excludes_connections(self):
        dashboard=self.load(self.config()); page=dashboard.public()['pages'][0]
        self.assertEqual(page['sources']['local']['target'],'lab')
        self.assertEqual(page['sources']['services']['operation'],'swarm.services.list')
        self.assertEqual(page['panels'][0]['limit'],8)
        self.assertNotIn('/tmp/',str(dashboard.public()))
        self.assertFalse(page['sources']['local']['manual'])

    def test_rejects_cross_target_capability_escape_and_action_sources(self):
        for operation,target in [('swarm.services.list','lab'),('containers.stop','lab'),('images.remove','lab'),('swarm.services.list','missing')]:
            config=self.config();config['pages']['operations']['sources']['local']={'target':target,'operation':operation}
            with self.subTest(operation=operation,target=target),self.assertRaises(ConfigError):self.load(config)

    def test_manual_features_and_on_demand_operations_cannot_be_made_automatic(self):
        config=self.config(); sources=config['pages']['operations']['sources']
        sources['metrics']={'target':'production','operation':'host.metrics','inputs':{'node_id':'all'},'manual':False}
        sources['volumes']={'target':'production','operation':'volumes.list','inputs':{'node_id':'all'}}
        page=self.load(config).public()['pages'][0]
        self.assertTrue(page['sources']['metrics']['manual']);self.assertTrue(page['sources']['volumes']['manual'])

    def test_validates_inputs_dependencies_and_panel_destinations(self):
        cases=[]
        config=self.config();config['pages']['operations']['sources']['local']['inputs']={'extra':'value'};cases.append(config)
        config=self.config();config['pages']['operations']['cards'][0]['sources']=['missing'];cases.append(config)
        config=self.config();config['pages']['operations']['panels'][0]['feature']='images';cases.append(config)
        config=self.config();config['pages']['operations']['panels'][0]['limit']=101;cases.append(config)
        config=self.config();config['pages']['operations']['panels'][0].pop('row_id');cases.append(config)
        for config in cases:
            with self.subTest(config=config),self.assertRaises(ConfigError):self.load(config)

    def test_layout_edits_are_supported_without_changing_trusted_operation_definitions(self):
        original=self.config(); dashboard=self.load(original)
        updated=copy.deepcopy(original);updated['pages']['operations']['title']='Platform overview'
        preview=FileSettings.validate(yaml.safe_dump(updated),dashboard,yaml.safe_dump(original))
        self.assertEqual(preview.public()['pages'][0]['title'],'Platform overview')
        updated['pages']['operations']['sources']['delete']={'target':'lab','operation':'containers.remove','inputs':{'id':'a'*64}}
        with self.assertRaises(OperationError):FileSettings.validate(yaml.safe_dump(updated),dashboard,yaml.safe_dump(original))

    def test_page_placement_defaults_and_environment_only_pages(self):
        config=self.config()
        self.assertTrue(self.load(config).public()['pages'][0]['top_level'])
        config['pages']['operations']['top_level']=False
        config['environments']={'production':{'targets':['production'],'pages':['operations']},'lab':{'targets':['lab']}}
        dashboard=self.load(config)
        self.assertFalse(dashboard.public()['pages'][0]['top_level'])
        self.assertEqual(dashboard.environments[0]['pages'],['operations'])
        self.assertEqual(dashboard.environments[1]['pages'],[])
        config['pages']['operations']['top_level']=True
        self.assertTrue(self.load(config).public()['pages'][0]['top_level'])

    def test_hidden_pages_require_placement_and_scope_flag_is_boolean(self):
        for value in ('false',None,0,[]):
            config=self.config();config['pages']['operations']['top_level']=value
            with self.subTest(value=value),self.assertRaises(ConfigError):self.load(config)
        config=self.config();config['pages']['operations']['top_level']=False
        with self.assertRaisesRegex(ConfigError,'environment-only'):self.load(config)
        config['environments']={}
        with self.assertRaises(ConfigError):self.load(config)

    def test_page_can_belong_to_multiple_environments(self):
        config=self.config();config['pages']['operations']['top_level']=False
        config['environments']={'one':{'pages':['operations']},'two':{'pages':['operations']}}
        dashboard=self.load(config)
        self.assertEqual([environment['pages'] for environment in dashboard.environments],[['operations'],['operations']])

    def test_chart_only_pages_validate_mapping_series_limits_and_refresh(self):
        config=self.config();page=config['pages']['operations'];page['cards']=[];page['panels']=[]
        page['refresh_interval']=30
        page['charts']=[{'title':'Counts','type':'bar','sources':['local'],'rows':'[{"name":"local","value":$count(data.local)}]','x':'name','series':[{'label':'Resources','value':'value'}]}]
        public=self.load(config).public()['pages'][0]
        self.assertEqual(public['refresh_interval'],30);self.assertEqual(public['charts'][0]['limit'],100)
        for change in [{'type':'pie'},{'limit':201},{'x':'[[ '},{'series':[]},{'sources':['unknown']}]:
            bad=copy.deepcopy(config);bad['pages']['operations']['charts'][0].update(change)
            with self.subTest(change=change),self.assertRaises(ConfigError):self.load(bad)
