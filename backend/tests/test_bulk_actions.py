import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from backend.bulk_actions import prepare, run
from backend.errors import ConfigError, OperationError
from backend.operation_runs import RunStore
from backend.tests.test_operation_runs import wait
from backend.view_schema import feature_settings, table_settings


class BulkActions(unittest.TestCase):
    def setUp(self):
        self.items=[{'id':'a','state':'ready'},{'id':'b','state':'ready'},{'id':'c','state':'busy'},{'id':'run_id','state':'ready'}];self.calls=[]
        def execute(target,operation,inputs):
            if operation=='list':return deepcopy(self.items)
            self.calls.append(inputs['id'])
            if inputs['id']=='b':raise OperationError('Resource is in use.',409)
            return {'changed':inputs['id']}
        feature={'operation':'list','rows':'$','selection_key':'id','actions':[{'label':'Change','operation':'change','row':{'id':'id'},'bulk':True,'confirmation':'Change selected resources?','enabled_when':'state="ready"'}]}
        self.dashboard=SimpleNamespace(targets={'test':({'features':['items']},None,None,{'list':{'inputs':{}},'change':{'inputs':{'id':{'type':'string'}}}})},features={'items':feature},run=execute)
        self.body={'operation':'change','keys':['a','b','c','missing','run_id']}
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup);self.store=RunStore(self.directory.name)
    def test_preview_reads_fresh_inventory_and_skips_ineligible_or_missing(self):
        result=prepare(self.dashboard,'test','items',self.body)
        self.assertEqual(result['eligible'],3);self.assertEqual(len(result['skipped']),2);self.assertEqual(self.calls,[])
    def test_runs_once_in_order_and_continues_after_resource_failure(self):
        preview=prepare(self.dashboard,'test','items',self.body)
        result=run(self.dashboard,self.store,'test','items',{**self.body,'digest':preview['digest'],'confirmed':True})
        record=wait(self.store,result['run_id'])
        self.assertEqual(self.calls,['a','b','run_id']);self.assertEqual(record['status'],'failed')
        self.assertEqual([row['status'] for row in record['steps']],['completed','failed','completed'])
        self.assertEqual(record['result']['passed'],2)
    def test_stale_eligibility_or_unconfirmed_selection_never_mutates(self):
        preview=prepare(self.dashboard,'test','items',self.body)
        with self.assertRaises(OperationError):run(self.dashboard,self.store,'test','items',{**self.body,'digest':preview['digest']})
        self.items[0]['state']='busy'
        with self.assertRaises(OperationError):run(self.dashboard,self.store,'test','items',{**self.body,'digest':preview['digest'],'confirmed':True})
        self.assertEqual(self.calls,[])
    def test_invalid_scope_ambiguous_identity_and_unconfigured_actions_rejected(self):
        for target,feature,body in [('missing','items',self.body),('test','other',self.body),('test','items',{**self.body,'operation':'other'}),('test','items',{**self.body,'keys':['a','a']}),('test','items',{**self.body,'keys':[str(i) for i in range(101)]})]:
            with self.subTest(body=body),self.assertRaises(OperationError):prepare(self.dashboard,target,feature,body)
        self.items.append(self.items[0])
        with self.assertRaises(OperationError):prepare(self.dashboard,'test','items',self.body)
    def test_table_schema_validates_expressions_refresh_choices_and_confirmation(self):
        feature_settings(self.dashboard.features['items'],'items')
        for definition in [{'refresh_interval':1},{'refresh_interval':True},{'filters':[{'key':'state','label':'State','value':'$','choices':{1:'one'}}]},{'filters':[{'key':'state','label':'State','value':'[[','choices':{'ready':'Ready'}}]}]:
            with self.assertRaises(ConfigError):table_settings(definition,'table')
        feature=deepcopy(self.dashboard.features['items']);feature['actions'][0].pop('confirmation')
        with self.assertRaises(ConfigError):feature_settings(feature,'items')
    def test_provider_specific_row_inputs_ignore_unavailable_fields(self):
        self.dashboard.features['items']['actions'][0]['row']['node_id']='node'
        preview=prepare(self.dashboard,'test','items',self.body)
        self.assertEqual(preview['eligible'],3)
        self.assertEqual(preview['items'][0]['inputs'],{'id':'a'})
    def test_bulk_waits_for_nested_server_owned_plan(self):
        from backend.operation_runs import Step
        original=self.dashboard.run
        def nested(target,operation,inputs):
            if operation=='list':return original(target,operation,inputs)
            return self.store.start(target=target,resource='child',steps=[Step('read','Read',lambda ctx:{'value':inputs['id']})],result=lambda ctx:ctx['read'])
        self.dashboard.run=nested;body={**self.body,'keys':['a']};preview=prepare(self.dashboard,'test','items',body)
        result=run(self.dashboard,self.store,'test','items',{**body,'digest':preview['digest'],'confirmed':True})
        record=wait(self.store,result['run_id'])
        self.assertEqual(record['status'],'completed');self.assertEqual(record['steps'][0]['result']['result']['result'],{'value':'a'})
    def test_identity_mapping_never_confuses_booleans_or_unsafe_numbers_with_strings(self):
        for value in [True,2**53,1.5,{}]:
            self.items=[{'id':value,'state':'ready'},{'id':'true','state':'ready'}]
            with self.subTest(value=value),self.assertRaises(OperationError):prepare(self.dashboard,'test','items',{**self.body,'keys':['true']})
        self.items=[{'id':1.0,'state':'ready'}]
        preview=prepare(self.dashboard,'test','items',{**self.body,'keys':['1']})
        self.assertEqual(preview['eligible'],0) # String operation schema rejects numeric arguments.
        self.assertEqual(preview['skipped'][0]['reason'],'Invalid input id.')

    def test_preview_excludes_rows_where_action_is_not_visible(self):
        self.dashboard.features['items']['actions'][0]['visible_when']='id="a"'
        result=prepare(self.dashboard,'test','items',self.body)
        self.assertEqual(result['eligible'],1)
        self.assertEqual(result['items'][0]['key'],'a')
        self.assertIn('resource scope',next(item['reason'] for item in result['skipped'] if item['key']=='b'))
        self.assertEqual(self.calls,[])
