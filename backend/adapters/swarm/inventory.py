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
             'image': task.get('Spec', {}).get('ContainerSpec', {}).get('Image')}
            for task in tasks]


def service_containers(call, identifier):
    query = quote(json.dumps({'service': [identifier]}), safe='')
    tasks = [task for task in call('/tasks?filters=' + query) if task.get('ServiceID') == identifier]
    return {'items': task_rows(tasks, call('/nodes'))}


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
            from backend.dashboard_core import OperationError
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
