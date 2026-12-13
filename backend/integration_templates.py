"""Adapter-owned setup templates, expanded as data and saved through folder settings."""
import hashlib
import json
import math
import re
from copy import deepcopy

import jsonata
import yaml

from backend.configuration_loader import configuration_snapshot
from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError

TOKEN=re.compile(r'\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}')
COMMON=[{'key':'id','label':'Target ID','required':True,'pattern':r'^[a-z][a-z0-9_-]{0,47}$','description':'A unique configuration identifier, for example staging-docker.'},
        {'key':'label','label':'Display name','required':True,'max_length':100}]


def validate(definition,context):
    from backend.workflow_schema import validate_workflow
    if set(definition)-{'title','description','fields','document'}:raise ConfigError(f'{context}: unsupported integration template setting.')
    if not isinstance(definition.get('title'),str) or not definition['title'].strip() or not isinstance(definition.get('description',''),str):raise ConfigError(f'{context}: template needs title/description text.')
    fields=definition.get('fields',[])
    if not isinstance(fields,list):raise ConfigError(f'{context}: template fields must be a list.')
    validate_workflow({'fields':[*COMMON,*[{k:v for k,v in field.items() if k!='credential_types'} for field in fields]],'actions':[]},context)
    if len(fields)>24 or any(field['key'] in ('id','label','environment') or field.get('type','text') not in ('text','number','checkbox','select') or field.get('options_from') for field in fields):raise ConfigError(f'{context}: template parameters must be simple scalar fields with unreserved names.')
    for field in fields:
        if 'credential_types' in field and (field.get('type')!='select' or not isinstance(field['credential_types'],list) or not field['credential_types'] or any(kind not in ('ssh','token','basic') for kind in field['credential_types'])):raise ConfigError(f'{context}: invalid credential type selector.')
        if not isinstance(field.get('label'),str) or not field['label'].strip():raise ConfigError(f'{context}: template fields require labels.')
        if field.get('type')=='select' and any(not isinstance(key,str) or not isinstance(label,str) for key,label in field['choices'].items()):raise ConfigError(f'{context}: template choices need string keys and labels.')
        if 'default' in field:
            try:parameters([{**field,'required':False}],{field['key']:field['default']})
            except OperationError as error:raise ConfigError(f'{context}: {error}') from error
    document=mapping(definition.get('document'),context)
    if set(document)-{'targets','operations','views','pages','checks','batches'}:raise ConfigError(f'{context}: templates may add targets, operations, views, pages, checks or batches.')
    if 'targets' not in document:raise ConfigError(f'{context}: template must create a target.')
    known={field['key'] for field in [*COMMON,*fields]}
    try:serialized=json.dumps(document,allow_nan=False)
    except (ValueError,TypeError) as error:raise ConfigError(f'{context}: template document must contain finite JSON values.') from error
    for token in TOKEN.findall(serialized):
        if token not in known:raise ConfigError(f'{context}: unknown template parameter {token}.')


def parameters(fields,supplied):
    if not isinstance(supplied,dict) or set(supplied)-{field['key'] for field in fields}:raise OperationError('Provide only declared template parameters.')
    values={}
    for field in fields:
        key=field['key'];value=supplied.get(key,field.get('default',False if field.get('type')=='checkbox' else ''))
        if field.get('required') and (value is None or value==''):raise OperationError(field['label']+' is required.')
        if value in (None,'') and not field.get('required'):values[key]='';continue
        kind=field.get('type','text')
        if kind=='checkbox':valid=type(value) is bool
        elif kind=='number':valid=type(value) in (int,float) and math.isfinite(value) and (not field.get('integer') or type(value) is int) and field.get('min',float('-inf'))<=value<=field.get('max',float('inf'))
        else:valid=isinstance(value,str) and len(value)<=field.get('max_length',4096) and '\0' not in value
        if not valid:raise OperationError('Invalid '+field['label']+'.')
        if field.get('pattern') and not re.search(field['pattern'],str(value)):raise OperationError(field['label']+' does not match the required format.')
        if kind=='select' and value not in field['choices']:raise OperationError('Choose a supported '+field['label']+'.')
        if field.get('format')=='jsonata':
            try:jsonata.Jsonata(value,timeout=1000,stack=100,sequence=10000)
            except Exception as error:raise OperationError(field['label']+' contains invalid JSONata.') from error
        values[key]=value
    return values


def expand(value,values):
    if isinstance(value,list):return [expand(item,values) for item in value]
    if isinstance(value,dict):
        result={}
        for key,item in value.items():
            key=expand(key,values);item=expand(item,values)
            if not isinstance(key,str):raise OperationError('Template keys must expand to strings.')
            if key in result:raise OperationError('Template expansion produced duplicate keys.')
            if item is not None and item!='':result[key]=item
        return result
    if not isinstance(value,str):return value
    match=TOKEN.fullmatch(value)
    if match:return deepcopy(values[match[1]])
    return TOKEN.sub(lambda match:str(values[match[1]]),value)


def path_prefix(files):
    numbers=[int(match[1]) for file in files if (match:=re.match(r'^zz-integrations/(\d+)-',file['path']))]
    return 'zz-integrations/'+str(max(numbers,default=0)+1).zfill(6)+'-'


def resolved_fields(template,config, *, include_credential_types=False):
    fields=deepcopy(template.get('fields',[]))
    for field in fields:
        kinds=field.pop('credential_types',None)
        if kinds:
            if include_credential_types:field['credential_types']=kinds
            field['choices']={key:profile.get('label',key) for key,profile in config.get('credentials',{}).items() if profile['type'] in kinds}
            if not field.get('required'):field['choices']={'':'No credential',**field['choices']}
    return fields


def catalog(dashboard,settings):
    snapshot=(settings.read() if getattr(settings,'documents',None) is not None else configuration_snapshot(settings.path)) if settings else None
    environments=mapping((snapshot or {}).get('config',{}).get('environments',{}),'environments')
    return {'templates':[{'id':key,'title':value['title'],'description':value.get('description',''),'fields':[*deepcopy(COMMON),*resolved_fields(value,(snapshot or {}).get('config',{}),include_credential_types=True)]} for key,value in dashboard.integration_templates.items()],
            'environments':[{'id':key,'label':mapping(value,key).get('label',key)} for key,value in environments.items()],
            'path_prefix':path_prefix((snapshot or {}).get('files',[])),'directory':bool((snapshot or {}).get('directory')),'writable':bool(getattr(settings,'creatable',False)),'revision':snapshot['revision'] if snapshot else None}


def preview(dashboard,settings,body):
    from backend.configuration_store import FolderSettings
    if not isinstance(settings,FolderSettings):raise OperationError('Save integrations through a folder-backed configuration. Templates can still be viewed.',409)
    template=dashboard.integration_templates.get(body.get('template'))
    if template is None:raise OperationError('Unknown integration template.',404)
    snapshot=settings.read() if getattr(settings,'documents',None) is not None else configuration_snapshot(settings.path)
    values=parameters([*COMMON,*resolved_fields(template,snapshot['config'])],body.get('values',{}));identifier=values['id']
    environment=body.get('environment','')
    if not isinstance(environment,str):raise OperationError('Environment must be an identifier.')
    if environment:
        try:named(environment,'Environment')
        except ConfigError as error:raise OperationError(str(error)) from error
    snapshot=settings.read() if getattr(settings,'documents',None) is not None else configuration_snapshot(settings.path)
    if body.get('revision')!=snapshot['revision']:raise OperationError('Configuration changed. Read the template catalog again before reviewing.',409)
    fragment=expand(template['document'],values)
    if set(fragment.get('targets',{}))!={identifier}:raise OperationError('An integration template must create exactly the requested target ID.')
    current=snapshot['config']
    for section,entries in fragment.items():
        entries=mapping(entries,section)
        existing=mapping(current.get(section,{}),section)
        installed=getattr(dashboard.registry,section,{}) if section in ('views','operations') else {}
        if any(key in existing or key in installed for key in entries):raise OperationError(f'{section}: an identifier already exists. Choose a different target ID.',409)
    if environment:
        old=current.get('environments',{}).get(environment,{})
        fragment['environments']={environment:{**deepcopy(old),'label':old.get('label',environment),'targets':[*old.get('targets',[]),identifier]}}
    content=yaml.safe_dump(fragment,sort_keys=False,allow_unicode=True)
    path=body.get('path') or path_prefix(snapshot['files'])+identifier+'.yaml'
    candidate=settings.preview_new(path,content,snapshot['revision'],dashboard)
    if {key:value for key,value in candidate.targets[identifier][0].items() if key not in ('views','_page_operations')}!=fragment['targets'][identifier]:raise OperationError('A later configuration file overrides this target. Choose a filename that sorts after it.',409)
    if environment and not any(group['id']==environment and identifier in group['targets'] for group in candidate.environments):raise OperationError('A later file overrides environment membership. Choose a filename that sorts after it.',409)
    digest=hashlib.sha256(json.dumps([body.get('template'),path,snapshot['revision'],content],sort_keys=True).encode()).hexdigest()
    return {'yaml':content,'path':path,'revision':snapshot['revision'],'digest':digest,'target_id':identifier,'environment':environment},candidate
