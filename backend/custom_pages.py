"""Validated custom pages combining named operations across existing targets."""
from backend.dashboard_core import ConfigError, OperationError, arguments, define_fields, mapping, named, related_operations


def custom_pages(config, targets, operations, features):
    definitions = mapping(config.get('pages', {}), 'pages')
    if len(definitions) > 16:
        raise ConfigError('Configure at most 16 custom pages.')
    pages = []
    for identifier, definition in definitions.items():
        named(identifier, 'pages')
        definition = mapping(definition, identifier)
        if set(definition) - {'title', 'description', 'sources', 'cards', 'panels', 'top_level'}:
            raise ConfigError(f'{identifier}: unsupported page setting.')
        if not isinstance(definition.get('title'), str) or not definition['title'].strip():
            raise ConfigError(f'{identifier}: page needs a title.')
        if not isinstance(definition.get('description', ''), str):
            raise ConfigError(f'{identifier}: description must be text.')
        if type(definition.get('top_level', True)) is not bool:
            raise ConfigError(f'{identifier}: top_level must be boolean.')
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
                reads.update([feature['operation'], feature.get('selector'), feature.get('details', {}).get('operation'), *related_operations(feature)])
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
        cards, panels = definition.get('cards', []), definition.get('panels', [])
        define_fields(cards, identifier + ' cards')
        if not isinstance(panels, list) or len(cards) > 24 or len(panels) > 24 or not (cards or panels):
            raise ConfigError(f'{identifier}: provide cards/panels, at most 24 each.')

        def dependencies(item):
            required = item.get('sources', list(sources))
            if not isinstance(required, list) or not required or any(not isinstance(key, str) or key not in sources for key in required) or len(set(required)) != len(required):
                raise ConfigError(f'{identifier}: unknown or duplicate source dependency.')
            return required

        def destination(item):
            target, feature = item.get('target'), item.get('feature')
            if target is not None or feature is not None:
                if not isinstance(target, str) or target not in targets or not isinstance(feature, str) or feature not in targets[target][0].get('features', []):
                    raise ConfigError(f'{identifier}: link target/feature must be enabled together.')

        output_cards, output_panels = [], []
        for card in cards:
            if set(card) - {'label', 'value', 'caption', 'tone', 'sources', 'target', 'feature'}:
                raise ConfigError(f'{identifier}: unsupported card setting.')
            if any(key in card and not isinstance(card[key], str) for key in ('caption', 'tone')):
                raise ConfigError(f'{identifier}: card expressions must be strings.')
            destination(card)
            output_cards.append({**card, 'sources': dependencies(card)})
        for panel in panels:
            panel = mapping(panel, identifier)
            if set(panel) - {'title', 'rows', 'columns', 'row_id', 'sources', 'target', 'feature', 'limit', 'wide'}:
                raise ConfigError(f'{identifier}: unsupported panel setting.')
            if not isinstance(panel.get('title'), str) or not isinstance(panel.get('rows'), str):
                raise ConfigError(f'{identifier}: panels need title and JSONata rows.')
            define_fields(panel.get('columns'), identifier + ' panel columns')
            if not panel['columns'] or type(panel.get('limit', 8)) is not int or not 1 <= panel.get('limit', 8) <= 100:
                raise ConfigError(f'{identifier}: panels need columns and a limit of 1–100.')
            if type(panel.get('wide', False)) is not bool or ('row_id' in panel and not isinstance(panel['row_id'], str)):
                raise ConfigError(f'{identifier}: invalid panel layout/row ID.')
            destination(panel)
            if panel.get('feature') and not panel.get('row_id'):
                raise ConfigError(f'{identifier}: linked panel needs a row_id.')
            output_panels.append({**panel, 'sources': dependencies(panel), 'limit': panel.get('limit', 8)})
        pages.append({'id': identifier, 'title': definition['title'], 'description': definition.get('description', ''),
                      'sources': normalized, 'cards': output_cards, 'panels': output_panels, 'top_level': definition.get('top_level', True)})
    return pages
