import base64
import json
import sys
import unittest
from unittest.mock import patch

from backend.adapters.swarm.terminal import SwarmTerminals
from backend.adapters.swarm.terminal_relay import MAX_FRAME, messages
from backend.errors import OperationError
from backend.terminal_sessions import Terminals


class SwarmTerminalTests(unittest.TestCase):
    def setUp(self):
        self.pool = SwarmTerminals()
        self.calls = []
        self.jobs = []
        self.task = {'NodeID': 'worker', 'Status': {'State': 'running', 'ContainerStatus': {'ContainerID': 'c'*64}}}
        self.inputs = {'task_id': 't'*25, 'shell': '/bin/sh', 'user': '', 'rows': 24, 'cols': 80}
        self.target = {'agent_image': 'example@sha256:abc', '_storage': 'one', 'worker_socket': '/worker/docker.sock'}

    def call(self, path, method='GET', body=None):
        self.calls.append((path, method, body))
        if path == '/info': return {'Swarm': {'ControlAvailable': True, 'NodeID': 'manager'}}
        if path.startswith('/tasks/'): return self.task
        if path.startswith('/nodes/'): return {'Status': {'State': 'ready'}, 'Spec': {'Availability': 'active'}}
        if path == '/networks/create': return {'Id': 'private-network'}
        if path == '/services/create':
            self.jobs.append(body)
            return {'ID': 'job'+str(len(self.jobs))}
        return None

    def test_private_pinned_jobs_and_session_scope(self):
        with patch('backend.adapters.swarm.terminal.await_job', return_value='bridge-container'), \
             patch('backend.adapters.swarm.terminal.terminals.run', return_value={'session': 'token'}) as terminal, \
             patch('backend.adapters.swarm.terminal.terminals.await_marker') as ready:
            result = self.pool.run(self.call, self.target, '/manager.sock', 'open', self.inputs)
        self.assertEqual(result['session'], 'token')
        ready.assert_called_once()
        scope, token, marker = ready.call_args.args
        self.assertEqual((scope, token), ('/manager.sock', 'token'))
        self.assertIn(self.jobs[0]['TaskTemplate']['ContainerSpec']['Command'][4].encode(), marker)
        self.assertEqual(len(self.jobs), 2)
        self.assertEqual(self.jobs[0]['TaskTemplate']['Placement']['Constraints'], ['node.id==worker'])
        self.assertEqual(self.jobs[1]['TaskTemplate']['Placement']['Constraints'], ['node.id==manager'])
        worker_mounts = self.jobs[0]['TaskTemplate']['ContainerSpec']['Mounts']
        self.assertEqual(worker_mounts[-1]['Source'], '/worker/docker.sock')
        self.assertFalse(any(m.get('Type')=='bind' for m in self.jobs[1]['TaskTemplate']['ContainerSpec']['Mounts']))
        self.assertFalse(self.jobs[0]['EndpointSpec'].get('Ports'))
        network = next(body for path, _, body in self.calls if path == '/networks/create')
        self.assertFalse(network['Attachable']); self.assertTrue(network['Internal'])
        self.assertIn('encrypted', network['Options'])
        self.assertIn('bridge-container', terminal.call_args.kwargs['command'])
        self.assertNotIn('ssh', terminal.call_args.kwargs['command'])
        with self.assertRaises(OperationError):
            self.pool.run(self.call, {**self.target, '_storage':'other'}, '/manager.sock', 'read', {'session':'token'})
        # Scope record is removed on local terminal expiry/disconnect.
        callback = terminal.call_args.kwargs['on_close']
        callback()
        self.assertNotIn('token', self.pool.sessions)

    def test_direct_container_terminal_pins_the_requested_node(self):
        inputs = {key: value for key, value in self.inputs.items() if key != "task_id"}
        inputs.update(node_id="worker", id="c" * 64)
        with patch("backend.adapters.swarm.terminal.await_job", return_value="bridge"), patch(
            "backend.adapters.swarm.terminal.terminals.run", return_value={"session": "direct"}
        ) as terminal, patch("backend.adapters.swarm.terminal.terminals.await_marker"):
            self.pool.run(self.call, self.target, "/manager.sock", "open", inputs)
        self.assertFalse(any(path.startswith("/tasks/") for path, _, _ in self.calls))
        worker = self.jobs[0]["TaskTemplate"]
        self.assertEqual(worker["Placement"]["Constraints"], ["node.id==worker"])
        self.assertIn(inputs["id"], worker["ContainerSpec"]["Command"])
        terminal.call_args.kwargs["on_close"]()

    def test_stopped_task_and_missing_image_do_not_create_jobs(self):
        self.task['Status']['State'] = 'complete'
        with self.assertRaises(OperationError): self.pool.run(self.call, self.target, '/s', 'open', self.inputs)
        self.assertFalse(self.jobs)
        self.task['Status']['State'] = 'running'
        with self.assertRaisesRegex(OperationError, 'agent_image'):
            self.pool.run(self.call, {}, '/s', 'open', self.inputs)
        self.assertFalse(self.jobs)

    def test_failed_start_cleans_up_and_releases_slot(self):
        with patch('backend.adapters.swarm.terminal.await_job', side_effect=OperationError('image missing',502)):
            with self.assertRaises(OperationError): self.pool.run(self.call, self.target, '/s', 'open', self.inputs)
        self.assertTrue(self.pool.slots.acquire(blocking=False))
        self.pool.slots.release()

    def test_readiness_marker_is_hidden_and_preserves_shell_output(self):
        sessions = Terminals()
        marker = b'\x1b]declarack-ready:test\x07'
        command = [
            sys.executable, '-c',
            f'import os, time; os.write(1, {marker + b"shell prompt"!r}); time.sleep(10)',
        ]
        response = sessions.run('scope', 'open', self.inputs, command=command)
        token = response['session']
        try:
            sessions.await_marker('scope', token, marker, timeout=3)
            result = sessions.run('scope', 'read', {'session': token})
            self.assertEqual(base64.b64decode(result['data']), b'shell prompt')
        finally:
            sessions.run('scope', 'close', {'session': token})

    def test_protocol_supports_large_output_and_split_frames(self):
        data = json.dumps({'data':'x'*90000}).encode()+b'\n'
        frames, remaining = messages(b'', data[:5000])
        self.assertEqual(frames,[])
        frames, remaining = messages(remaining, data[5000:])
        self.assertEqual(len(frames[0]['data']),90000)
        self.assertEqual(remaining,b'')
        with self.assertRaises(ValueError): messages(b'',b'x'*(MAX_FRAME+1))
