"""Bounded PTY sessions; adapters supply commands and immutable ownership scopes."""
import base64
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios
import threading
import time
from uuid import uuid4

from backend.errors import OperationError


class Terminals:
    def __init__(self, limit=8, idle=300):
        self.limit, self.idle = limit, idle
        self.sessions = {}
        self.lock = threading.RLock()
        threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self):
        while True:
            time.sleep(15)
            with self.lock:
                for token, session in list(self.sessions.items()):
                    if time.monotonic() - session['touched'] > self.idle:
                        self._close(token)

    def _close(self, token):
        session = self.sessions.pop(token, None)
        if session:
            os.close(session['fd'])
            process = session['process']
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if session.get('on_close'):
                session['on_close']()

    @staticmethod
    def drain(fd):
        output = bytearray()
        try:
            while len(output) < 65536 and select.select([fd], [], [], 0)[0]:
                chunk = os.read(fd, min(8192, 65536 - len(output)))
                if not chunk:
                    break
                output.extend(chunk)
        except OSError:
            pass  # PTYs report EIO after the command exits.
        return output

    def await_marker(self, scope, token, marker, timeout=25):
        deadline = time.monotonic() + timeout
        output = bytearray()
        while time.monotonic() < deadline:
            with self.lock:
                session = self.sessions.get(token)
                if not session or session['scope'] != scope:
                    break
                output.extend(self.drain(session['fd']))
                if marker in output:
                    session['pending'] = bytes(output).replace(marker, b'', 1)
                    return
                if session['process'].poll() is not None or len(output) >= 65536:
                    break
            time.sleep(.05)
        raise OperationError('The worker shell did not become ready. Check the selected task, then reconnect.', 502)

    def run(self, scope, operation, values, *, command=None, on_close=None):
        with self.lock:
            if operation == 'open':
                if len(self.sessions) >= self.limit:
                    raise OperationError('All terminal slots are busy. Close an existing terminal.', 429)
                if not isinstance(command, (list, tuple)) or not command or any(not isinstance(value, str) or '\0' in value for value in command):
                    raise OperationError('The adapter must provide a terminal command.')
                master, slave = pty.openpty()
                try:
                    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack('HHHH', values['rows'], values['cols'], 0, 0))
                    process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
                except OSError as exc:
                    os.close(master)
                    raise OperationError('Could not start the configured terminal command.', 502) from exc
                finally:
                    os.close(slave)
                os.set_blocking(master, False)
                token = uuid4().hex
                self.sessions[token] = {'fd': master, 'process': process, 'scope': scope, 'touched': time.monotonic(), 'on_close': on_close}
                return {'session': token}
            token = values['session']
            session = self.sessions.get(token)
            if not session or session['scope'] != scope:
                raise OperationError('Terminal session expired or is unavailable.', 404)
            if operation in ('write', 'resize'):
                session['touched'] = time.monotonic()
            if operation == 'close':
                self._close(token)
                return {'closed': True}
            fd = session['fd']
            if operation == 'resize':
                fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', values['rows'], values['cols'], 0, 0))
                session['process'].send_signal(signal.SIGWINCH)
                return {'ok': True}
            if operation == 'write':
                payload = values['data'].encode()
                if len(payload) > 8192:
                    raise OperationError('Terminal input exceeds 8 KiB.')
                try:
                    count = os.write(fd, payload)
                except OSError as exc:
                    raise OperationError('Terminal closed or input buffer is busy.', 409) from exc
                if count != len(payload):
                    raise OperationError('Terminal input buffer is full; some input was not sent.', 409)
                return {'ok': True}
            pending = session.pop('pending', b'')
            output = pending + self.drain(fd)
            if len(output) > 65536:
                output, session['pending'] = output[:65536], output[65536:]
            closed = session['process'].poll() is not None and len(output) < 65536
            result = {'data': base64.b64encode(output).decode(), 'closed': closed}
            if closed:
                self._close(token)
            return result


terminals = Terminals()
