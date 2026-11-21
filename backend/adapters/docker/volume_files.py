from backend.adapters.docker.identifiers import VOLUME_NAME, constrained
"""Short-lived read-only helper containers, or manager-scheduled node jobs."""
from functools import partial
import json
import time
from urllib.parse import quote

from backend.dashboard_core import ConfigError, OperationError
from backend.ssh_transport import docker_socket


def register(registry, services):
    def validate(binding, schema):
        if binding.get('operation') not in ('list', 'read') or not constrained(schema.get('name', {}), VOLUME_NAME):
            raise ConfigError('Volume browsing requires a list/read operation and volume name.')

    def execute(target, binding, inputs):
        if services.get('demo_mode'):
            raise OperationError('Volume file browsing requires a live Docker target.', 409)
        socket = docker_socket(target)
        call = partial(services['docker_request'], socket_path=socket)
        # Inspect first: never let Docker create a volume as a side effect of browsing.
        command = ['python', '-m', 'backend.file_tree', '/volume', binding['operation'], inputs.get('path', ''), str(inputs.get('offset', 0))]
        if target.get('swarm'):
            # Local volumes must be inspected on the worker, not on the manager.
            services['swarm_exec'](call, target, inputs['node_id'],
                {'mount_profile': 'docker_socket', 'output': 'agent_json', 'write': False},
                ['python', '-m', 'backend.adapters.docker.node_agent', 'volume-inspect', inputs['name']])
            job = {'mount_profile': 'volume_readonly', 'volume_name': inputs['name'], 'output': 'agent_json', 'write': False}
            return services['swarm_exec'](call, target, inputs['node_id'], job, command)
        call('/volumes/' + quote(inputs['name'], safe=''))
        image = target.get('agent_image') or services.get('agent_image')
        if not image: raise OperationError('Set agent_image on this Docker target (the Declarack image) to browse volumes.', 409)
        created = call('/containers/create', 'POST', {'Image': image, 'Cmd': command,
            'HostConfig': {'ReadonlyRootfs': True, 'NetworkMode': 'none', 'CapDrop': ['ALL'],
                           'SecurityOpt': ['no-new-privileges'], 'Mounts': [{'Type': 'volume', 'Source': inputs['name'], 'Target': '/volume', 'ReadOnly': True, 'VolumeOptions': {'NoCopy': True}}]},
            'Labels': {'io.declarack.volume-browser': '1'}})
        identifier = created['Id']
        try:
            call('/containers/'+identifier+'/start', 'POST')
            deadline = time.monotonic()+20
            while time.monotonic() < deadline:
                if not call('/containers/'+identifier+'/json')['State']['Running']: break
                time.sleep(.1)
            else: raise OperationError('Volume browser helper timed out.', 504)
            raw = call('/containers/'+identifier+'/logs?stdout=true&stderr=false', binary=True)
            text = services['docker_log_text'](raw)
            line = next((line for line in text.splitlines() if line.startswith('declarack-result:')), None)
            if line is None: raise OperationError('Volume browser helper returned no result.', 502)
            result = json.loads(line.split(':',1)[1])
            if 'error' in result: raise OperationError(result['error'], result.get('status', 502))
            return result['result']
        finally:
            call('/containers/'+identifier+'?force=true', 'DELETE')

    registry.executor('docker.volume_files', 'docker_socket', validate, execute)
