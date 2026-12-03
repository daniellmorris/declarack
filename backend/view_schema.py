"""Validation shared by inventory tables and multi-target dashboard panels."""
import jsonata

from backend.configuration_types import mapping
from backend.errors import ConfigError


def expression(value, context):
    if not isinstance(value,str) or not value or len(value)>8192:raise ConfigError(f'{context}: expected a JSONata expression under 8192 characters.')
    try:jsonata.Jsonata(value,timeout=1000,stack=100,sequence=10000)
    except Exception as error:raise ConfigError(f'{context}: invalid expression: {error}') from error


def table_settings(definition, context):
    if type(definition.get("exports", True)) is not bool:raise ConfigError(f"{context}: exports must be boolean.")
    if 'row_tone' in definition:expression(definition['row_tone'],context)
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
    key=definition.get('selection_key',definition.get('details',{}).get('row_id',definition.get('children',{}).get('row_id')))
    if 'selection_key' in definition and (not isinstance(key,str) or not key):raise ConfigError(f'{context}: selection_key must be a field path.')
    bulk_operations=set()
    for action in definition.get('actions',[]):
        for condition in ('visible_when', 'enabled_when'):
            if condition in action:expression(action[condition],context)
        if 'presentation' in action:
            presentation=mapping(action['presentation'],context)
            if set(presentation)-{'placement','viewer'} or presentation.get('placement','page') not in ('row','page','dialog') or presentation.get('viewer','text') not in ('text','json','structured'):
                raise ConfigError(f'{context}: presentation requires placement row/page/dialog and viewer text/json/structured.')
            if not isinstance(action.get('output'),str) or not action['output'] or action.get('bulk') or action.get('terminal') or action.get('file_browser'):
                raise ConfigError(f'{context}: output presentation requires an output action, not a bulk or session action.')
            if presentation.get('placement')=='row' and (not isinstance(key,str) or not key or not action.get('row') or action.get('detail') or action.get('back') or action.get('result')=='replace'):
                raise ConfigError(f'{context}: row output requires row inputs and a stable selection_key/details.row_id/children.row_id; detail, back and replace are incompatible.')
        if type(action.get('bulk',False)) is not bool:raise ConfigError(f'{context}: bulk must be boolean.')
        if action.get('bulk'):
            if action.get('operation') in bulk_operations:raise ConfigError(f'{context}: bulk operation names must be unique.')
            bulk_operations.add(action.get('operation'))
            if not isinstance(key,str) or not key or not action.get('row') or not action.get('confirmation') or any(action.get(flag) for flag in ('terminal','file_browser','hidden')):raise ConfigError(f'{context}: bulk actions require row inputs, stable selection key and confirmation.')
            if not isinstance(action['row'],dict) or any(not isinstance(path,str) or not path for path in action['row'].values()):raise ConfigError(f'{context}: bulk row inputs must be field paths.')
            if 'enabled_when' in action:expression(action['enabled_when'],context)


def capabilities(feature, operations, context):
    selector=feature.get('selector')
    if selector is not None:
        selector=mapping(selector, context)
        if set(selector)-{'operation','input','label','rows','value','text','inputs','all'}:
            raise ConfigError(f'{context}: unsupported selector setting.')
        for key in ('operation','input','label','value','text'):
            if not isinstance(selector.get(key),str) or not selector[key]:raise ConfigError(f'{context}: selector requires {key}.')
        for key in ('rows','value','text'):expression(selector.get(key,'$'),context)
        supplied=mapping(selector.get('inputs',{}),context)
        if 'all' in selector:
            choice=mapping(selector['all'],context)
            if set(choice)!={'value','label'} or any(not isinstance(value,str) or not value for value in choice.values()):raise ConfigError(f'{context}: selector all needs value and label.')
        if selector['operation'] not in operations:raise ConfigError(f'{context}: unknown selector operation.')
        from backend.errors import OperationError
        from backend.input_schema import arguments
        for binding in operations[selector['operation']]['bindings'].values():
            try:arguments(binding.get('inputs',{}),supplied)
            except OperationError as error:raise ConfigError(f'{context}: invalid selector lookup inputs: {error}') from error
            if operations[selector['operation']].get('on_demand') or binding.get('method','GET') not in ('GET','HEAD'):raise ConfigError(f'{context}: selector requires an automatic read operation.')
        for provider,binding in operations[feature['operation']]['bindings'].items():
            if provider not in operations[selector['operation']]['bindings']:continue
            field=binding.get('inputs',{}).get(selector['input'])
            if not field or field.get('type') not in ('string','choice'):raise ConfigError(f'{context}: selector input must be a declared string or choice.')
    status=feature.get('collection_status')
    if status is not None:
        status=mapping(status,context)
        for key in ('rows','label','error'):expression(status.get(key),context)
    for action in feature.get('actions',[]):
        for capability,roles in [('terminal',('read','write','resize','close')),('file_browser',('read',))]:
            if capability not in action:continue
            definition=mapping(action[capability],context)
            if capability=='terminal' and not action.get('terminal'):raise ConfigError(f'{context}: terminal requires transport operations.')
            for role in roles:
                if definition.get(role) not in operations:raise ConfigError(f'{context}: {capability} needs a declared {role} operation.')
            # Every transport operation must be an explicitly available action on this feature.
            declared={item.get('operation') for item in feature.get('actions',[])}
            if any(definition[role] not in declared for role in roles):raise ConfigError(f'{context}: capability transport operations must be declared as feature actions.')


def define_fields(fields, feature):
    if not isinstance(fields, list) or any(not isinstance(field, dict) or
            not all(isinstance(field.get(key), str) for key in ("label", "value")) for field in fields):
        raise ConfigError(f"{feature}: columns and fields require labels and JSONata expressions.")

    from backend.presentation_schema import value_format
    for field in fields:
        if "format" in field:value_format(field["format"], feature)


def related_operations(feature):
    operations = []
    def visit(definition):
        if not isinstance(definition, dict):
            return
        if definition.get("operation"):
            operations.append(definition["operation"])
        visit(definition.get("children"))
        for section in definition.get("sections", []):
            visit(section)
    visit(feature.get("children"))
    visit(feature.get("related"))
    return operations
