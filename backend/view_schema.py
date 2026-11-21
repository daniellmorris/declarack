"""Validation shared by inventory tables and multi-target dashboard panels."""
import jsonata
from backend.dashboard_core import ConfigError, mapping


def expression(value, context):
    if not isinstance(value,str) or not value or len(value)>8192:raise ConfigError(f'{context}: expected a JSONata expression under 8192 characters.')
    try:jsonata.Jsonata(value,timeout=1000,stack=100,sequence=10000)
    except Exception as error:raise ConfigError(f'{context}: invalid expression: {error}') from error


def table_settings(definition, context):
    filters=definition.get('filters',[])
    if not isinstance(filters,list) or len(filters)>12:raise ConfigError(f'{context}: configure at most 12 filters.')
    keys=set()
    for item in filters:
        item=mapping(item,context)
        if set(item)-{'key','label','value','choices'}:raise ConfigError(f'{context}: unsupported filter setting.')
        if not isinstance(item.get('key'),str) or not item['key'] or item['key'] in keys:raise ConfigError(f'{context}: filters need unique keys.')
        keys.add(item['key'])
        if not isinstance(item.get('label'),str) or not item['label']:raise ConfigError(f'{context}: filters need labels.')
        choices=item.get('choices')
        if not isinstance(choices,dict) or not choices or len(choices)>100 or any(not isinstance(key,str) or not key or not isinstance(label,str) for key,label in choices.items()):raise ConfigError(f'{context}: filters require nonempty string choices.')
        expression(item.get('value'),context)
    interval=definition.get('refresh_interval',0)
    if type(interval) is not int or (interval!=0 and not 5<=interval<=3600):raise ConfigError(f'{context}: refresh_interval must be 0 or 5–3600 seconds.')


def feature_settings(definition,context):
    table_settings(definition,context)
    key=definition.get('selection_key',definition.get('details',{}).get('row_id'))
    if 'selection_key' in definition and (not isinstance(key,str) or not key):raise ConfigError(f'{context}: selection_key must be a field path.')
    bulk_operations=set()
    for action in definition.get('actions',[]):
        if type(action.get('bulk',False)) is not bool:raise ConfigError(f'{context}: bulk must be boolean.')
        if action.get('bulk'):
            if action.get('operation') in bulk_operations:raise ConfigError(f'{context}: bulk operation names must be unique.')
            bulk_operations.add(action.get('operation'))
            if not isinstance(key,str) or not key or not action.get('row') or not action.get('confirmation') or any(action.get(flag) for flag in ('terminal','file_browser','hidden')):raise ConfigError(f'{context}: bulk actions require row inputs, stable selection key and confirmation.')
            if not isinstance(action['row'],dict) or any(not isinstance(path,str) or not path for path in action['row'].values()):raise ConfigError(f'{context}: bulk row inputs must be field paths.')
            if 'enabled_when' in action:expression(action['enabled_when'],context)
