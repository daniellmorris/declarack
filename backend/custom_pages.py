"""Validated custom pages combining named operations across existing targets."""
import math

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments
from backend.view_schema import define_fields, related_operations


def custom_pages(config, targets, operations, features):
    definitions = mapping(config.get('pages', {}), 'pages')
    if len(definitions) > 16:
        raise ConfigError('Configure at most 16 custom pages.')
    pages = []
    for identifier, definition in definitions.items():
        named(identifier, 'pages')
        definition = mapping(definition, identifier)
        if set(definition) - {'title', 'description', 'sources', 'cards', 'panels', 'charts', 'refresh_interval'}:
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
        from backend.view_schema import expression, table_settings
        table_settings(definition,identifier)
        cards, panels, charts = definition.get('cards', []), definition.get('panels', []), definition.get('charts', [])
        define_fields(cards, identifier + ' cards')
        if not isinstance(panels, list) or len(cards) > 24 or len(panels) > 24 or not (cards or panels or charts):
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
            table_settings(panel,identifier)
            if set(panel) - {'title', 'rows', 'columns', 'row_id', 'sources', 'target', 'feature', 'limit', 'wide','filters'}:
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
        if not isinstance(charts,list) or len(charts)>24:raise ConfigError(f'{identifier}: configure at most 24 charts.')
        output_charts=[]
        for chart in charts:
            chart=mapping(chart,identifier)
            if set(chart)-{'title','type','rows','x','series','sources','limit','wide','min','max','unit'}:raise ConfigError(f'{identifier}: unsupported chart setting.')
            if not isinstance(chart.get('title'),str) or chart.get('type') not in ('bar','line','area','stacked_bar','donut','gauge','progress','sparkline'):raise ConfigError(f'{identifier}: charts need title and a supported chart type.')
            for key in ('rows','x'):expression(chart.get(key),identifier)
            series=chart.get('series')
            if not isinstance(series,list) or not 1<=len(series)<=8:raise ConfigError(f'{identifier}: charts need 1–8 series.')
            for item in series:
                item=mapping(item,identifier)
                if set(item)-{'label','value'} or not isinstance(item.get('label'),str):raise ConfigError(f'{identifier}: invalid chart series.')
                expression(item.get('value'),identifier)
            if chart['type'] in ('donut','gauge','progress','sparkline') and len(series)!=1:raise ConfigError(f'{identifier}: this chart type needs exactly one series.')
            if not isinstance(chart.get('unit',''),str) or len(chart.get('unit',''))>32:raise ConfigError(f'{identifier}: chart unit must be text up to 32 characters.')
            for bound in ('min','max'):
                value=chart.get(bound)
                if bound in chart and (chart['type'] not in ('gauge','progress') or type(value) not in (int,float) or not math.isfinite(value)):raise ConfigError(f'{identifier}: finite min/max bounds apply only to gauge/progress.')
            if chart['type'] in ('gauge','progress') and chart.get('max',100)<=chart.get('min',0):raise ConfigError(f'{identifier}: chart max must exceed min.')
            if type(chart.get('limit',100)) is not int or not 1<=chart.get('limit',100)<=200:raise ConfigError(f'{identifier}: chart limit must be 1–200.')
            if type(chart.get('wide',False)) is not bool:raise ConfigError(f'{identifier}: chart wide must be boolean.')
            output_charts.append({**chart,'sources':dependencies(chart),'limit':chart.get('limit',100)})
        pages.append({'id': identifier, 'title': definition['title'], 'description': definition.get('description', ''),
                      'sources': normalized, 'cards': output_cards, 'panels': output_panels, 'charts':output_charts, 'refresh_interval':definition.get('refresh_interval',0)})
    return pages
