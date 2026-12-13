"""Capture public UI illustrations against disposable synthetic fixtures only."""
import argparse
import importlib.util
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.configuration_loader import merge_config
from backend.configuration_types import load_yaml


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', help='Comma-separated scene IDs (dependencies still run).')
    parser.add_argument('--check', action='store_true', help='Validate screenshot coverage without launching browsers.')
    args = parser.parse_args()
    if args.check:
        subprocess.run(['node', 'tools/screenshots/capture.mjs', '--check'], cwd=ROOT, check=True)
        return
    if not (ROOT/'frontend/dist/index.html').exists() or not (ROOT/'frontend/dist-demo/index.html').exists():
        parser.error('Build production and browser-demo frontends first; see the screenshot guide.')
    spec = importlib.util.spec_from_file_location('training_api', ROOT/'examples/tutorial-api/server.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    apis = [module.create_server(port=0, label=label) for label in ('Training', 'Staging')]
    flags = {'training_failed': False, 'staging_failed': False}
    for index, api in enumerate(apis):
        original = api.RequestHandlerClass
        def handler(base, index):
            class Synthetic(base):
                def log_message(self, *args):
                    pass
                def get(self, head=False):
                    if index == 1 and flags['staging_failed']:
                        return self.send_json(503, {'error': 'Synthetic Staging outage'}, head)
                    if self.path == '/health' and flags['training_failed']:
                        return self.send_json(200, {'status': 'failed'}, head)
                    if self.path.endswith('/metrics'):
                        return self.send_json(200, {'cpu': 12.4, 'memory': 134217728, 'requests': 15240}, head)
                    return super().get(head)
            return Synthetic
        api.RequestHandlerClass = handler(original, index)
        threading.Thread(target=api.serve_forever, daemon=True).start()
    token = secrets.token_urlsafe(24)
    class Control(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            if self.headers.get('Authorization') != 'Bearer '+token:
                self.send_error(403)
                return
            value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if set(value)-set(flags) or any(type(v) is not bool for v in value.values()):
                self.send_error(400)
                return
            flags.update(value)
            self.send_response(204)
            self.end_headers()
    control = ThreadingHTTPServer(('127.0.0.1', 0), Control)
    threading.Thread(target=control.serve_forever, daemon=True).start()
    processes = []
    try:
        with tempfile.TemporaryDirectory(prefix='declarack-screenshots-') as temporary:
            work = Path(temporary)
            folder = work/'config'
            folder.mkdir()
            config = load_yaml(ROOT/'examples/tutorial-api/declarack.yaml')
            config = merge_config(config, load_yaml(ROOT/'examples/tutorial-api/selectors.yaml'))
            config['targets']['training']['base_url'] = f'http://127.0.0.1:{apis[0].server_port}'
            config['operations']['tutorial.metrics'] = {'bindings': {'http': {'executor': 'http.request', 'path': '/apps/{id}/metrics', 'inputs': {'id': {'type': 'string'}}}}}
            config['views']['tutorial.apps']['actions'].append({'label': 'Metrics', 'operation': 'tutorial.metrics', 'row': {'id': 'id'}, 'output': '$', 'presentation': {'placement': 'row', 'viewer': 'structured'}})
            config['credentials'] = {'example_ssh': {'type': 'ssh', 'label': 'Example SSH profile', 'username': 'demo', 'private_key': {'file': '/run/secrets/example-ssh-key'}, 'known_hosts': {'file': '/run/secrets/example-known-hosts'}}}
            (folder/'00-api.yaml').write_text(yaml.safe_dump(config, sort_keys=False))
            dashboard = load_yaml(ROOT/'examples/tutorial-api/dashboard.yaml')
            dashboard['targets']['training'] = {'label': config['targets']['training']['label']}
            dashboard['targets']['staging']['base_url'] = f'http://127.0.0.1:{apis[1].server_port}'
            dashboard['environments']['root'] = {'label': 'Home', 'pages': ['tutorial-overview']}
            (folder/'10-dashboard.yaml').write_text(yaml.safe_dump(dashboard, sort_keys=False))
            checks = load_yaml(ROOT/'examples/tutorial-api/checks.yaml')
            # Manual captures must not race the background scheduler.
            checks['checks']['tutorial-readiness']['every'] = '1h'
            (folder/'20-checks.yaml').write_text(yaml.safe_dump(checks, sort_keys=False))
            backend_port, demo_port = port(), port()
            index = (ROOT/'frontend/dist-demo/index.html').read_text()
            match = re.search(r'src="([^"]*)assets/index-', index)
            if not match or not match[1].startswith('/') or '..' in match[1]:
                raise RuntimeError('The demo build must use local root/subpath assets.')
            prefix = match[1].rstrip('/')
            static = ROOT/'frontend/dist-demo'
            if prefix:
                static = work/'static'
                mount = static/prefix.lstrip('/')
                mount.parent.mkdir(parents=True)
                mount.symlink_to(ROOT/'frontend/dist-demo', target_is_directory=True)
            password = secrets.token_urlsafe(24)
            environment = {k: v for k, v in os.environ.items() if not k.startswith(('DECLARACK_', 'SWARMDECK_'))}
            environment.update(DECLARACK_CONFIG=str(folder), DECLARACK_DATA=str(work/'data'), DECLARACK_CONFIG_EDIT='1', DECLARACK_PASSWORD=password, HOST='127.0.0.1', PORT=str(backend_port))
            with (work/'backend.log').open('w') as logs:
                processes.append(subprocess.Popen([sys.executable, '-m', 'backend.server'], cwd=ROOT, env=environment, stdout=logs, stderr=logs))
                processes.append(subprocess.Popen([sys.executable, '-m', 'http.server', str(demo_port), '--bind', '127.0.0.1', '--directory', str(static)], stdout=logs, stderr=logs))
                base = f'http://127.0.0.1:{backend_port}'
                for _ in range(100):
                    try:
                        with urlopen(base+'/api/v1/auth/session', timeout=1):
                            break
                    except OSError:
                        if processes[0].poll() is not None:
                            raise RuntimeError((work/'backend.log').read_text())
                        time.sleep(.1)
                else:
                    raise RuntimeError('Disposable controller failed to start.')
                runtime = {'base': base, 'demo': f'http://127.0.0.1:{demo_port}{prefix}', 'control': f'http://127.0.0.1:{control.server_port}', 'token': token, 'password': password, 'training': config['targets']['training']['base_url']}
                runtime_path = work/'runtime.json'
                runtime_path.write_text(json.dumps(runtime))
                runtime_path.chmod(0o600)
                command = ['node', 'tools/screenshots/capture.mjs', str(runtime_path)]
                if args.only:
                    command += ['--only', args.only]
                subprocess.run(command, cwd=ROOT, check=True)
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for api in [*apis, control]:
            api.shutdown()
            api.server_close()


if __name__ == '__main__':
    main()
