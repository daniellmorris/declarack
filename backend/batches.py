"""Config-defined, bounded multi-target operation execution."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError
from backend.ssh_transport import isolated_tunnels
from backend.view_schema import define_fields


def definitions(config, dashboard):
    result=[]
    raw=mapping(config.get('batches', {}),'batches')
    if len(raw)>32: raise ConfigError('Configure at most 32 batch pages.')
    for key, value in raw.items():
        named(key,'batches');value=mapping(value,key)
        if set(value)-{'title','targets','operation','confirmation','columns'}: raise ConfigError(f'{key}: unsupported batch setting.')
        targets=value.get('targets')
        if targets is None:
            targets=[]
            for environment in mapping(config.get('environments', {}),'environments').values():
                environment=mapping(environment,'environment')
                assigned=environment.get('batches', [])
                members=environment.get('targets', [])
                if not isinstance(assigned,list) or not isinstance(members,list):
                    raise ConfigError('Environment batches and targets must be lists.')
                if key in assigned:
                    for target in members:
                        if not isinstance(target,str):
                            raise ConfigError('Environment targets must name configured targets.')
                        if target not in targets:targets.append(target)
        operation=value.get('operation');schema=None
        if not isinstance(targets,list) or not 1<=len(targets)<=32 or any(not isinstance(target,str) or target not in dashboard.targets for target in targets) or len(set(targets))!=len(targets):
            raise ConfigError(f'{key}: provide 1–32 unique configured targets.')
        if not isinstance(value.get('title'),str) or not value['title'].strip(): raise ConfigError(f'{key}: provide a title.')
        if not isinstance(operation,str): raise ConfigError(f'{key}: provide an operation.')
        for target in targets:
            binding=dashboard.targets[target][3].get(operation)
            if binding is None: raise ConfigError(f'{key}: operation must be enabled on every target.')
            inputs=binding.get('inputs',{})
            if schema is not None and schema!=inputs: raise ConfigError(f'{key}: target input schemas must match.')
            schema=inputs
        confirmation=value.get('confirmation')
        if confirmation is not None and (not isinstance(confirmation,str) or not confirmation.strip()): raise ConfigError(f'{key}: confirmation must be text.')
        # Unreviewed actions cannot accidentally turn into fan-out changes.
        reads={feature['operation'] for feature in dashboard.features.values()}
        if operation not in reads and not confirmation: raise ConfigError(f'{key}: batch actions require a confirmation message.')
        columns=value.get('columns',[]);define_fields(columns,key)
        result.append({'id':key,'title':value['title'],'targets':targets,'operation':operation,'inputs':schema,
                       'confirmation':confirmation,'columns':columns})
    return result


def run(dashboard, key, body):
    definition=next((item for item in dashboard.batches if item['id']==key),None)
    if definition is None: raise OperationError('Unknown batch page.',404)
    selected=body.get('targets',definition['targets'])
    if not isinstance(selected,list) or not selected or any(not isinstance(item,str) or item not in definition['targets'] for item in selected) or len(selected)!=len(set(selected)):
        raise OperationError('Select targets from this configured batch.')
    if definition['confirmation'] and body.get('confirmed') is not True: raise OperationError('Confirm this multi-target action.',409)
    from backend.input_schema import arguments
    params=arguments(definition['inputs'],body.get('inputs',{}))
    def execute(target):
        started=time.monotonic();result={'target':target,'label':dashboard.targets[target][0].get('label',target)}
        try:
            with isolated_tunnels(): data=dashboard.run(target,definition['operation'],params)
            if len(json.dumps(data).encode())>64*1024: raise OperationError('Batch result exceeds 64 KiB for this target.')
            result.update(ok=True,result=data)
        except Exception as error: result.update(ok=False,error=str(error) or 'Operation failed.')
        return {**result,'duration_ms':round((time.monotonic()-started)*1000)}
    with ThreadPoolExecutor(max_workers=4) as pool: results=[future.result() for future in [pool.submit(copy_context().run,execute,target) for target in selected]]
    return {'results':results,'passed':sum(row['ok'] for row in results),'failed':sum(not row['ok'] for row in results)}
