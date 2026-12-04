"""Read-source references and dependency validation for generic form fields."""
from backend.errors import ConfigError
from backend.view_schema import related_operations


def operations(workflow, provider=None):
    return [field['options_from']['operation'] for field in workflow.get('fields',[]) if field.get('options_from') and (provider is None or not field.get('when',{}).get('provider') or field['when']['provider']==provider)]


def reads(views):
    result=set()
    for feature in views.values():result.update([feature.get('operation'),feature.get('selector', {}).get('operation'),feature.get('details',{}).get('operation'),*related_operations(feature)])
    return result


def dependencies(fields,context):
    from backend.view_schema import expression
    if any(not isinstance(field,dict) for field in fields):raise ConfigError(f'{context}: fields must be mappings.')
    keys=[field.get('key') for field in fields]
    if any(not isinstance(key,str) or not key for key in keys) or len(keys)!=len(set(keys)):raise ConfigError(f'{context}: form fields need unique nonempty keys.')
    graph={key:[] for key in keys}
    for field in fields:
        source=field.get('options_from')
        if source is None:continue
        if field.get('type')!='select' or not isinstance(source,dict) or set(source)-{'operation','inputs','rows','value','label','depends_on','manual','limit'}:raise ConfigError(f'{context}: invalid options_from on select field.')
        if not isinstance(source.get('operation'),str):raise ConfigError(f'{context}: options_from needs an operation.')
        if type(source.get('manual',False)) is not bool or type(source.get('limit',200)) is not int or not 1<=source.get('limit',200)<=1000:raise ConfigError(f'{context}: invalid option loading mode/limit.')
        inputs=source.get('inputs',{})
        if not isinstance(inputs,dict):raise ConfigError(f'{context}: option inputs must be expression mappings.')
        for value in [*inputs.values(),source.get('rows','$'),source.get('value','$'),source.get('label','$')]:expression(value,context)
        parents=source.get('depends_on',[])
        if not isinstance(parents,list) or any(not isinstance(key,str) or key not in keys for key in parents) or len(parents)!=len(set(parents)):raise ConfigError(f'{context}: invalid option dependencies.')
        graph[field['key']]=parents
    def visit(key,trail):
        if key in trail:raise ConfigError(f'{context}: cyclic option dependencies.')
        for parent in graph[key]:visit(parent,trail|{key})
    for key in graph:visit(key,set())


def validate_sources(workflows,views,definitions,context):
    available_reads=reads(views) | {name for name, operation in definitions.items() if operation.get("read_only")}
    manual_reads={feature['operation'] for feature in views.values() if feature.get('manual')}
    sources=[]
    for workflow in workflows:
        for field in workflow.get('fields',[]):
            source=field.get('options_from')
            if not source:continue
            operation=source['operation'];sources.append(operation)
            if operation not in available_reads:raise ConfigError(f'{context}: form options must use declared inventory/detail/related reads.')
            if (definitions.get(operation,{}).get('on_demand') or operation in manual_reads) and not source.get('manual'):raise ConfigError(f'{context}: on-demand option sources require manual loading.')
    return sources
