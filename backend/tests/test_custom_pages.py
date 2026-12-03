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
    def test_table_exports_require_boolean(self):
        from backend.view_schema import table_settings
        for value in (True, False):
            table_settings({'exports': value}, 'table')
        for value in ('false', 0, None):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                table_settings({'exports': value}, 'table')

    def config(self):
        return {'targets': {
            'lab': {'label':'Lab','connection':'docker_socket','socket':'/tmp/lab.sock','features':['containers','images']},
            'production': {'connection':'docker_socket','socket':'/tmp/prod.sock','swarm':True,'features':['services','volumes','host_metrics']},
        }, 'pages': {'operations': {
            'title':'Operations','sources': {
                'local':{'target':'lab','operation':'containers.list'},
                'services':{'target':'production','operation':'swarm.services.list'},
            },'blocks':[{'id':'workloads','type':'metric','title':'Workloads','sources':['local','services'],'value':'$count(data.local) + $count(data.services)'}, {'id':'services','type':'table','title':'Production services','sources':['services'],'rows':'data.services','target':'production','feature':'services','row_id':'ID',
                       'columns':[{'label':'Name','value':'Spec.Name'}]}],
        }}}

    def load(self, config):
        return Dashboard(config, discover([ROOT/'backend/adapters'], {}))

    def test_sources_reuse_target_permissions_and_public_data_excludes_connections(self):
        dashboard=self.load(self.config()); page=dashboard.public()['pages'][0]
        self.assertEqual(page['sources']['local']['target'],'lab')
        self.assertEqual(page['sources']['services']['operation'],'swarm.services.list')
        self.assertEqual(page['blocks'][1]['limit'],8)
        self.assertNotIn('/tmp/',str(dashboard.public()))
        self.assertFalse(page['sources']['local']['manual'])

    def test_rejects_cross_target_capability_escape_and_action_sources(self):
        for operation,target in [('swarm.services.list','lab'),('containers.stop','lab'),('images.remove','lab'),('swarm.services.list','missing')]:
            config=self.config();config['pages']['operations']['sources']['local']={'target':target,'operation':operation}
            with self.subTest(operation=operation,target=target),self.assertRaises(ConfigError):self.load(config)

    def test_inventory_is_automatic_but_metrics_and_size_scans_remain_on_demand(self):
        config=self.config(); sources=config['pages']['operations']['sources']
        sources['metrics']={'target':'production','operation':'host.metrics','inputs':{'node_id':'all'},'manual':False}
        sources['volumes']={'target':'production','operation':'volumes.list','inputs':{'node_id':'all'}}
        config['targets']['lab']['features'].append('disk_usage')
        sources['disk']={'target':'lab','operation':'docker.disk_usage'}
        dashboard=self.load(config);page=dashboard.public()['pages'][0]
        self.assertTrue(page['sources']['metrics']['manual']);self.assertTrue(dashboard.operations['volumes.sizes']['on_demand'])
        self.assertFalse(page['sources']['volumes']['manual']);self.assertFalse(page['sources']['disk']['manual'])

    def test_validates_inputs_dependencies_and_panel_destinations(self):
        cases=[]
        config=self.config();config['pages']['operations']['sources']['local']['inputs']={'extra':'value'};cases.append(config)
        config=self.config();config['pages']['operations']['blocks'][0]['sources']=['missing'];cases.append(config)
        config=self.config();config['pages']['operations']['blocks'][1]['feature']='images';cases.append(config)
        config=self.config();config['pages']['operations']['blocks'][1]['limit']=101;cases.append(config)
        config=self.config();config['pages']['operations']['blocks'][1].pop('row_id');cases.append(config)
        for config in cases:
            with self.subTest(config=config),self.assertRaises(ConfigError):self.load(config)

    def test_layout_edits_are_supported_without_changing_trusted_operation_definitions(self):
        original=self.config(); dashboard=self.load(original)
        updated=copy.deepcopy(original);updated['pages']['operations']['title']='Platform overview'
        preview=FileSettings.validate(yaml.safe_dump(updated),dashboard,yaml.safe_dump(original))
        self.assertEqual(preview.public()['pages'][0]['title'],'Platform overview')
        updated['pages']['operations']['sources']['delete']={'target':'lab','operation':'containers.remove','inputs':{'id':'a'*64}}
        with self.assertRaises(OperationError):FileSettings.validate(yaml.safe_dump(updated),dashboard,yaml.safe_dump(original))

    def test_root_defaults_and_explicit_environment_placement(self):
        config=self.config()
        self.assertEqual(self.load(config).environments[0]['pages'],['operations'])
        config['environments']={'root':{'pages':[]},'production':{'targets':['production'],'pages':['operations']}}
        dashboard=self.load(config)
        self.assertEqual(dashboard.environments[0]['pages'],[])
        self.assertEqual(dashboard.environments[1]['pages'],['operations'])
        config['pages']['operations']['top_level']=False
        with self.assertRaises(ConfigError):self.load(config)

    def test_navigation_validates_membership_and_root_only_tools(self):
        for navigation in ([{'page':'missing'}],[{'item':'settings'}],[{'page':'operations','batch':'x'}]):
            config=self.config();config['environments']={'production':{'navigation':navigation}}
            with self.subTest(navigation=navigation),self.assertRaises(ConfigError):self.load(config)
        config=self.config();config['environments']={'root':{'navigation':[{'item':'checks','label':'Monitoring','group':'Tools'}]}}
        self.assertEqual(self.load(config).environments[0]['navigation'][0]['label'],'Monitoring')

    def test_page_can_belong_to_multiple_environments(self):
        config=self.config()
        config['environments']={'root':{'pages':[]},'one':{'pages':['operations']},'two':{'pages':['operations']}}
        dashboard=self.load(config)
        self.assertEqual([environment['pages'] for environment in dashboard.environments],[[],['operations'],['operations']])

    def test_chart_only_pages_validate_mapping_series_limits_and_refresh(self):
        config=self.config();page=config['pages']['operations'];page['blocks']=[]
        page['refresh_interval']=30
        page['blocks']=[{'id':'counts','title':'Counts','type':'chart','chart':'bar','sources':['local'],'rows':'[{"name":"local","value":$count(data.local)}]','x':'name','series':[{'label':'Resources','value':'value'}]}]
        public=self.load(config).public()['pages'][0]
        self.assertEqual(public['refresh_interval'],30);self.assertEqual(public['blocks'][0]['limit'],100)
        for change in [{'type':'pie'},{'limit':201},{'x':'[[ '},{'series':[]},{'sources':['unknown']}]:
            bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][0].update(change)
            with self.subTest(change=change),self.assertRaises(ConfigError):self.load(bad)

    def test_chart_types_and_range_contracts(self):
        for kind in ('line','area','bar','stacked_bar','donut','gauge','progress','sparkline'):
            config=self.config();page=config['pages']['operations'];page['blocks']=[]
            chart={'id':'example','title':'Chart','type':'chart','chart':kind,'rows':'data.local','x':'Names[0]','series':[{'label':'Value','value':'SizeRw'}]}
            page['blocks']=[chart]
            if kind in ('gauge','progress'):chart.update(min=-10,max=120,unit='MB')
            with self.subTest(kind=kind):self.assertEqual(self.load(config).public()['pages'][0]['blocks'][0]['chart'],kind)
        for patch in ({'min':10,'max':10},{'max':False},{'min':float('nan')},{'unit':12},{'series':[{'label':'A','value':'1'},{'label':'B','value':'2'}]}):
            bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][0].update(chart='gauge',**patch)
            with self.subTest(patch=patch),self.assertRaises(ConfigError):self.load(bad)

    def test_block_layout_defaults_order_and_strict_validation(self):
        config=self.config();page=config['pages']['operations']
        page['layout']={'columns':6,'gap':'compact'}
        page['blocks'][0]['layout']={'span':2,'min_height':100}
        public=self.load(config).public()['pages'][0]
        self.assertEqual([b['id'] for b in public['blocks']],['workloads','services'])
        self.assertEqual(public['blocks'][1]['layout']['span'],6)
        for patch in ({'span':7},{'span':True},{'min_height':39},{'row_span':2}):
            bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][0]['layout']=patch
            with self.subTest(patch=patch),self.assertRaises(ConfigError):self.load(bad)
        for change in ({'cards':[]},{'wide':True},{'layout':{'columns':0}},{'layout':{'gap':'tiny'}}):
            bad=copy.deepcopy(config);bad['pages']['operations'].update(change)
            with self.subTest(change=change),self.assertRaises(ConfigError):self.load(bad)
        bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][1]['id']='workloads'
        with self.assertRaises(ConfigError):self.load(bad)

    def test_group_defaults_children_and_global_limits(self):
        config=self.config();page=config['pages']['operations']
        children=page['blocks'];page['blocks']=[{'id':'summary','type':'group','layout':{'span':3},'blocks':children}]
        group=self.load(config).public()['pages'][0]['blocks'][0]
        self.assertEqual(group['layout']['columns'],1)
        self.assertEqual(group['blocks'][0]['layout']['span'],1)
        for patch in ({'blocks':[]},{'layout':{'columns':0}},{'title':''}):
            bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][0].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ConfigError):self.load(bad)
        bad=copy.deepcopy(config);bad['pages']['operations']['blocks'].append(copy.deepcopy(children[0]))
        with self.assertRaises(ConfigError):self.load(bad)
        for i in range(4):
            page['blocks']=[{'id':f'level-{i}','type':'group','blocks':page['blocks']}]
        with self.assertRaises(ConfigError):self.load(config)

    def test_cached_table_children_validate_without_new_operations(self):
        config=self.config();table=config['pages']['operations']['blocks'][1]
        table['children']={'title':'Items','rows':'($id := parent.ID; data.services[ID=$id])','identity':'ID','expand_label':'Show items','columns':[{'label':'Name','value':'Spec.Name'}]}
        page=self.load(config).public()['pages'][0]
        self.assertEqual(page['blocks'][1]['children']['limit'],10)
        for patch in ({'operation':'containers.list'},{'children':{}},{'limit':101},{'title':''},{'columns':[]}):
            bad=copy.deepcopy(config);bad['pages']['operations']['blocks'][1]['children'].update(patch)
            with self.subTest(patch=patch),self.assertRaises(ConfigError):self.load(bad)
        table.pop('row_id')
        with self.assertRaises(ConfigError):self.load(config)
