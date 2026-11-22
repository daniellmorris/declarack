import json
import threading
import time
import unittest
from tempfile import TemporaryDirectory

from sqlalchemy import insert

from backend.errors import OperationError
from backend.operation_runs import RunStore, Step
from backend.storage.schema import runs


def wait(store,id):
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        record=store.get(id)
        if record['status'] in ('completed','failed','interrupted'):return record
        time.sleep(.01)
    raise AssertionError('Plan did not finish')

class OperationRuns(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.store=RunStore(self.directory.name)

    def test_server_owned_steps_lock_resource_and_survive_new_reader(self):
        entered=threading.Event();finish=threading.Event()
        def block(ctx):entered.set();finish.wait(3);return {'id':'created'}
        plan=self.store.start(target='host',resource='source',steps=[Step('create','Create',block)],result=lambda ctx:ctx['create'])
        self.addCleanup(finish.set);self.assertTrue(entered.wait(2))
        other=RunStore(self.directory.name)
        self.assertEqual(other.get(plan['run_id'])['status'],'running')
        with self.assertRaises(OperationError):other.start(target='alias',resource='source',steps=[Step('noop','Noop',lambda ctx:None)])
        finish.set();record=wait(self.store,plan['run_id'])
        self.assertEqual(record['status'],'completed');self.assertEqual(record['result'],{'id':'created'})
        self.assertEqual(other.get(plan['run_id'])['steps'][0]['status'],'completed')

    def test_recovery_is_explicit_best_effort_and_never_retries(self):
        called=[]
        def fail(ctx):called.append('fail');raise RuntimeError('primary failure')
        def recover_fail(ctx):called.append('recovery-fail');raise RuntimeError('recovery failure')
        result=self.store.start(target='host',resource='source',steps=[Step('first','First',lambda ctx:called.append('first')),Step('fail','Fail',fail,retry_safe=True),Step('not-run','No',lambda ctx:called.append('unexpected'))],recovery=[Step('recover-fail','Recover',recover_fail),Step('recover','Recover next',lambda ctx:called.append('recovered'))])
        record=wait(self.store,result['run_id'])
        self.assertEqual(called,['first','fail','recovery-fail','recovered'])
        self.assertEqual(record['status'],'failed');self.assertEqual(record['error'],'primary failure')
        self.assertEqual([row['status'] for row in record['recovery']],['failed','completed'])
        self.assertEqual(record['steps'][2]['status'],'pending')

    def test_orphaned_execution_is_interrupted_not_retried(self):
        id='a'*32
        with self.store.db() as db:
            db.execute(insert(runs).values(id=id,target='host',resource='source',status='running',started=1,metadata=json.dumps({'backup_name':'retained-backup'}),steps=json.dumps([{'id':'stop','status':'running'}]),recovery='[]',result='null'))
        result=self.store.get(id)
        self.assertEqual(result['status'],'interrupted');self.assertEqual(result['steps'][0]['status'],'interrupted')
        self.assertEqual(RunStore(self.directory.name).get(id)['status'],'interrupted')
        self.assertEqual(result['metadata']['backup_name'],'retained-backup')
    def test_journal_failure_does_not_prevent_declared_recovery(self):
        original=self.store.save;recovered=[]
        def fail_journal(id,**values):
            if values.get('status')=='recovering' or ('recovery' in values and not recovered):raise RuntimeError('database locked')
            return original(id,**values)
        self.store.save=fail_journal
        def fail(ctx):raise RuntimeError('primary failure')
        result=self.store.start(target='host',resource='journal',steps=[Step('fail','Fail',fail)],recovery=[Step('recover','Recover',lambda ctx:recovered.append(True))])
        record=wait(self.store,result['run_id'])
        self.assertEqual(recovered,[True]);self.assertEqual(record['recovery'][0]['status'],'completed')
        self.assertIn('journal update failed',record['error'])
    def test_bulk_journal_failure_stops_further_normal_mutations(self):
        original=self.store.save;called=[]
        def fail_journal(id,**values):
            if 'steps' in values and json.loads(values['steps'])[1]['status']=='running':raise RuntimeError('database locked')
            return original(id,**values)
        self.store.save=fail_journal
        result=self.store.start(target='host',resource='bulk-journal',steps=[Step('one','One',lambda ctx:called.append('one')),Step('two','Two',lambda ctx:called.append('two'))],continue_on_error=True)
        record=wait(self.store,result['run_id'])
        self.assertEqual(called,['one']);self.assertEqual(record['status'],'failed')
