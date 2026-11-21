"""Validation for reusable workflow extensions, independent of resource adapters."""
import jsonata
from backend.dashboard_core import ConfigError, mapping


def validate_workflow(workflow, context):
    if not workflow:return
    if not isinstance(workflow.get('fields',[]),list):raise ConfigError(f'{context}: workflow fields must be a list.')
    if type(workflow.get('embedded',False)) is not bool:raise ConfigError(f'{context}: embedded must be boolean.')
    defaults=mapping(workflow.get('defaults',{}),context)
    for provider,values in mapping(workflow.get('defaults_by_provider',{}),context).items():
        if not isinstance(provider,str):raise ConfigError(f'{context}: invalid workflow provider.')
        mapping(values,context)
    sections=workflow.get('sections',[])
    if not isinstance(sections,list):raise ConfigError(f'{context}: sections must be a list.')
    identifiers=set()
    for section in sections:
        section=mapping(section,context)
        if not isinstance(section.get('id'),str) or section['id'] in identifiers:raise ConfigError(f'{context}: section IDs must be unique strings.')
        identifiers.add(section['id'])
        if any(type(section.get(flag,False)) is not bool for flag in ('collapsible','collapsed')):raise ConfigError(f'{context}: section flags must be boolean.')
    initial=mapping(workflow.get('initial',{}),context)
    expressions=list(initial.values())
    for field in workflow.get('fields',[]):
        field=mapping(field,context)
        if not isinstance(field.get('key'),str):raise ConfigError(f'{context}: field requires a key.')
        if field.get('type')=='json':
            kind=field.get('json_type','object')
            if kind not in ('object','array'):raise ConfigError(f'{context}: JSON fields require object or array.')
            if field['key'] in defaults:
                value=defaults[field['key']]
                if not isinstance(value,list if kind=='array' else dict):raise ConfigError(f'{context}: JSON field default has the wrong type.')
    for action in workflow.get('actions',[]):
        expressions.extend(mapping(action.get('map',{}),context).values())
    for expression in expressions:
        if not isinstance(expression,str) or not expression or len(expression)>8192:raise ConfigError(f'{context}: initial/map values must be JSONata expressions under 8192 characters.')
        try:jsonata.Jsonata(expression,timeout=1000,stack=100,sequence=10000)
        except Exception as error:raise ConfigError(f'{context}: invalid workflow expression: {error}') from error
    if 'review' in workflow and not isinstance(workflow['review'],str):raise ConfigError(f'{context}: review requires a context path.')
