"""Server-owned step execution with explicit recovery and durable run records."""
from contextlib import nullcontext, contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
from uuid import uuid4

from backend.dashboard_core import OperationError

TERMINAL = {'completed', 'failed', 'interrupted'}

@dataclass
class Step:
    id: str
    title: str
    execute: object
    when: object = None
    retry_safe: bool = False


class RunStore:
    def __init__(self, directory):
        self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True)
        self.locks=self.directory/'operation-locks';self.locks.mkdir(exist_ok=True)
        self.path=self.directory/'operation-runs.sqlite'
        self.threads={};self.thread_lock=threading.Lock()
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, target TEXT, resource TEXT, status TEXT, started REAL, finished REAL, metadata TEXT, steps TEXT, recovery TEXT, result TEXT, error TEXT)')

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=15);db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback();raise
        finally:db.close()

    def file_lock(self, name):
        handle=(self.locks/name).open('a')
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close();raise OperationError('Another operation is already running for this resource.',409)
        return handle

    @staticmethod
    def rows(steps):
        return [{'id':step.id,'title':step.title,'retry_safe':step.retry_safe,'status':'pending'} for step in steps]

    @staticmethod
    def bounded(value):
        try:
            text=json.dumps(value,allow_nan=False)
            return text if len(text.encode())<=128*1024 else json.dumps({'truncated':True})
        except (TypeError,ValueError):return json.dumps({'unavailable':'Result could not be serialized.'})

    def start(self, *, target, resource, steps, recovery=(), context=None, metadata=None, result=None, execution_context=None, continue_on_error=False):
        identifiers=[step.id for step in steps]
        if not steps or len(identifiers)!=len(set(identifiers)):raise OperationError('A plan needs uniquely named steps.')
        resource_lock=self.file_lock('resource-'+hashlib.sha256(resource.encode()).hexdigest())
        run_id=uuid4().hex;run_lock=None
        try:
            run_lock=self.file_lock('run-'+run_id)
            ctx=dict(context or {});ctx['run_id']=run_id
            state={'steps':self.rows(steps),'recovery':self.rows(recovery)}
            with self.db() as db:
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(run_id,target,resource,'running',time.time(),None,json.dumps(metadata or {}),json.dumps(state['steps']),json.dumps(state['recovery']),'null',None))
                db.execute("DELETE FROM runs WHERE status IN ('completed','failed','interrupted') AND id NOT IN (SELECT id FROM runs ORDER BY started DESC LIMIT 1000)")
            def worker():
                error=None;status='completed'
                try:
                    with execution_context() if execution_context else nullcontext():
                        try:
                            self.execute_steps(run_id,steps,ctx,state,'steps',continue_on_error=continue_on_error)
                            failed=sum(row['status']=='failed' for row in state['steps'])
                            if failed:raise OperationError(f'{failed} resource operation(s) failed. Review individual results before retrying.')
                        except Exception as failure:
                            error=str(failure) or type(failure).__name__;status='failed'
                            try:self.save(run_id,status='recovering',error=error)
                            except Exception as journal_failure:error+='; journal update failed: '+str(journal_failure)
                            self.execute_steps(run_id,recovery,ctx,state,'recovery',best_effort=True)
                    summary=result(ctx) if result else None
                    self.save(run_id,status=status,finished=time.time(),result=self.bounded(summary),error=error)
                except Exception as failure:
                    self.save(run_id,status='failed',finished=time.time(),error=error or str(failure))
                finally:
                    run_lock.close();resource_lock.close()
                    (self.locks/('run-'+run_id)).unlink(missing_ok=True)
                    with self.thread_lock:self.threads.pop(run_id,None)
            thread=threading.Thread(target=worker,name='declarack-operation-'+run_id[:8],daemon=True)
            with self.thread_lock:self.threads[run_id]=thread
            thread.start()
            return {'run_id':run_id,'status':'running'}
        except Exception:
            if run_lock:run_lock.close()
            resource_lock.close()
            raise

    def save(self, run_id, **values):
        with self.db() as db:
            db.execute('UPDATE runs SET '+','.join(key+'=?' for key in values)+' WHERE id=?',(*values.values(),run_id))

    def execute_steps(self, run_id, steps, ctx, state, key, best_effort=False, continue_on_error=False):
        def persist():
            try:self.save(run_id,**{key:json.dumps(state[key])})
            except Exception:
                if not best_effort:raise
        for index,step in enumerate(steps):
            row=state[key][index]
            # Normal execution must journal before a side effect. Recovery safety
            # actions still run if the journal itself is unavailable.
            row.update(status='running',started=time.time())
            persist()
            try:
                if step.when and not step.when(ctx):row['status']='skipped';continue
                value=step.execute(ctx)
                row.update(status='completed',finished=time.time(),result=json.loads(self.bounded(value)))
                ctx[step.id]=value
            except Exception as failure:
                row.update(status='failed',finished=time.time(),error=str(failure) or type(failure).__name__)
                if not (best_effort or continue_on_error):raise
            finally:persist()

    def record(self, row):
        result=dict(row)
        for key in ('metadata','steps','recovery','result'):result[key]=json.loads(result[key])
        if result['status'] in ('running','recovering'):
            try:handle=self.file_lock('run-'+result['id'])
            except OperationError:return result
            else:
                handle.close()
                with self.db() as db:
                    db.execute("UPDATE runs SET status='interrupted',finished=?,error='Backend stopped during execution; inspect resources before recovery or retry.' WHERE id=? AND status IN ('running','recovering')",(time.time(),result['id']))
                    latest=db.execute('SELECT * FROM runs WHERE id=?',(result['id'],)).fetchone()
                result=dict(latest)
                for key in ('metadata','steps','recovery','result'):result[key]=json.loads(result[key])
        if result['status']=='interrupted':
            for key in ('steps','recovery'):
                for step in result[key]:
                    if step['status']=='running':step['status']='interrupted'
        return result

    def get(self, run_id):
        with self.db() as db:row=db.execute('SELECT * FROM runs WHERE id=?',(run_id,)).fetchone()
        if row is None:raise OperationError('Unknown operation run.',404)
        return self.record(row)

    def list(self):
        with self.db() as db:rows=db.execute('SELECT * FROM runs ORDER BY started DESC LIMIT 100').fetchall()
        return {'runs':[self.record(row) for row in rows]}
