"""Session-scoped terminal transport over a private Swarm overlay, never SSH."""
import base64
import codecs
import hmac
import json
import os
import select
import signal
import socket
import struct
import sys
import termios
import threading
import time
import tty

MAX_FRAME = 131072
PORT = 8765


def send(connection, value):
    connection.sendall(json.dumps(value, separators=(',', ':')).encode() + b'\n')


def messages(buffer, chunk):
    buffer += chunk
    if len(buffer) > MAX_FRAME and b'\n' not in buffer:
        raise ValueError('Relay frame exceeds limit.')
    frames = []
    while b'\n' in buffer:
        line, buffer = buffer.split(b'\n', 1)
        if len(line) > MAX_FRAME:
            raise ValueError('Relay frame exceeds limit.')
        frames.append(json.loads(line))
    return frames, buffer


def server(token, identifier, shell, user, rows, cols):
    from backend.adapters.docker.client import DockerClient
    from backend.adapters.docker.context import DockerContext
    from backend.adapters.docker.terminal import exec_command
    from backend.compatibility import is_worker
    from backend.terminal_sessions import terminals
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('0.0.0.0', PORT)); listener.listen(4); listener.settimeout(1)
        deadline = time.monotonic() + 900
        # Bad handshakes do not consume the one legitimate terminal connection.
        while time.monotonic() < deadline:
            try:
                connection, _ = listener.accept()
            except socket.timeout:
                continue
            session = None
            with connection:
                connection.settimeout(5)
                try:
                    handshake = bytearray()
                    while not handshake.endswith(b'\n') and len(handshake) < 256:
                        chunk = connection.recv(1)
                        if not chunk: break
                        handshake.extend(chunk)
                    if not hmac.compare_digest(bytes(handshake).strip(), token.encode()):
                        continue
                    client = DockerClient(DockerContext())
                    container = client.request(f'/containers/{identifier}/json', socket_path='/var/run/docker.sock')
                    if is_worker(container.get('Config', {}).get('Labels')):
                        raise ValueError('Declarack helper containers cannot be opened.')
                    session = terminals.run('/var/run/docker.sock', 'open', {
                        'id': identifier, 'shell': shell, 'user': user, 'rows': rows, 'cols': cols}, command=exec_command('/var/run/docker.sock', {'id': identifier, 'shell': shell, 'user': user}))['session']
                    send(connection, {'ready': True})
                    buffer = b''
                    while time.monotonic() < deadline:
                        if select.select([connection], [], [], .05)[0]:
                            chunk = connection.recv(8192)
                            if not chunk: break
                            frames, buffer = messages(buffer, chunk)
                            for frame in frames:
                                operation = frame.get('operation')
                                if operation == 'close': return
                                if operation == 'write':
                                    data = frame.get('data')
                                    if not isinstance(data, str) or len(data.encode()) > 8192:
                                        raise ValueError('Invalid terminal input.')
                                    terminals.run('/var/run/docker.sock', 'write', {'session': session, 'data': data})
                                elif operation == 'resize':
                                    if any(type(frame.get(key)) is not int for key in ('rows', 'cols')) or not 5 <= frame['rows'] <= 100 or not 20 <= frame['cols'] <= 300:
                                        raise ValueError('Invalid terminal dimensions.')
                                    terminals.run('/var/run/docker.sock', 'resize', {'session': session, 'rows': frame['rows'], 'cols': frame['cols']})
                                else:
                                    raise ValueError('Unknown relay operation.')
                        output = terminals.run('/var/run/docker.sock', 'read', {'session': session})
                        if output['data'] or output['closed']: send(connection, output)
                        if output['closed']: return
                except Exception as error:
                    try: send(connection, {'error': str(error), 'closed': True})
                    except OSError: pass
                finally:
                    if session:
                        try: terminals.run('/var/run/docker.sock', 'close', {'session': session})
                        except Exception: pass
            if session: return


def client(host, token):
    started = time.monotonic()
    while True:
        try:
            connection = socket.create_connection((host, PORT), timeout=3)
            break
        except OSError:
            if time.monotonic() - started >= 20:
                raise
            time.sleep(.25)
    connection.settimeout(5)
    connection.sendall(token.encode() + b'\n')
    resize = threading.Event(); resize.set()
    signal.signal(signal.SIGWINCH, lambda *_: resize.set())
    original = termios.tcgetattr(0)
    tty.setraw(0, termios.TCSANOW)
    buffer = b''
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    deadline = time.monotonic() + 900
    try:
        while time.monotonic() < deadline:
            if resize.is_set():
                resize.clear()
                rows, cols, _, _ = struct.unpack('HHHH', __import__('fcntl').ioctl(0, termios.TIOCGWINSZ, b'\0' * 8))
                send(connection, {'operation': 'resize', 'rows': min(100, max(5, rows)), 'cols': min(300, max(20, cols))})
            readable, _, _ = select.select([0, connection], [], [], .2)
            if 0 in readable:
                data = os.read(0, 4096)
                if not data: break
                send(connection, {'operation': 'write', 'data': decoder.decode(data)})
            if connection in readable:
                chunk = connection.recv(8192)
                if not chunk: break
                frames, buffer = messages(buffer, chunk)
                for frame in frames:
                    if frame.get('ready'):
                        os.write(1, b'\x1b]declarack-ready:' + token.encode() + b'\x07')
                    if frame.get('data'): os.write(1, base64.b64decode(frame['data']))
                    if frame.get('error'): os.write(2, ('\r\n' + frame['error'] + '\r\n').encode())
                    if frame.get('closed'): return
    finally:
        try: send(connection, {'operation': 'close'})
        except OSError: pass
        connection.close(); termios.tcsetattr(0, termios.TCSADRAIN, original)


if __name__ == '__main__':
    mode, *args = sys.argv[1:]
    if mode == 'server': server(args[0], args[1], args[2], args[3], int(args[4]), int(args[5]))
    elif mode == 'client': client(args[0], args[1])
    elif mode == 'bridge': time.sleep(900)
    else: raise SystemExit('Unknown terminal relay mode.')
