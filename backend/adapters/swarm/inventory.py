"""Manager-side associations; worker container identities come from Swarm tasks."""
import json
from urllib.parse import quote

STACK_LABEL = 'com.docker.stack.namespace'


def task_rows(tasks, nodes, services=None):
    names = {node['ID']: node.get('Description', {}).get('Hostname', node['ID']) for node in nodes}
    service_names = {service['ID']: service['Spec']['Name'] for service in services or []}
    return [{'task_id': task['ID'], 'service_id': task.get('ServiceID'),
             'service': service_names.get(task.get('ServiceID'), task.get('ServiceID')),
             'container_id': (task.get('Status', {}).get('ContainerStatus') or {}).get('ContainerID'),
             'node_id': task.get('NodeID'), 'node': names.get(task.get('NodeID'), task.get('NodeID') or 'Unassigned'),
             'slot': task.get('Slot'), 'state': task.get('Status', {}).get('State'),
             'desired': task.get('DesiredState'), 'error': task.get('Status', {}).get('Err'),
             'updated': task.get('Status', {}).get('Timestamp'),
             'image': task.get('Spec', {}).get('ContainerSpec', {}).get('Image')}
            for task in tasks]


def service_containers(call, identifier):
    query = quote(json.dumps({'service': [identifier]}), safe='')
    tasks = [task for task in call('/tasks?filters=' + query) if task.get('ServiceID') == identifier]
    rows = task_rows(tasks, call('/nodes'))
    return {'items': sorted(rows, key=lambda row: row['updated'] or '', reverse=True)}


def stack_resources(call, name):
    services = [service for service in call('/services?status=true')
                if (service['Spec'].get('Labels') or {}).get(STACK_LABEL) == name]
    identifiers = {service['ID'] for service in services}
    errors = []
    def read(path):
        try:
            return call(path)
        except Exception as error:
            # Preserve other resource groups when a manager request fails.
            from backend.errors import OperationError
            if not isinstance(error, (OperationError, OSError)) and not hasattr(error, 'status'):
                raise
            errors.append({'resource': path.strip('/'), 'error': str(error)})
            return []
    tasks = [task for task in read('/tasks') if task.get('ServiceID') in identifiers]
    nodes = read('/nodes')
    references = {'networks': set(), 'configs': set(), 'secrets': set()}
    volumes = {}
    for service in services:
        spec = service['Spec']; template = spec.get('TaskTemplate', {}); container = template.get('ContainerSpec', {})
        references['networks'].update(item.get('Target') for item in (template.get('Networks') or []) + (spec.get('Networks') or []))
        references['networks'].update(item.get('NetworkID') for item in (service.get('Endpoint') or {}).get('VirtualIPs') or [])
        for kind, key in [('configs', 'ConfigID'), ('secrets', 'SecretID')]:
            references[kind].update(item.get(key) for item in container.get(kind.capitalize()) or [])
        for mount in container.get('Mounts') or []:
            if mount.get('Type') == 'volume':
                source = mount.get('Source')
                key = source or '(anonymous)'
                volume = volumes.setdefault(key, {'name': key, 'services': [], 'scope': 'Declared reference; not node inventory'})
                if spec['Name'] not in volume['services']: volume['services'].append(spec['Name'])
    result = {'services': services, 'tasks': task_rows(tasks, nodes, services), 'volumes': list(volumes.values()), 'errors': errors}
    for kind in references:
        entries = []
        for item in read('/' + kind):
            spec = item.get('Spec') or item
            identifier = item.get('Id') or item.get('ID')
            resource_name = spec.get('Name')
            owned = (spec.get('Labels') or {}).get(STACK_LABEL) == name
            if owned or identifier in references[kind] or resource_name in references[kind]:
                entries.append({'id': identifier, 'name': resource_name, 'ownership': 'Stack-owned' if owned else 'External reference',
                                'driver': item.get('Driver'), 'scope': item.get('Scope')})
        result[kind] = entries
    return result


def task_inventory(call, identifier=None):
    """Join task attempts with manager-known service and node context in batches."""
    from backend.api_support import ApiError
    from backend.compatibility import is_worker
    from backend.errors import OperationError

    tasks = [call('/tasks/' + identifier)] if identifier else call('/tasks')
    warnings = []
    unavailable = set()

    def lookup(path):
        try:
            return call(path)
        except (ApiError, OperationError, OSError) as error:
            unavailable.add(path)
            warnings.append('Could not resolve ' + path.strip('/') + ': ' + str(error))
            return []

    services = {s['ID']: s for s in lookup('/services?status=true')}
    nodes = {n['ID']: n for n in lookup('/nodes')}
    result = []
    for task in tasks:
        service = services.get(task.get('ServiceID'), {})
        spec = service.get('Spec', {})
        container = task.get('Spec', {}).get('ContainerSpec', {})
        if not identifier and (is_worker(spec.get('Labels')) or is_worker(container.get('Labels'))):
            continue
        service_id, node_id = task.get('ServiceID'), task.get('NodeID')
        service_name = spec.get('Name') or (('Unresolved service · ' if '/services?status=true' in unavailable else 'Removed service · ') + service_id[:12] if service_id else 'Unknown service')
        node_name = nodes.get(node_id, {}).get('Description', {}).get('Hostname') or (('Unresolved node · ' if '/nodes' in unavailable else 'Removed node · ') + node_id[:12] if node_id else 'Unassigned')
        slot = str(task['Slot']) if task.get('Slot') else node_name
        result.append({**task, 'ServiceName': service_name, 'NodeName': node_name,
                       'TaskName': service_name + ' · ' + slot + ' · ' + task['ID'][:8],
                       'Image': container.get('Image') or spec.get('TaskTemplate', {}).get('ContainerSpec', {}).get('Image'),
                       'ContextWarnings': warnings})
    return result[0] if identifier else result
