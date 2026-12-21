"""Validation for reusable workflow extensions, independent of resource adapters."""
import math
import re

import jsonata

from backend.configuration_types import mapping
from backend.errors import ConfigError


def validate_workflow(workflow, context):
    if not workflow:return
    if not isinstance(workflow.get('fields',[]),list):raise ConfigError(f'{context}: workflow fields must be a list.')
    if type(workflow.get('embedded',False)) is not bool:raise ConfigError(f'{context}: embedded must be boolean.')
    from backend.form_options import dependencies
    dependencies(workflow.get('fields',[]),context)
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
    seed=mapping(workflow.get('seed',{}),context)
    if set(seed)-{'expression','omit'}:raise ConfigError(f'{context}: invalid form seed.')
    if not isinstance(seed.get('omit',[]),list) or any(not isinstance(path,str) or not path or any(not part for part in path.split('.')) for path in seed.get('omit',[])):raise ConfigError(f'{context}: seed omit requires field paths.')
    expressions=list(initial.values())+([seed['expression']] if 'expression' in seed else [])
    if 'summary_panel' in workflow:
        panel = mapping(workflow['summary_panel'], context)
        if not isinstance(panel.get('title'), str) or not isinstance(panel.get('fields'), list):
            raise ConfigError(f'{context}: summary panels require a title and fields.')
        for field in panel['fields']:
            field = mapping(field, context)
            if not isinstance(field.get('label'), str) or type(field.get('run_link', False)) is not bool:
                raise ConfigError(f'{context}: invalid summary panel field.')
            expressions.append(field.get('value'))
    for field in workflow.get('fields',[]):
        field=mapping(field,context)
        if not isinstance(field.get('key'),str):raise ConfigError(f'{context}: field requires a key.')
        expressions.extend(mapping(field.get('reset_map',{}),context).values())
        for flag in ('allow_custom','integer','required'):
            if flag in field and type(field[flag]) is not bool:raise ConfigError(f'{context}: {flag} must be boolean.')
        for bound in ('min','max'):
            if bound in field and (type(field[bound]) not in (int,float) or not math.isfinite(field[bound])):raise ConfigError(f'{context}: invalid numeric bound.')
        if field.get('min',float('-inf'))>field.get('max',float('inf')):raise ConfigError(f'{context}: reversed numeric bounds.')
        if 'max_length' in field and (type(field['max_length']) is not int or not 1<=field['max_length']<=65536):raise ConfigError(f'{context}: invalid maximum text length.')
        if 'pattern' in field:
            if not isinstance(field['pattern'],str) or len(field['pattern'])>256:raise ConfigError(f'{context}: invalid field pattern.')
            try:re.compile(field['pattern'])
            except re.error as error:raise ConfigError(f'{context}: invalid field pattern.') from error
        if 'format' in field and field['format']!='jsonata':raise ConfigError(f'{context}: unsupported field format.')
        if field.get('type')=='select' and not field.get('options_from') and not isinstance(field.get('choices'),dict):raise ConfigError(f'{context}: select fields require choices or options_from.')
        if field.get('type') in ('key-value','collection','string-list'):
            if type(field.get('max_items',256)) is not int or not 1<=field.get('max_items',256)<=1000:raise ConfigError(f'{context}: invalid structured row limit.')
            if field.get('type')=='collection' and (not isinstance(field.get('item_fields'),list) or not field['item_fields']):raise ConfigError(f'{context}: collections require item_fields.')
            if field.get('type')=='collection':
                keys=[]
                for column in field['item_fields']:
                    column=mapping(column,context)
                    if not isinstance(column.get('key'),str) or not isinstance(column.get('label'),str) or column.get('type','text') not in ('text','number','checkbox','select'):raise ConfigError(f'{context}: invalid collection column.')
                    if column.get('type')=='select' and (not isinstance(column.get('choices'),dict) or not column['choices']):raise ConfigError(f'{context}: select columns require choices.')
                    keys.append(column['key'])
                if len(keys)!=len(set(keys)):raise ConfigError(f'{context}: duplicate collection columns.')
            if 'key_pattern' in field and not isinstance(field['key_pattern'],str):raise ConfigError(f'{context}: key_pattern must be text.')
        if field.get('type')=='json':
            kind=field.get('json_type','object')
            if kind not in ('object','array'):raise ConfigError(f'{context}: JSON fields require object or array.')
            if field['key'] in defaults:
                value=defaults[field['key']]
                if not isinstance(value,list if kind=='array' else dict):raise ConfigError(f'{context}: JSON field default has the wrong type.')
    for action in workflow.get('actions',[]):
        expressions.extend(mapping(action.get('map',{}),context).values())
        if type(action.get('await_run',False)) is not bool:raise ConfigError(f'{context}: await_run must be boolean.')
        if 'open_result' in action and not isinstance(action['open_result'],str):raise ConfigError(f'{context}: open_result must be a result path.')
    for expression in expressions:
        if not isinstance(expression,str) or not expression or len(expression)>8192:raise ConfigError(f'{context}: initial/map values must be JSONata expressions under 8192 characters.')
        try:jsonata.Jsonata(expression,timeout=1000,stack=100,sequence=10000)
        except Exception as error:raise ConfigError(f'{context}: invalid workflow expression: {error}') from error
    if 'review' in workflow and not isinstance(workflow['review'],str):raise ConfigError(f'{context}: review requires a context path.')
