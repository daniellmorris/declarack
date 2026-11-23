import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from backend.adapter_registry import discover
from backend.batches import definitions, run
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError


class Batches(unittest.TestCase):
    def test_actor_identity_is_preserved_for_recorded_plans_in_batch_workers(self):
        from backend.identity import current_actor
        from backend.operation_runs import RunStore, Step
        with TemporaryDirectory() as directory:
            store=RunStore(Path(directory))
            definition={'id':'identity','targets':['one','two'],'operation':'plan','inputs':{},'confirmation':'Proceed?'}
            def execute(target,operation,params):
                return store.start(target=target,resource='actor-'+target,steps=[Step('step','Test',lambda ctx:{'ok':True})])
            dashboard=SimpleNamespace(batches=[definition],targets={'one':({},None,None,{}),'two':({},None,None,{})},run=execute)
            actor={'id':'user-id','username':'operator','role':'admin'}
            token=current_actor.set(actor)
            try:
                result=run(dashboard,'identity',{'confirmed':True})
            finally:current_actor.reset(token)
            for entry in result['results']:
                record=store.get(entry['result']['run_id'])
                self.assertEqual(record['metadata']['actor'],actor)
            for thread in list(store.threads.values()):thread.join(5)

    def test_fanout_is_bounded_isolates_failures_and_keeps_target_order(self):
        lock=threading.Lock();current=0;maximum=0
        def execute(target,operation,params):
            nonlocal current,maximum
            with lock:current+=1;maximum=max(maximum,current)
            time.sleep(.01)
            with lock:current-=1
            if target=='t2':raise OperationError('Host unreachable')
            return {'text':target}
        targets={f't{i}':({},None,None,{}) for i in range(9)}
        definition={'id':'test','targets':list(targets),'operation':'test','inputs':{},'confirmation':'Review hosts'}
        dashboard=SimpleNamespace(targets=targets,batches=[definition],run=execute)
        with self.assertRaises(OperationError):run(dashboard,'test',{})
        result=run(dashboard,'test',{'confirmed':True})
        self.assertEqual((result['passed'],result['failed']),(8,1));self.assertLessEqual(maximum,4)
        self.assertEqual([row['target'] for row in result['results']],list(targets))
        with self.assertRaises(OperationError):run(dashboard,'test',{'targets':['other'],'confirmed':True})

    def test_definitions_require_enabled_operations_matching_schemas_and_confirmation(self):
        feature={'operation':'read'}
        dashboard=SimpleNamespace(targets={'a':({},None,None,{'command':{'inputs':{'command':{'type':'text'}}}})},features={'read':feature})
        config={'batches':{'test':{'title':'Fleet','targets':['a'],'operation':'command'}}}
        with self.assertRaises(ConfigError):definitions(config,dashboard)
        config['batches']['test']['confirmation']='Run this?'
        self.assertEqual(definitions(config,dashboard)[0]['inputs'],{'command':{'type':'text'}})
        config['batches']['test']['targets']=['missing']
        with self.assertRaises(ConfigError):definitions(config,dashboard)

    def test_ssh_commands_feature_and_batch_discovery(self):
        with TemporaryDirectory() as directory:
            identity=Path(directory)/'key';identity.touch()
            config={'targets':{'ssh':{'connection':'ssh','host':'example.com','credential':'ssh','features':['ssh_commands','host_metrics']}},
                    'credentials':{'ssh':{'type':'ssh','username':'test','private_key':{'file':str(identity)},'known_hosts':{'file':str(identity)}}},'batches':{'commands':{'title':'Commands','targets':['ssh'],'operation':'ssh.command','confirmation':'Run?'}}}
            dashboard=Dashboard(config,discover([Path('backend/adapters')],{}))
            self.assertEqual(dashboard.public()['batches'][0]['operation'],'ssh.command')
            self.assertIn('ssh.command',dashboard.targets['ssh'][3])

    def test_adding_an_editor_does_not_turn_inventory_batches_into_actions(self):
        dashboard=SimpleNamespace(targets={'a':({},None,None,{'read':{'inputs':{}}})},features={'inventory':{'operation':'read','workflow':{'embedded':True,'actions':[]}}})
        config={'batches':{'inventory':{'title':'Inventory','targets':['a'],'operation':'read'}}}
        self.assertIsNone(definitions(config,dashboard)[0]['confirmation'])

    def test_environment_membership_supplies_reusable_fleet_targets(self):
        dashboard=SimpleNamespace(targets={key:({},None,None,{'read':{'inputs':{}}}) for key in ['a','b','c']},features={'inventory':{'operation':'read'}})
        config={'environments':{'one':{'targets':['a','b'],'batches':['fleet']},'two':{'targets':['b','c'],'batches':['fleet']}},
                'batches':{'fleet':{'title':'Metrics','operation':'read'}}}
        self.assertEqual(definitions(config,dashboard)[0]['targets'],['a','b','c'])
        config['environments']['two']['targets']=['missing']
        with self.assertRaises(ConfigError):definitions(config,dashboard)
