import unittest
from copy import deepcopy
from pathlib import Path

from backend.adapter_registry import Registry, discover
from backend.adapters.swarm.management import preview, register
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments, input_schema


class Management(unittest.TestCase):
    def setUp(self):
        self.item={'ID':'a'*25,'Version':{'Index':7},'Spec':{'Name':'demo','Labels':{'keep':'yes'},'Mode':{'Replicated':{'Replicas':2}},'TaskTemplate':{'ContainerSpec':{'Image':'app:v1','Env':['KEEP=yes'],'Labels':{'untouched':'yes'}},'LogDriver':{'Name':'json-file'}},'FutureField':{'keep':[1,2]}},'PreviousSpec':{'Name':'demo','TaskTemplate':{'ContainerSpec':{'Image':'app:v0'}}}}
        self.binding={'resource':'services','action':'preview','paths':{'image':{'path':'TaskTemplate.ContainerSpec.Image','type':'string'},'env':{'path':'TaskTemplate.ContainerSpec.Env','type':'string_list'}}}
        self.inputs={'id':self.item['ID'],'version':7,'changes':{'image':'app:v2'}}

    def test_preview_preserves_unedited_and_unknown_fields_and_original_input(self):
        original=deepcopy(self.item);result=preview(self.item,self.binding,self.inputs)
        self.assertEqual(result['after']['TaskTemplate']['ContainerSpec']['Image'],'app:v2')
        self.assertEqual(result['after']['TaskTemplate']['ContainerSpec']['Env'],['KEEP=yes'])
        self.assertEqual(result['after']['FutureField'],{'keep':[1,2]})
        self.assertEqual(self.item,original)
        self.assertNotEqual(result['before'],result['after'])
        with self.assertRaises(OperationError):preview(self.item,self.binding,{**self.inputs,'version':6})
        with self.assertRaises(OperationError):preview(self.item,self.binding,{**self.inputs,'changes':{'unexpected':1}})

    def executor(self):
        calls=[]
        def call(path,method='GET',body=None,**kwargs):
            calls.append((path,method,deepcopy(body)))
            if path=='/info':return {'Swarm':{'ControlAvailable':True}}
            if method=='GET':return deepcopy(self.item)
            return {}
        registry=Registry();register(registry,{'docker_request':call})
        return registry.executors['swarm.manage'].execute,calls

    def test_apply_requires_matching_digest_and_uses_optimistic_version(self):
        execute,calls=self.executor();result=preview(self.item,self.binding,self.inputs)
        binding={**self.binding,'action':'apply'};target={'socket':'/tmp/docker.sock'}
        with self.assertRaises(OperationError):execute(target,binding,{**self.inputs,'digest':'stale'})
        self.assertFalse(any(method=='POST' for _,method,_ in calls))
        execute(target,binding,{**self.inputs,'digest':result['digest']})
        path,method,spec=calls[-1]
        self.assertEqual(path,'/services/'+self.item['ID']+'/update?version=7')
        self.assertEqual(spec['FutureField'],self.item['Spec']['FutureField'])
        self.item['Version']['Index']=8
        with self.assertRaises(OperationError):execute(target,binding,{**self.inputs,'digest':result['digest']})

    def test_rollback_is_version_checked_and_requires_previous_spec(self):
        execute,calls=self.executor();target={'socket':'/tmp/docker.sock'}
        execute(target,{**self.binding,'action':'rollback'},self.inputs)
        self.assertIn('rollback=previous',calls[-1][0])
        del self.item['PreviousSpec']
        with self.assertRaises(OperationError):execute(target,{**self.binding,'action':'rollback'},self.inputs)

    def test_object_defaults_and_jsonata_create_bodies(self):
        calls=[]
        def call(path,method='GET',body=None,**kwargs):calls.append((path,method,body));return {}
        registry=discover([Path('backend/adapters')],{'docker_request':call})
        dashboard=Dashboard({'targets':{'host':{'connection':'docker_socket','socket':'/tmp/docker.sock','features':['containers','networks']}}},registry)
        dashboard.run('host','containers.create',{'name':'demo','image':'app:v1','options':{'Image':'cannot-override','Env':['MODE=test'],'HostConfig':{'Memory':16777216}}})
        self.assertEqual(calls[-1][2]['Image'],'app:v1');self.assertEqual(calls[-1][2]['HostConfig']['Memory'],16777216)
        dashboard.run('host','networks.create',{'name':'demo','internal':False})
        self.assertEqual(calls[-1][2]['Driver'],'bridge')
        schema={'options':{'type':'object','default':{}}}
        a=arguments(schema,{});a['options']['mutated']=True
        self.assertEqual(arguments(schema,{})['options'],{})
        with self.assertRaises(OperationError):arguments(schema,{'options':[]})
        with self.assertRaises(ConfigError):input_schema({'options':{'type':'object','default':[]}},'test')

    def test_swarm_network_defaults_and_workflow_declarations(self):
        calls=[]
        def call(path,method='GET',body=None,**kwargs):
            calls.append((path,method,body))
            return {'Swarm':{'ControlAvailable':True}} if path=='/info' else {}
        dashboard=Dashboard({'targets':{'swarm':{'connection':'docker_socket','socket':'/tmp/docker.sock','swarm':True,'features':['services','nodes','networks']}}},discover([Path('backend/adapters')],{'docker_request':call}))
        dashboard.run('swarm','networks.create',{'name':'overlay-demo','internal':False,'attachable':True,'options':{'Labels':{'purpose':'test'},'IPAM':{'Config':[{'Subnet':'10.223.0.0/24'}]}}})
        self.assertEqual(calls[-1][2]['Driver'],'overlay');self.assertTrue(calls[-1][2]['Attachable'])
        self.assertEqual(calls[-1][2]['IPAM']['Config'][0]['Subnet'],'10.223.0.0/24')
        service=next(feature for feature in dashboard.public()['targets'][0]['features'] if feature['id']=='services')
        self.assertTrue(service['workflow']['embedded'])
        self.assertIn('swarm.services.apply',dashboard.targets['swarm'][3])

    def test_node_demotion_guard_and_preserved_node_settings(self):
        node={'ID':'b'*25,'Version':{'Index':3},'Spec':{'Name':'manager','Role':'manager','Availability':'active','Labels':{'keep':'true'}}}
        binding={'resource':'nodes','action':'apply','paths':{'role':{'path':'Role','type':'string'},'labels':{'path':'Labels','type':'string_map'}}}
        inputs={'id':node['ID'],'version':3,'changes':{'role':'worker'}}
        calls=[]
        def call(path,method='GET',body=None,**kwargs):
            calls.append((path,method,body))
            if path=='/info':return {'Swarm':{'ControlAvailable':True}}
            return [node] if path=='/nodes' else node
        registry=Registry();register(registry,{'docker_request':call})
        result=preview(node,binding,inputs)
        self.assertTrue(result['warnings'])
        with self.assertRaisesRegex(OperationError,'last manager'):
            registry.executors['swarm.manage'].execute({'socket':'/tmp/docker.sock'},binding,{**inputs,'digest':result['digest']})
        self.assertFalse(any(method=='POST' for _,method,_ in calls))
        result=preview(node,binding,{**inputs,'changes':{'labels':{'keep':'true','new':'true'}}})
        self.assertEqual(result['after']['Role'],'manager');self.assertEqual(result['after']['Availability'],'active')

    def test_noop_preview_and_invalid_expression_configuration(self):
        result=preview(self.item,self.binding,{**self.inputs,'changes':{'image':'app:v1'}})
        self.assertTrue(result['unchanged'])
        from backend.adapters_support import validate_request
        with self.assertRaises(ConfigError):validate_request({'path':'/test','body_expression':'['},{})
        with self.assertRaises(ConfigError):validate_request({'path':'/test','body':{},'body_expression':'{}'},{})
        from backend.workflow_schema import validate_workflow
        for workflow in ({'embedded':'yes'},{'fields':[{'key':'data','type':'json','json_type':'string'}]}, {'initial':{'name':'['}}, {'actions':[{'map':{'changes':42}}]}):
            with self.subTest(workflow=workflow),self.assertRaises(ConfigError):validate_workflow(workflow,'test')

    def test_empty_fields_preserve_nullable_and_absent_optional_subtrees(self):
        self.item['Spec']['EndpointSpec']=None
        binding={**self.binding,'paths':{**self.binding['paths'],'ports':{'path':'EndpointSpec.Ports','type':'object_list'}}}
        result=preview(self.item,binding,{**self.inputs,'changes':{'ports':[]}})
        self.assertTrue(result['unchanged']);self.assertIsNone(result['after']['EndpointSpec'])
        result=preview(self.item,binding,{**self.inputs,'changes':{'ports':[{'TargetPort':8080}]}})
        self.assertEqual(result['after']['EndpointSpec'],{'Ports':[{'TargetPort':8080}]})
