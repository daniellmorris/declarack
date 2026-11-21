"""Version-checked specification editing described by adapter binding paths."""
import hashlib
import json
from copy import deepcopy
from urllib.parse import quote

from backend.adapters.docker.credentials import registry_auth
from backend.adapters.docker.identifiers import DOCKER_ID, constrained
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import docker_socket


def valid_value(kind, value):
    if kind == 'string': return isinstance(value,str) and bool(value.strip()) and len(value)<=2048
    if kind == 'object': return isinstance(value,dict)
    if kind == 'string_map': return isinstance(value,dict) and all(isinstance(key,str) and isinstance(item,str) for key,item in value.items())
    if kind == 'string_list': return isinstance(value,list) and len(value)<=1000 and all(isinstance(item,str) for item in value)
    if kind == 'object_list': return isinstance(value,list) and len(value)<=1000 and all(isinstance(item,dict) for item in value)
    return False


def preview(item, binding, inputs):
    if item['Version']['Index'] != inputs['version']:
        raise OperationError('This resource changed. Refresh its details and preview again.',409)
    changes=inputs['changes'];paths=binding.get('paths',{})
    if not isinstance(changes,dict) or set(changes)-paths.keys(): raise OperationError('Provide only the declared editable fields.')
    before=deepcopy(item['Spec']);after=deepcopy(before)
    for key,value in changes.items():
        rule=paths[key]
        if not valid_value(rule['type'],value): raise OperationError(f'Invalid value for {key}.')
        destination=after;parts=rule['path'].split('.')
        existing=before
        for part in parts:
            existing=existing.get(part) if isinstance(existing,dict) else None
        # Empty editor defaults must not materialize absent/null optional subtrees.
        if existing is None and value in ({},[]): continue
        for part in parts[:-1]:
            child=destination.get(part)
            if child is None:
                child={};destination[part]=child
            if not isinstance(child,dict): raise OperationError(f'{key}: existing parent is not an object.')
            destination=child
        destination[parts[-1]]=deepcopy(value)
    warnings=[]
    if binding['resource']=='nodes':
        if after.get('Role') not in ('manager','worker') or after.get('Availability') not in ('active','pause','drain'):
            raise OperationError('Invalid node role or availability.')
        if before.get('Role') != after.get('Role'):warnings.append('Changing a node role can affect manager quorum. Review cluster health first.')
        if before.get('Availability') != after.get('Availability'):warnings.append('Changing availability can reschedule running tasks.')
    elif (before.get('Labels') or {}).get('com.docker.stack.namespace'):
        warnings.append('This service belongs to a stack. Update its Compose source too, or a later stack deployment may overwrite these edits.')
    digest=hashlib.sha256(json.dumps([item['ID'],inputs['version'],changes,after],sort_keys=True,allow_nan=False).encode()).hexdigest()
    return {'id':item['ID'],'version':inputs['version'],'changes':changes,'before':before,'after':after,'digest':digest,'warnings':warnings,'unchanged':before==after}


def register(registry, services):
    def validate(binding,schema):
        if binding.get('resource') not in ('services','nodes') or binding.get('action') not in ('preview','apply','rollback'):
            raise ConfigError('Invalid Swarm management operation.')
        if not constrained(schema.get('id',{}), DOCKER_ID) or schema.get('version',{}).get('type')!='integer':
            raise ConfigError('Swarm management requires an ID and explicit version.')
        paths=binding.get('paths',{})
        if not isinstance(paths,dict):raise ConfigError('Editable paths must be a mapping.')
        for key,rule in paths.items():
            if not isinstance(key,str) or not isinstance(rule,dict) or rule.get('type') not in ('string','object','string_map','string_list','object_list'):
                raise ConfigError('Invalid editable field definition.')
            path=rule.get('path')
            if not isinstance(path,str) or not path or any(not part for part in path.split('.')):raise ConfigError('Invalid editable field path.')

    def execute(target,binding,inputs):
        socket=docker_socket(target)
        call=lambda path,method='GET',body=None:services['docker_request'](path,method,body,socket_path=socket)
        if not call('/info').get('Swarm',{}).get('ControlAvailable'):raise OperationError('This target must be an active Swarm manager.',409)
        path='/'+binding['resource']+'/'+quote(inputs['id'],safe='')
        item=call(path)
        if item['Version']['Index']!=inputs['version']:raise OperationError('This resource changed. Refresh its details and preview again.',409)
        if binding['action']=='rollback':
            if binding['resource']!='services' or not item.get('PreviousSpec'):raise OperationError('No previous service specification is available.',409)
            call(path+'/update?version='+str(inputs['version'])+'&rollback=previous&registryAuthFrom=previous-spec','POST',item['Spec'])
            return {'ok':True}
        result=preview(item,binding,inputs)
        if binding['action']=='preview':return result
        if inputs.get('digest')!=result['digest']:raise OperationError('Preview does not match these changes. Preview again before applying.',409)
        if result['unchanged']:return {'ok':True,'unchanged':True}
        if binding['resource']=='nodes' and item['Spec'].get('Role')=='manager' and result['after'].get('Role')=='worker':
            if sum(node['Spec'].get('Role')=='manager' for node in call('/nodes'))<=1:
                raise OperationError('Cannot demote the last manager.',409)
        image=result['after'].get('TaskTemplate',{}).get('ContainerSpec',{}).get('Image','')
        auth=registry_auth(target,image) if binding['resource']=='services' and image else None
        endpoint=path+'/update?version='+str(inputs['version'])
        if auth:services['docker_request'](endpoint,'POST',result['after'],socket_path=socket,headers={'X-Registry-Auth':auth})
        else:call(endpoint,'POST',result['after'])
        return {'ok':True}

    registry.executor('swarm.manage','docker_socket',validate,execute)
