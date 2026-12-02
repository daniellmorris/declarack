"""Validated custom pages combining named operations across existing targets."""
from backend.configuration_types import mapping, named
from backend.dashboard_blocks import blocks, page_layout
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments
from backend.view_schema import related_operations


def custom_pages(config, targets, operations, features):
    definitions = mapping(config.get('pages', {}), 'pages')
    if len(definitions) > 16:
        raise ConfigError('Configure at most 16 custom pages.')
    pages = []
    for identifier, definition in definitions.items():
        named(identifier, 'pages')
        definition = mapping(definition, identifier)
        if set(definition) - {'title', 'description', 'sources', 'blocks', 'layout', 'refresh_interval'}:
            raise ConfigError(f'{identifier}: unsupported page setting.')
        if not isinstance(definition.get('title'), str) or not definition['title'].strip():
            raise ConfigError(f'{identifier}: page needs a title.')
        if not isinstance(definition.get('description', ''), str):
            raise ConfigError(f'{identifier}: description must be text.')
        sources = mapping(definition.get('sources'), identifier + ' sources')
        if not 1 <= len(sources) <= 24:
            raise ConfigError(f'{identifier}: provide 1–24 sources.')
        normalized = {}
        for key, source in sources.items():
            named(key, identifier)
            source = mapping(source, identifier)
            if set(source) - {'target', 'operation', 'inputs', 'manual', 'label'}:
                raise ConfigError(f'{identifier}: unsupported source setting.')
            target, operation = source.get('target'), source.get('operation')
            if not isinstance(target, str) or target not in targets:
                raise ConfigError(f'{identifier}: unknown source target {target!r}.')
            allowed = targets[target][3]
            if not isinstance(operation, str) or operation not in allowed:
                raise ConfigError(f'{identifier}: source operation must already be enabled on {target}.')
            reads, manual_reads = set(), set()
            for feature_id in targets[target][0].get('features', []):
                feature = features[feature_id]
                if feature.get('manual'):
                    manual_reads.add(feature['operation'])
                reads.update([feature['operation'], feature.get('selector', {}).get('operation'), feature.get('details', {}).get('operation'), *related_operations(feature)])
            if operation not in reads:
                raise ConfigError(f'{identifier}: page sources must use enabled inventory/detail/related reads, not actions.')
            if type(source.get('manual', False)) is not bool or not isinstance(source.get('label', key), str):
                raise ConfigError(f'{identifier}: invalid source label/manual setting.')
            try:
                inputs = arguments(allowed[operation].get('inputs', {}), source.get('inputs', {}))
            except OperationError as error:
                raise ConfigError(f'{identifier}: invalid source inputs: {error}') from error
            normalized[key] = {**source, 'inputs': inputs,
                               'manual': bool(source.get('manual') or operations[operation].get('on_demand') or operation in manual_reads)}
        from backend.view_schema import table_settings
        table_settings(definition, identifier)
        layout = page_layout(definition.get('layout', {}), identifier)
        output = blocks(definition.get('blocks'), layout, normalized, targets, identifier)
        pages.append({'id': identifier, 'title': definition['title'], 'description': definition.get('description', ''),
                      'sources': normalized, 'layout': layout, 'blocks': output,
                      'refresh_interval': definition.get('refresh_interval', 0)})
    return pages
