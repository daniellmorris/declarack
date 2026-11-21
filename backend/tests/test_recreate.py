import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, unquote, urlsplit

from backend.adapter_registry import Registry, discover
from backend.adapters.docker.recreate import build_review, inspect_info, register
from backend.dashboard_core import Dashboard
from backend.errors import OperationError
from backend.operation_runs import RunStore
from backend.tests.test_operation_runs import wait


class FakeDocker:
    def __init__(self):
        self.id='a'*64;self.new='b'*64;self.fail_start=False;self.calls=[]
        self.items={self.id:{'Id':self.id,'Name':'/source','Config':{'Image':'app:v1','Hostname':self.id[:12],'Env':['KEEP=yes'],'Labels':{},'Cmd':['app']},'HostConfig':{'AutoRemove':False,'NetworkMode':'demo','RestartPolicy':{'Name':'always'},'Mounts':[]},'Mounts':[{'Type':'volume','Name':'source-volume','Destination':'/data','RW':True,'Driver':'local'}],'State':{'Status':'running','Running':True,'StartedAt':'original'},'NetworkSettings':{'Networks':{'demo':{'Aliases':['source','custom-alias'],'IPAMConfig':{'IPv4Address':'10.1.0.5'}}}}}}
    def call(self,path,method='GET',body=None,**kwargs):
        self.calls.append((path,method,deepcopy(body)));url=urlsplit(path);parts=url.path.strip('/').split('/');query=parse_qs(url.query)
        if path=='/info':return {'ID':'engine'}
        if parts[0] in ('images','volumes'):return {'Id':'image','Name':'source-volume'}
        if parts[0]=='networks':
            if len(parts)==2:return {'Name':'demo','Id':'network'}
            item=self.items[body['Container']]
            if parts[-1]=='disconnect':item['NetworkSettings']['Networks'].pop(parts[1],None)
            else:item['NetworkSettings']['Networks'][parts[1]]=deepcopy(body.get('EndpointConfig',{}))
            return {}
        if url.path=='/containers/json':
            result=list(self.items.values())
            if 'filters' in query:
                label=json.loads(query['filters'][0])['label'][0];key,value=label.split('=',1)
                result=[item for item in result if item['Config']['Labels'].get(key)==value]
            return [{'Id':item['Id']} for item in result]
        if url.path=='/containers/create':
            self.items[self.new]={'Id':self.new,'Name':'/'+query['name'][0],'Config':{key:deepcopy(value) for key,value in body.items() if key not in ('HostConfig','NetworkingConfig')},'HostConfig':deepcopy(body['HostConfig']),'State':{'Status':'created','Running':False},'Mounts':[],'NetworkSettings':{'Networks':deepcopy(body['NetworkingConfig']['EndpointsConfig'])}}
            for mount in body['HostConfig'].get('Mounts',[]):
                self.items[self.new]['Mounts'].append({'Type':mount['Type'],'Name':mount.get('Source','new-anonymous'),'Destination':mount['Target'],'RW':not mount.get('ReadOnly',False)})
            return {'Id':self.new}
        name=unquote(parts[1]);id=next((id for id,item in self.items.items() if id==name or item['Name'].lstrip('/')==name),None)
        if id is None:raise OperationError('not found',404)
        item=self.items[id];action=parts[2] if len(parts)>2 else None
        if action=='json':return deepcopy(item)
        if action=='update':item['HostConfig'].update(deepcopy(body))
        elif action=='stop':item['State'].update(Running=False,Status='exited')
        elif action=='rename':item['Name']='/'+query['name'][0]
        elif action=='start':
            if id==self.new and self.fail_start:raise OperationError('failed new start',500)
            item['State'].update(Running=True,Status='running')
        else:raise AssertionError(path)
        return {}

class Recreate(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.store=RunStore(self.directory.name);self.docker=FakeDocker();self.registry=Registry()
        register(self.registry,{'docker_request':self.docker.call,'operation_runs':lambda:self.store})
        self.execute=self.registry.executors['docker.container_manage'].execute
        self.target={'socket':'/tmp/docker.sock'}
        ops=discover([Path('backend/adapters')],{}).operations
        self.apply=ops['containers.recreate.apply']['bindings']['docker_standalone']
    def request(self,mode='replace'):
        editor=inspect_info(self.docker.items[self.docker.id])
        return {'id':self.docker.id,'fingerprint':editor['fingerprint'],'mode':mode,'name':'source' if mode=='replace' else 'copy','start':True,'share_mounts':False,'keep_ports':False,'config':editor['config'],'host_config':editor['host_config'],'networking_config':editor['networking_config'],'verify_timeout':2}
    def run_plan(self,request):
        review=build_review(self.docker.items[self.docker.id],request)
        result=self.execute(self.target,self.apply,{'request':request,'digest':review['digest']})
        return wait(self.store,result['run_id'])
    def test_replacement_preserves_volume_and_retains_original_backup(self):
        record=self.run_plan(self.request())
        self.assertEqual(record['status'],'completed',record)
        source=self.docker.items[self.docker.id];created=self.docker.items[self.docker.new]
        self.assertTrue(source['Name'].startswith('/declarack-backup-'));self.assertFalse(source['State']['Running'])
        self.assertEqual(created['Name'],'/source');self.assertTrue(created['State']['Running'])
        self.assertEqual(source['HostConfig']['RestartPolicy']['Name'],'no')
        self.assertEqual(created['HostConfig']['RestartPolicy']['Name'],'always')
        self.assertEqual(created['Mounts'][0]['Name'],'source-volume')
        self.assertEqual(created['NetworkSettings']['Networks']['demo']['IPAMConfig'],{'IPv4Address':'10.1.0.5'})
        self.assertFalse(any(method=='DELETE' for _,method,_ in self.docker.calls))
    def test_failure_keeps_failed_container_and_restores_source(self):
        self.docker.fail_start=True;record=self.run_plan(self.request())
        self.assertEqual(record['status'],'failed');self.assertEqual(record['error'],'failed new start')
        source=self.docker.items[self.docker.id];failed=self.docker.items[self.docker.new]
        self.assertEqual(source['Name'],'/source');self.assertTrue(source['State']['Running'])
        self.assertEqual(source['HostConfig']['RestartPolicy']['Name'],'always')
        self.assertEqual(failed['HostConfig']['RestartPolicy']['Name'],'no')
        self.assertEqual(source['NetworkSettings']['Networks']['demo']['Aliases'],['custom-alias'])
        self.assertTrue(failed['Name'].startswith('/declarack-failed-'));self.assertFalse(failed['State']['Running'])
        self.assertTrue(all(row['status']=='completed' for row in record['recovery']))
    def test_duplicate_defaults_to_fresh_storage_and_no_source_state_changes(self):
        request=self.request('duplicate');request['start']=False
        request['host_config']['PortBindings']={'8080/tcp':[{'HostPort':'18080'}]}
        before=deepcopy(self.docker.items[self.docker.id]);record=self.run_plan(request)
        self.assertEqual(record['status'],'completed',record);self.assertEqual(self.docker.items[self.docker.id],before)
        created=self.docker.items[self.docker.new]
        self.assertEqual(created['Mounts'][0]['Name'],'new-anonymous');self.assertNotIn('PortBindings',created['HostConfig'])
        self.assertNotIn('IPAMConfig',created['NetworkSettings']['Networks']['demo']);self.assertNotIn('Aliases',created['NetworkSettings']['Networks']['demo'])
    def test_stale_preview_managed_sources_and_invalid_inputs_fail_before_mutation(self):
        request=self.request();request['fingerprint']='stale'
        with self.assertRaises(OperationError):build_review(self.docker.items[self.docker.id],request)
        request=self.request();self.docker.items[self.docker.id]['Config']['Labels']['com.docker.compose.project']='project'
        with self.assertRaises(OperationError):build_review(self.docker.items[self.docker.id],request)
        self.assertFalse(any(method!='GET' for _,method,_ in self.docker.calls))
    def test_provider_workflow_keeps_swarm_capabilities_unchanged(self):
        dashboard=Dashboard({'targets':{'local':{'connection':'docker_socket','socket':'/tmp/local','features':['containers']},'swarm':{'connection':'docker_socket','socket':'/tmp/swarm','swarm':True,'features':['containers']}}},discover([Path('backend/adapters')],{}))
        targets=dashboard.public()['targets']
        self.assertTrue(targets[0]['features'][0]['workflow']['embedded']);self.assertTrue(targets[1]['features'][0]['workflow']['create_only'])
        self.assertIn('containers.recreate.apply',dashboard.targets['local'][3]);self.assertNotIn('containers.recreate.apply',dashboard.targets['swarm'][3])
    def test_volume_selinux_marker_does_not_reject_non_bind_mounts(self):
        self.docker.items[self.docker.id]['Mounts'][0]['Mode']='z'
        self.assertTrue(inspect_info(self.docker.items[self.docker.id])['supported'])
    def test_preflight_failure_does_not_mutate_source(self):
        original=self.docker.call
        def fail_image(path,*args,**kwargs):
            if path.startswith('/images/'):raise OperationError('missing image',404)
            return original(path,*args,**kwargs)
        self.docker.call=fail_image
        self.registry=Registry()
        register(self.registry,{'docker_request':fail_image,'operation_runs':lambda:self.store})
        self.execute=self.registry.executors['docker.container_manage'].execute
        before=deepcopy(self.docker.items[self.docker.id]);record=self.run_plan(self.request())
        self.assertEqual(record['status'],'failed');self.assertEqual(self.docker.items[self.docker.id],before)
        self.assertTrue(all(row['status']=='skipped' for row in record['recovery'][1:]))
        self.assertFalse(any(method!='GET' for _,method,_ in self.docker.calls))

    def test_inspect_mount_order_does_not_invalidate_source_fingerprint(self):
        source=self.docker.items[self.docker.id]
        source['Mounts'].append({'Type':'volume','Name':'other','Destination':'/other','RW':True})
        original=inspect_info(source)
        source['Mounts'].reverse()
        self.assertEqual(inspect_info(source),original)

    def test_failed_quarantine_never_restarts_original_with_shared_storage(self):
        original=self.docker.call
        def fail_stop(path,*args,**kwargs):
            if path=='/containers/'+self.docker.new+'/stop?t=10':raise OperationError('stop unavailable',500)
            if path=='/containers/'+self.docker.new+'/json' and self.docker.new in self.docker.items:
                item=original(path,*args,**kwargs);item['State']['Running']=True;item['State']['Health']={'Status':'unhealthy'};return item
            return original(path,*args,**kwargs)
        self.registry=Registry();register(self.registry,{'docker_request':fail_stop,'operation_runs':lambda:self.store})
        self.execute=self.registry.executors['docker.container_manage'].execute
        request=self.request();request['name']='replacement'
        record=self.run_plan(request)
        self.assertEqual(record['status'],'failed');self.assertFalse(self.docker.items[self.docker.id]['State']['Running'])
        self.assertEqual(record['recovery'][-1]['status'],'failed')
        self.assertIn('not confirmed',record['recovery'][-1]['error'])
