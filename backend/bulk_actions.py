"""Reviewed inventory selection execution, independent of resource adapters."""
import hashlib
import json
import time
from copy import deepcopy

import jsonata

from backend.errors import OperationError
from backend.input_schema import arguments
from backend.operation_runs import Step
from backend.ssh_transport import isolated_tunnels


def at(value,path):
    for part in path.split('.'):
        if not isinstance(value,dict):return None
        value=value.get(part)
    return value


def evaluate(query,data):
    try:return jsonata.Jsonata(query,timeout=1000,stack=100,sequence=10000).evaluate(data)
    except Exception as error:raise OperationError('Could not map bulk inventory: '+str(error)) from error


def prepare(dashboard,target_id,feature_id,body):
    if target_id not in dashboard.targets:raise OperationError('Unknown target.',404)
    settings,_,_,allowed=dashboard.targets[target_id]
    if feature_id not in settings.get('features',[]):raise OperationError('Unknown feature on this target.',404)
    feature=dashboard.features[feature_id]
    actions=[item for item in feature.get('actions',[]) if item.get('bulk') and item['operation']==body.get('operation') and item['operation'] in allowed]
    if len(actions)!=1:raise OperationError('Choose a configured bulk action.')
    action=actions[0];keys=body.get('keys')
    if not isinstance(keys,list) or not 1<=len(keys)<=100 or any(not isinstance(key,str) or not key or len(key)>512 for key in keys) or len(set(keys))!=len(keys):raise OperationError('Select 1–100 unique resource keys.')
    source_inputs=arguments(allowed[feature['operation']].get('inputs',{}),body.get('inputs',{}))
    inventory=dashboard.run(target_id,feature['operation'],source_inputs)
    entries=evaluate(feature.get('rows','$'),inventory)
    entries=[] if entries is None else entries if isinstance(entries,list) else [entries]
    if len(entries)>10000:raise OperationError('Bulk inventory exceeds 10,000 rows.')
    key_path=feature.get('selection_key',feature.get('details',{}).get('row_id'))
    indexed={}
    for entry in entries:
        key=at(entry,key_path)
        if key is None:continue
        if type(key) in (int,float) and abs(key)<=9007199254740991 and int(key)==key:key=str(int(key))
        elif not isinstance(key,str):raise OperationError('Bulk selection keys must be strings or safe integers. Map other identities to strings.',409)
        if key in indexed:raise OperationError('Inventory keys are ambiguous; configure a unique selection_key.',409)
        indexed[key]=entry
    prepared=[];skipped=[]
    for key in keys:
        entry=indexed.get(key)
        if entry is None:skipped.append({'key':key,'reason':'Resource no longer present.'});continue
        if action.get('visible_when') and not evaluate(action['visible_when'],entry):skipped.append({'key':key,'reason':'Action is unavailable for this resource scope.'});continue
        if action.get('enabled_when') and not evaluate(action['enabled_when'],entry):skipped.append({'key':key,'reason':'Action is not eligible for the current state.'});continue
        blocked=at(entry,action['disabled']) if action.get('disabled') else False
        if blocked:skipped.append({'key':key,'reason':'Action is disabled for this resource.'});continue
        schema=allowed[action['operation']].get('inputs',{})
        params={name:at(entry,path) for name,path in action['row'].items() if name in schema}
        # Inventory scope can supply shared inputs such as a selected node, but
        # cannot override an explicit row mapping.
        params={**{name:value for name,value in source_inputs.items() if name in schema},**params}
        try:params=arguments(schema,params)
        except OperationError as error:skipped.append({'key':key,'reason':str(error)});continue
        try:label=evaluate(feature['columns'][0]['value'],entry) if feature.get('columns') else key
        except OperationError:label=key
        if label is None or label=='':label=key
        if not isinstance(label,str):label=json.dumps(label,ensure_ascii=False)
        prepared.append({'key':key,'label':label[:300],'inputs':params})
    snapshot={'target':target_id,'feature':feature_id,'operation':action['operation'],'items':prepared,'skipped':skipped,'inputs':source_inputs}
    digest=hashlib.sha256(json.dumps(snapshot,sort_keys=True,allow_nan=False).encode()).hexdigest()
    return {**snapshot,'digest':digest,'confirmation':action['confirmation'],'eligible':len(prepared),'selected':len(keys)}


def run(dashboard,store,target_id,feature_id,body):
    if body.get('confirmed') is not True:raise OperationError('Confirm the reviewed bulk action.',409)
    preview=prepare(dashboard,target_id,feature_id,body)
    if body.get('digest')!=preview['digest']:raise OperationError('Selection or eligibility changed. Review this bulk action again.',409)
    if not preview['items']:raise OperationError('No eligible resources.')
    def step(index,item):
        def execute(ctx):
            result=dashboard.run(target_id,preview['operation'],deepcopy(item['inputs']))
            if isinstance(result,dict) and result.get('run_id'):
                child=result['run_id'];deadline=time.monotonic()+3600
                if child==ctx['run_id']:raise OperationError('A bulk run cannot wait for itself.')
                while True:
                    record=store.get(child)
                    if record['status']=='completed':result={'run_id':child,'result':record['result']};break
                    if record['status'] in ('failed','interrupted'):raise OperationError('Child run '+child+': '+(record['error'] or record['status']))
                    if time.monotonic()>=deadline:raise OperationError('Stopped waiting after one hour for child run '+child+'; inspect it before retrying.')
                    time.sleep(.5)
            return {'key':item['key'],'result':result}
        return Step('resource-'+str(index),item['label'],execute)
    return store.start(target=target_id,resource='bulk:'+target_id+':'+feature_id,
        steps=[step(index,item) for index,item in enumerate(preview['items'])],continue_on_error=True,execution_context=isolated_tunnels,
        metadata={'operation':preview['operation'],'feature':feature_id,'selected':preview['selected'],'eligible':preview['eligible'],'skipped':preview['skipped']},
        result=lambda ctx:{'selected':preview['selected'],'attempted':preview['eligible'],'passed':sum('resource-'+str(index) in ctx for index in range(len(preview['items']))),'skipped':preview['skipped']})
