"""Swarm terminal sessions backed by node-pinned relay and manager bridge jobs."""
import json
import secrets
import threading
import time
from urllib.parse import quote

from backend.errors import OperationError
from backend.terminal_sessions import terminals

JOB_LABEL = 'io.declarack.worker-job'
TTL_LABEL = JOB_LABEL + '.expires'


def job_spec(name, image, node, network, command, expires, socket_path=None):
    container = {'Image': image, 'Command': command, 'ReadOnly': True, 'Labels': {JOB_LABEL: '1'},
                 'Env': ['PYTHONDONTWRITEBYTECODE=1'],
                 'Mounts': [{'Type': 'tmpfs', 'Target': '/tmp', 'TmpfsOptions': {'SizeBytes': 8 * 1024 * 1024}}]}
    if socket_path:
        container['Mounts'].append({'Type': 'bind', 'Source': socket_path, 'Target': '/var/run/docker.sock'})
    return {'Name': name, 'Labels': {JOB_LABEL: '1', TTL_LABEL: str(expires)},
            'TaskTemplate': {'ContainerSpec': container,
                'Networks': [{'Target': network}], 'Placement': {'Constraints': ['node.id==' + node]},
                'RestartPolicy': {'Condition': 'none'},
                'LogDriver': {'Name': 'json-file', 'Options': {'max-size': '1m', 'max-file': '1'}}},
            'EndpointSpec': {'Mode': 'dnsrr'},
            'Mode': {'ReplicatedJob': {'MaxConcurrent': 1, 'TotalCompletions': 1}}}


def await_job(call, identifier, timeout=45):
    query = quote(json.dumps({'service': [identifier]}), safe='')
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for task in call('/tasks?filters=' + query):
            status = task.get('Status') or {}
            if status.get('State') == 'running':
                container = (status.get('ContainerStatus') or {}).get('ContainerID')
                if container: return container
            if status.get('State') in ('failed', 'rejected', 'shutdown', 'complete', 'orphaned'):
                raise OperationError('Terminal relay job failed: ' + (status.get('Err') or status.get('Message') or status['State']), 502)
        time.sleep(.25)
    raise OperationError('Terminal relay job did not start. Check the agent image and node availability.', 504)


class SwarmTerminals:
    def __init__(self):
        self.slots = threading.BoundedSemaphore(4)
        self.sessions = {}
        self.lock = threading.Lock()

    def run(self, call, target, socket_path, operation, inputs):
        if operation != 'open':
            with self.lock:
                owner = self.sessions.get(inputs['session'])
            if owner != (socket_path, target.get('_storage')):
                raise OperationError('Terminal session expired or belongs to another target.', 404)
            return terminals.run(socket_path, operation, inputs)
        info = call('/info')
        swarm = info.get('Swarm') or {}
        if not swarm.get('ControlAvailable'):
            raise OperationError('Worker terminals require a Swarm manager.', 409)
        if "task_id" in inputs:
            task = call("/tasks/" + inputs["task_id"])
            status = task.get("Status") or {}
            container_id = (status.get("ContainerStatus") or {}).get("ContainerID")
            node_id = task.get("NodeID")
            if status.get("State") != "running" or not container_id or not node_id:
                raise OperationError("Choose a running task with a container assigned to a node.", 409)
        else:
            container_id = inputs["id"]
            node_id = inputs["node_id"]
        image = target.get('agent_image')
        if not image:
            raise OperationError('Set agent_image to the published Declarack image to enable worker terminals.', 409)
        node_names = {}
        for identifier in {node_id, swarm['NodeID']}:
            node = call('/nodes/' + identifier)
            node_names[identifier] = node.get('Description', {}).get('Hostname') or identifier
            platform = node.get('Description', {}).get('Platform', {}).get('OS')
            if platform and platform != 'linux':
                raise OperationError('Worker terminals require Linux nodes.', 409)
            if node.get('Status', {}).get('State') != 'ready' or node.get('Spec', {}).get('Availability') != 'active':
                raise OperationError('Both the target node and connected manager must be ready and active.', 409)
        if not self.slots.acquire(blocking=False):
            raise OperationError('All Swarm terminal slots are busy.', 429)
        token = secrets.token_hex(24)
        prefix = 'declarack-terminal-' + secrets.token_hex(6)
        network = None
        jobs = []
        session_token = None
        expires = int(time.time()) + 960

        def cleanup():
            with self.lock:
                if session_token: self.sessions.pop(session_token, None)
            self.slots.release()
            def remove():
                for job in jobs:
                    try: call('/services/' + job, 'DELETE')
                    except Exception: pass
                if network:
                    for _ in range(40):
                        try:
                            call('/networks/' + network, 'DELETE'); break
                        except Exception: time.sleep(.5)
            threading.Thread(target=remove, daemon=True).start()
        try:
            network = call('/networks/create', 'POST', {'Name': prefix, 'Driver': 'overlay', 'Internal': True,
                'Attachable': False, 'Options': {'encrypted': ''},
                'Labels': {JOB_LABEL: '1', TTL_LABEL: str(expires)}})['Id']
            relay_name = prefix + '-relay'
            commands = ['python', '-m', 'backend.adapters.swarm.terminal_relay']
            worker = job_spec(relay_name, image, node_id, network,
                [*commands, 'server', token, container_id, inputs['shell'], inputs.get('user', ''),
                 str(inputs['rows']), str(inputs['cols'])], expires, target.get('worker_socket', '/var/run/docker.sock'))
            worker_id = call('/services/create', 'POST', worker)['ID']; jobs.append(worker_id)
            await_job(call, worker_id)
            bridge = job_spec(prefix + '-bridge', image, swarm['NodeID'], network, [*commands, 'bridge'], expires)
            bridge_id = call('/services/create', 'POST', bridge)['ID']; jobs.append(bridge_id)
            bridge_container = await_job(call, bridge_id)
            command = ['docker', '--host', 'unix://' + socket_path, 'exec', '-it', bridge_container,
                       *commands, 'client', relay_name, token]
            result = terminals.run(socket_path, 'open', inputs, command=command, on_close=cleanup)
            session_token = result['session']
            with self.lock: self.sessions[session_token] = (socket_path, target.get('_storage'))
            marker = b'\x1b]declarack-ready:' + token.encode() + b'\x07'
            terminals.await_marker(socket_path, session_token, marker)
            return {**result, 'context': node_names[node_id] + ' / ' + container_id[:12]}
        except Exception:
            if session_token:
                try:
                    terminals.run(socket_path, 'close', {'session': session_token})
                except OperationError:
                    pass  # The terminal reaper already closed the session.
            else:
                cleanup()
            raise


sessions = SwarmTerminals()
