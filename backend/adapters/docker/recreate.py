"""Standalone Docker configuration cloning and non-destructive replacement plans."""
import hashlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from urllib.parse import quote

from backend.dashboard_core import CURRENT_TARGET
from backend.errors import ConfigError, OperationError
from backend.operation_runs import Step
from backend.ssh_transport import docker_socket, isolated_tunnels

RUN_LABEL='io.declarack.operation-run'


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()
def is_missing(error):return getattr(error,'status',None)==404


def endpoints(source):
    result={};automatic={source['Id'],source['Id'][:12],source['Name'].lstrip('/')}
    for name,settings in (source.get('NetworkSettings',{}).get('Networks') or {}).items():
        if name in ('host','none'):continue
        value={}
        for key in ('IPAMConfig','DriverOpts','Links'):
            if settings.get(key):value[key]=deepcopy(settings[key])
        aliases=[alias for alias in settings.get('Aliases') or [] if alias not in automatic]
        if aliases:value['Aliases']=sorted(aliases)
        result[name]=value
    return {'EndpointsConfig':result}


def mount_config(source):
    host=deepcopy(source['HostConfig']);specified={mount['Target']:mount for mount in host.get('Mounts') or []}
    mounts=[]
    for mount in source.get('Mounts') or []:
        kind=mount['Type'];target=mount['Destination']
        if kind not in ('bind','volume','tmpfs'):raise OperationError('Unsupported mount type for cloning: '+kind,409)
        if kind=='bind' and any(mode in ('z','Z') for mode in mount.get('Mode','').split(',')):raise OperationError('SELinux-relabeled legacy binds require deployment-managed recreation.',409)
        value=deepcopy(specified.get(target) or {'Type':kind,'Target':target,'ReadOnly':not mount.get('RW',True)})
        if kind=='volume':
            value['Source']=mount['Name'];value.setdefault('VolumeOptions',{})['NoCopy']=True
        elif kind=='bind':
            value['Source']=mount['Source']
            if mount.get('Propagation'):value.setdefault('BindOptions',{})['Propagation']=mount['Propagation']
        mounts.append(value)
    # Tmpfs declarations may not appear in inspect.Mounts. Keep their original settings.
    for target,value in specified.items():
        if value['Type']=='tmpfs' and not any(item['Target']==target for item in mounts):mounts.append(deepcopy(value))
    host.pop('Binds',None);host.pop('VolumesFrom',None);host['Mounts']=sorted(mounts,key=lambda mount:mount['Target'])
    host['AutoRemove']=False
    return host


def inspect_info(source):
    stable={key:source.get(key) for key in ('Id','Name','Config','HostConfig','Mounts','RestartCount')}
    stable['Mounts']=sorted(source.get('Mounts') or [],key=lambda mount:mount['Destination'])
    stable['state']={key:source.get('State',{}).get(key) for key in ('Running','Paused','Restarting','Dead','RemovalInProgress','StartedAt','FinishedAt')}
    stable['networks']=endpoints(source)
    config=deepcopy(source['Config'])
    if config.get('Hostname')==source['Id'][:12]:config.pop('Hostname',None)
    config.setdefault('Labels',{});config['Labels']={key:value for key,value in (config['Labels'] or {}).items() if key!=RUN_LABEL}
    name=source['Name'].lstrip('/')
    ports=[]
    for key,bindings in (source['HostConfig'].get('PortBindings') or {}).items():
        number,_,protocol=key.partition('/')
        for binding in bindings or []:
            ports.append({'port':int(number),'protocol':protocol or 'tcp','host_ip':binding.get('HostIp',''),'host_port':int(binding['HostPort']) if binding.get('HostPort') else '', '_binding':deepcopy(binding)})
    return {'supported':True,'fingerprint':digest(stable),'name':name,'copy_name':name[:100]+'-copy',
            'running':bool(source.get('State',{}).get('Running')),'ports':ports,'config':config,
            'host_config':mount_config(source),'networking_config':endpoints(source)}


def build_review(source, request):
    editor=inspect_info(source)
    if request['fingerprint']!=editor['fingerprint']:raise OperationError('The source changed. Refresh its details and preview again.',409)
    mode=request['mode'];name=request['name']
    if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}',name):raise OperationError('Choose a valid Docker container name.')
    if mode=='duplicate' and name==editor['name']:raise OperationError('A duplicate needs a different container name.')
    labels=source.get('Config',{}).get('Labels') or {}
    if labels.get('com.docker.swarm.service.id'):raise OperationError('Manage Swarm task containers through their service or stack.',409)
    if mode=='replace' and labels.get('com.docker.compose.project'):raise OperationError('Recreate Compose-managed containers through their Compose project.',409)
    state=source.get('State',{})
    if any(state.get(key) for key in ('Paused','Restarting','Dead','RemovalInProgress')):raise OperationError('The source must be stable and unpaused before cloning.',409)
    if mode=='replace' and source['HostConfig'].get('AutoRemove'):raise OperationError('Auto-remove containers cannot be retained as replacement backups.',409)
    own=os.environ.get('HOSTNAME','')
    if mode=='replace' and re.fullmatch('[a-f0-9]{12,64}',own) and source['Id'].startswith(own):raise OperationError('Update the active Declarack controller through its deployment, not from itself.',409)
    config=deepcopy(request['config']);host=deepcopy(request['host_config']);networking=deepcopy(request['networking_config'])
    if not isinstance(config.get('Image'),str) or not config['Image'].strip():raise OperationError('Supply an image reference.')
    if host.get('AutoRemove'):raise OperationError('AutoRemove must stay disabled so recovery can retain containers.')
    if host.get('Links'):raise OperationError('Legacy container links are unsupported; use user-defined networks.',409)
    if host.get('Binds') or host.get('VolumesFrom'):raise OperationError('Use explicit Mounts in the normalized HostConfig rather than Binds/VolumesFrom.')
    if host.get('ContainerIDFile'):raise OperationError('Clear ContainerIDFile before cloning; external ID-file updates cannot be recovered.',409)
    if any(str(host.get(key,'')).startswith('container:') for key in ('NetworkMode','PidMode','IpcMode')):raise OperationError('Shared container namespaces require deployment-managed recreation.',409)
    if not isinstance(networking.get('EndpointsConfig',{}),dict):raise OperationError('NetworkingConfig.EndpointsConfig must be an object.')
    if any(not isinstance(value,dict) for value in networking.get('EndpointsConfig',{}).values()):raise OperationError('Network endpoint settings must be objects.')
    mounts=host.get('Mounts') or []
    if not isinstance(mounts,list) or any(not isinstance(mount,dict) or mount.get('Type') not in ('bind','volume','tmpfs') or not isinstance(mount.get('Target'),str) for mount in mounts):raise OperationError('Mounts must be explicit bind, volume, or tmpfs objects.')
    warnings=['The new container has a new ID and image-based writable layer. Writable-layer changes are not copied.',
              'No containers or volumes are deleted automatically. The original is retained for replacement recovery.']
    if mode=='duplicate':
        config['Labels']={key:value for key,value in (config.get('Labels') or {}).items() if not key.startswith('com.docker.compose.') and key!=RUN_LABEL}
        if request['share_mounts']:warnings.append('This duplicate reuses source mounts. Starting two writers can corrupt application data.')
        else:
            fresh=[]
            for mount in mounts:
                if mount['Type']=='tmpfs':fresh.append(mount)
                elif mount['Type']=='volume':fresh.append({'Type':'volume','Target':mount['Target'],'ReadOnly':mount.get('ReadOnly',False),'VolumeOptions':{'NoCopy':False}})
            host['Mounts']=fresh
            warnings.append('Fresh storage: source bind mounts are omitted; volume destinations receive new anonymous local volumes. Driver-specific storage settings are not copied.')
        if not request['keep_ports']:
            host.pop('PortBindings',None);host['PublishAllPorts']=False
        else:warnings.append('Published ports are retained. A running source may already occupy them.')
        original=endpoints(source)['EndpointsConfig']
        for name_,endpoint in networking.get('EndpointsConfig',{}).items():
            old=original.get(name_,{})
            if endpoint.get('IPAMConfig')==old.get('IPAMConfig'):endpoint.pop('IPAMConfig',None)
            if endpoint.get('Aliases')==old.get('Aliases'):endpoint.pop('Aliases',None)
            if endpoint.get('MacAddress')==old.get('MacAddress'):endpoint.pop('MacAddress',None)
        config.pop('MacAddress',None)
    else:warnings.append('Replacement reuses the declared mounts. Recovery restores container configuration, not data modified inside shared storage.')
    if host.get('NetworkMode')=='host':warnings.append('Host networking bypasses port-binding isolation; host port conflicts are still possible.')
    host['AutoRemove']=False
    before={'name':editor['name'],'config':editor['config'],'host_config':editor['host_config'],'networking_config':editor['networking_config'],'running':editor['running']}
    after={'name':request['name'],'config':config,'host_config':host,'networking_config':networking,'running':request['start']}
    return {'before':before,'after':after,'request':deepcopy(request),'digest':digest([source['Id'],editor['fingerprint'],after,request]),'warnings':warnings}


def register(registry, services):
    normal_steps={'inspect','stop','rename','disconnect','create','connect','start','verify'}
    recovery_steps={'quarantine','restore-name','restore-networks','restore-state'}
    def validate(binding,schema):
        if binding.get('action') not in ('inspect','preview','apply'):raise ConfigError('Invalid container management action.')
        if binding['action']=='apply':
            for key,allowed in (('steps',normal_steps),('recovery',recovery_steps)):
                items=binding.get(key)
                if not isinstance(items,list) or {item.get('id') for item in items}!=allowed or len(items)!=len(allowed):raise ConfigError('Container plans must declare their complete named steps and recovery.')
                if [item['id'] for item in items] != (['inspect','stop','rename','disconnect','create','connect','start','verify'] if key=='steps' else ['quarantine','restore-name','restore-networks','restore-state']):raise ConfigError('Unsafe container plan ordering.')
    def execute(target,binding,inputs):
        def call(path,method='GET',body=None):return services['docker_request'](path,method,body,socket_path=docker_socket(target))
        if binding['action']=='inspect':
            source=call('/containers/'+quote(inputs['id'],safe='')+'/json')
            if services.get('demo_mode'):return {**source,'editor':{'supported':False,'error':'Container cloning requires a live Docker engine.'}}
            try:editor=inspect_info(source)
            except OperationError as error:editor={'supported':False,'error':str(error)}
            return {**source,'editor':editor}
        if services.get('demo_mode'):raise OperationError('Container cloning requires a live Docker engine.',409)
        request=inputs['request']
        required={'id','fingerprint','mode','name','start','config','host_config','networking_config','share_mounts','keep_ports','verify_timeout'}
        if set(request)!=required or request.get('mode') not in ('replace','duplicate') or any(type(request[key]) is not bool for key in ('start','share_mounts','keep_ports')) or type(request['verify_timeout']) is not int or not 1<=request['verify_timeout']<=120 or any(not isinstance(request[key],dict) for key in ('config','host_config','networking_config')):
            raise OperationError('Invalid reviewed container request.')
        if not isinstance(request.get('id'),str) or not re.fullmatch('[a-f0-9]{12,64}',request['id']) or not isinstance(request.get('fingerprint'),str):raise OperationError('Invalid source identity.')
        source=call('/containers/'+request['id']+'/json')
        review=build_review(source,request)
        if binding['action']=='preview':return review
        if inputs['digest']!=review['digest']:raise OperationError('Preview does not match these changes. Preview again.',409)
        daemon=call('/info').get('ID',docker_socket(target))
        original_name=source['Name'].lstrip('/');backup='declarack-backup-'+source['Id'][:12]+'-'+request['fingerprint'][:8]
        original_networks=endpoints(source)['EndpointsConfig']
        ctx={'source':source,'request':request,'review':review,'original_name':original_name,'backup_name':backup,'created_id':None,'stopped':False,'renamed':False,'disconnected':False,'source_touched':False,'quarantine_safe':False,'new_name':request['name']}
        def inspect(ctx):
            current=call('/containers/'+source['Id']+'/json')
            if inspect_info(current)['fingerprint']!=request['fingerprint']:raise OperationError('The source changed before execution.',409)
            try:
                existing=call('/containers/'+quote(request['name'],safe='')+'/json')
                if existing['Id']!=source['Id']:raise OperationError('The requested container name is already in use.',409)
            except Exception as error:
                if not is_missing(error):raise
            call('/images/'+quote(review['after']['config']['Image'],safe='')+'/json')
            for mount in review['after']['host_config'].get('Mounts') or []:
                if mount['Type']=='volume' and mount.get('Source'):call('/volumes/'+quote(mount['Source'],safe=''))
            if request['mode']=='replace':
                others=call('/containers/json?all=true')
                if len(others)>256:raise OperationError('Dependency inspection is limited to 256 containers; use deployment-managed recreation.',409)
                dependency_socket=docker_socket(target)
                def check(item):
                    if item['Id']==source['Id']:return
                    try:other=services['docker_request']('/containers/'+item['Id']+'/json',socket_path=dependency_socket)
                    except Exception as error:
                        if is_missing(error):return
                        raise
                    for key in ('NetworkMode','PidMode','IpcMode'):
                        value=other['HostConfig'].get(key,'')
                        if value.startswith('container:') and (source['Id'].startswith(value[10:]) or value[10:]==original_name):raise OperationError('Another container shares this container’s namespaces. Recreate the deployment together.',409)
                with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(check,others))
            for name in review['after']['networking_config'].get('EndpointsConfig',{}):call('/networks/'+quote(name,safe=''))
            return {'source_id':source['Id'],'image':review['after']['config']['Image']}
        def stop(ctx):
            ctx['source_touched']=True
            call('/containers/'+source['Id']+'/update','POST',{'RestartPolicy':{'Name':'no','MaximumRetryCount':0}})
            if source['State']['Running']:call('/containers/'+source['Id']+'/stop?t=10','POST');ctx['stopped']=True
            return {'source_id':source['Id'],'stopped':ctx['stopped']}
        def rename(ctx):
            ctx['source_touched']=True
            call('/containers/'+source['Id']+'/rename?name='+quote(backup,safe=''),'POST');ctx['renamed']=True
            return {'backup_id':source['Id'],'backup_name':backup}
        def disconnect(ctx):
            ctx['disconnected']=True
            for name in original_networks:call('/networks/'+quote(name,safe='')+'/disconnect','POST',{'Container':source['Id'],'Force':False})
            return {'networks':list(original_networks)}
        def create(ctx):
            after=review['after'];host=deepcopy(after['host_config']);desired=after['networking_config'].get('EndpointsConfig',{})
            mode=host.get('NetworkMode') or 'default';primary=mode if mode not in ('default','host','none') else 'bridge' if mode=='default' else None
            # Resolve network IDs to names for stable endpoint selection.
            if primary:primary=call('/networks/'+quote(primary,safe='')).get('Name',primary)
            ctx['primary']=primary
            networking={'EndpointsConfig':{primary:deepcopy(desired.get(primary,{}))}} if primary else {'EndpointsConfig':{}}
            payload=deepcopy(after['config']);payload['Labels']={**(payload.get('Labels') or {}),RUN_LABEL:ctx['run_id']}
            payload.update(HostConfig=host,NetworkingConfig=networking)
            created=call('/containers/create?name='+quote(request['name'],safe=''),'POST',payload)
            ctx['created_id']=created['Id']
            return {'container_id':created['Id'],'name':request['name']}
        def connect(ctx):
            for name,endpoint in review['after']['networking_config'].get('EndpointsConfig',{}).items():
                if name!=ctx.get('primary'):call('/networks/'+quote(name,safe='')+'/connect','POST',{'Container':ctx['created_id'],'EndpointConfig':endpoint})
            return {'container_id':ctx['created_id']}
        def start(ctx):call('/containers/'+ctx['created_id']+'/start','POST');return {'container_id':ctx['created_id']}
        def verify(ctx):
            deadline=time.monotonic()+request['verify_timeout']
            while True:
                current=call('/containers/'+ctx['created_id']+'/json');state=current['State']
                if not request['start']:
                    if state['Running']:raise OperationError('The new container unexpectedly started.')
                    return {'container_id':ctx['created_id'],'state':state['Status']}
                if not state['Running']:raise OperationError('The new container exited before verification. Inspect its logs.',409)
                health=(state.get('Health') or {}).get('Status')
                if health in (None,'healthy'):return {'container_id':ctx['created_id'],'state':state['Status'],'health':health}
                if health=='unhealthy' or time.monotonic()>=deadline:raise OperationError('The new container did not become healthy before the verification deadline.',409)
                time.sleep(.5)
        def quarantine(ctx):
            if not ctx['created_id']:
                query=quote(json.dumps({'label':[RUN_LABEL+'='+ctx['run_id']]}),safe='')
                found=call('/containers/json?all=true&filters='+query)
                if found:ctx['created_id']=found[0]['Id']
            if not ctx['created_id']:
                ctx['quarantine_safe']=True
                return {'unchanged':True}
            id=ctx['created_id'];current=call('/containers/'+id+'/json')
            if current['State'].get('Running') or current['State'].get('Restarting'):
                try:call('/containers/'+id+'/stop?t=10','POST')
                except Exception:
                    latest=call('/containers/'+id+'/json')
                    if latest['State'].get('Running') or latest['State'].get('Restarting'):raise
            # Updating a rapidly exiting process can race runc. Stop first, then
            # confirm persisted restart isolation even if Docker reports an error.
            try:call('/containers/'+id+'/update','POST',{'RestartPolicy':{'Name':'no','MaximumRetryCount':0}})
            except Exception:
                latest=call('/containers/'+id+'/json')
                if latest['HostConfig'].get('RestartPolicy',{}).get('Name')!='no':raise
            latest=call('/containers/'+id+'/json')
            if latest['State'].get('Running') or latest['State'].get('Restarting') or latest['HostConfig'].get('RestartPolicy',{}).get('Name')!='no':raise OperationError('Replacement shutdown/restart isolation was not confirmed; original must remain stopped.',409)
            ctx['quarantine_safe']=True
            failed='declarack-failed-'+id[:12]+'-'+ctx['run_id'][:8]
            call('/containers/'+id+'/rename?name='+failed,'POST');ctx['failed_name']=failed
            for name in (current.get('NetworkSettings',{}).get('Networks') or {}):
                if name not in ('host','none'):call('/networks/'+quote(name,safe='')+'/disconnect','POST',{'Container':id,'Force':False})
            return {'container_id':id,'retained_as':failed}
        def restore_name(ctx):
            current=call('/containers/'+source['Id']+'/json')
            if current['Name'].lstrip('/')!=original_name:call('/containers/'+source['Id']+'/rename?name='+quote(original_name,safe=''),'POST')
            return {'source_id':source['Id'],'name':original_name}
        def restore_networks(ctx):
            current=call('/containers/'+source['Id']+'/json');connected=current.get('NetworkSettings',{}).get('Networks') or {}
            for name,endpoint in original_networks.items():
                if name not in connected:call('/networks/'+quote(name,safe='')+'/connect','POST',{'Container':source['Id'],'EndpointConfig':endpoint})
            return {'networks':list(original_networks)}
        def restore_state(ctx):
            if not ctx['quarantine_safe']:raise OperationError('Replacement shutdown/restart isolation was not confirmed. Original remains stopped; inspect both containers before manual recovery.',409)
            call('/containers/'+source['Id']+'/update','POST',{'RestartPolicy':source['HostConfig'].get('RestartPolicy') or {'Name':'no'}})
            current=call('/containers/'+source['Id']+'/json')
            if source['State']['Running'] and not current['State']['Running']:call('/containers/'+source['Id']+'/start','POST')
            return {'source_id':source['Id'],'running':source['State']['Running']}
        functions={'inspect':inspect,'stop':stop,'rename':rename,'disconnect':disconnect,'create':create,'connect':connect,'start':start,'verify':verify,'quarantine':quarantine,'restore-name':restore_name,'restore-networks':restore_networks,'restore-state':restore_state}
        def steps(definitions):
            result=[]
            for definition in definitions:
                id=definition['id'];condition=None
                if id in ('stop','rename','disconnect'):condition=lambda ctx:request['mode']=='replace'
                if id in ('restore-name','restore-networks','restore-state'):condition=lambda ctx:request['mode']=='replace' and ctx['source_touched']
                if id=='start':condition=lambda ctx:request['start']
                result.append(Step(id,definition['title'],functions[id],condition,definition.get('retry_safe',False)))
            return result
        return services['operation_runs']().start(target=CURRENT_TARGET.get(),resource='docker:'+daemon+':'+source['Id'],steps=steps(binding['steps']),recovery=steps(binding['recovery']),context=ctx,
            metadata={'operation':'container-'+request['mode'],'source_id':source['Id'],'source_name':original_name,'new_name':request['name'],'backup_name':backup if request['mode']=='replace' else None,'was_running':source['State']['Running'],'original_restart_policy':source['HostConfig'].get('RestartPolicy'),'original_networks':original_networks},
            result=lambda ctx:{'container_id':ctx['created_id'],'source_id':source['Id'],'backup_name':backup if ctx['renamed'] else None,'failed_name':ctx.get('failed_name')},execution_context=isolated_tunnels)
    registry.executor('docker.container_manage','docker_socket',validate,execute)
