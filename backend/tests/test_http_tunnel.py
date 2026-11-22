import json
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import UnixStreamServer
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import Mock, patch

from backend import server
from backend.adapter_registry import discover
from backend.adapters.http.adapter import UnixHTTPSConnection, execute, prepare
from backend.configuration_types import load_yaml
from backend.credentials import Credentials
from backend.dashboard_core import Dashboard
from backend.errors import ConfigError
from backend.ssh_transport import TCPTunnelSpec


class HTTPTunnels(unittest.TestCase):
    def setUp(self):
        self.temporary=TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        # /tmp avoids macOS's long TemporaryDirectory paths exceeding sockaddr_un.
        self.directory=Path(self.temporary.name)
        self.credential=self.directory/'identity';self.credential.touch()
        self.catalog=Credentials({'ssh':{'type':'ssh','username':'admin','private_key':{'file':str(self.credential)},'known_hosts':{'file':str(self.credential)}}})
        self.settings={'host':'bastion.example.com','credential':'ssh','_credentials':self.catalog,'remote_host':'grafana','remote_port':3000}


    def test_command_forwards_private_unix_socket_to_fixed_tcp_destination(self):
        spec=TCPTunnelSpec.from_settings(self.settings,remote_host='unused',remote_port=80)
        command=spec.command('/tmp/private.sock')
        self.assertIn('/tmp/private.sock:grafana:3000',command)
        self.assertIn('StrictHostKeyChecking=yes',command)
        self.assertEqual(command[-2:],['--','bastion.example.com'])
        for key,value in [('remote_host','-oProxyCommand=bad'),('remote_port',0),('remote_port','3000')]:
            with self.subTest(key=key),self.assertRaises(ConfigError):
                TCPTunnelSpec.from_settings({**self.settings,key:value},remote_host='host',remote_port=80)

    def test_http_request_uses_tunnel_without_resolving_origin_and_preserves_host_and_path(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                if self.path=='/redirect':
                    self.send_response(302);self.send_header('Location','http://elsewhere.invalid/');self.end_headers();return
                self.send_response(200);self.end_headers()
                self.wfile.write(json.dumps({'path':self.path,'host':self.headers['Host']}).encode())
        import tempfile
        with tempfile.TemporaryDirectory(dir='/tmp',prefix='dt-') as directory:
            path=str(Path(directory)/'http.sock')
            with UnixStreamServer(path,Handler) as upstream:
                thread=Thread(target=upstream.serve_forever,daemon=True);thread.start()
                target=prepare({'base_url':'http://unresolvable.invalid:3000','ssh_tunnel':self.settings})
                pool=Mock();pool.socket.return_value=path
                try:
                    with patch('backend.adapters.http.adapter.current_pool') as current:
                        current.get.return_value=pool
                        result=execute(target,{'path':'/api/items/{id}','query':{'q':'{id}'}},{'id':'a/b'})
                        self.assertEqual(result,{'path':'/api/items/a%2Fb?q=a%2Fb','host':'unresolvable.invalid:3000'})
                        pool.socket.assert_called_with(target.ssh_tunnel)
                        from backend.errors import OperationError
                        with self.assertRaises(OperationError):execute(target,{'path':'/redirect'},{})
                finally:upstream.shutdown();thread.join()

    def test_https_tunnel_keeps_tls_hostname_verification_and_plain_http_tokens_stay_rejected(self):
        import ssl
        default = UnixHTTPSConnection('grafana.example.com', '/tmp/tunnel.sock')
        self.assertEqual(default._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(default._context.check_hostname)
        context=Mock();raw=Mock()
        connection=UnixHTTPSConnection('grafana.example.com:443','/tmp/tunnel.sock',context=context)
        with patch('backend.adapters.http.adapter.socket.socket',return_value=raw):connection.connect()
        context.wrap_socket.assert_called_once_with(raw,server_hostname='grafana.example.com')
        self.credential.write_text('token')
        with self.assertRaises(ConfigError):prepare({'base_url':'http://grafana','bearer_token_file':str(self.credential),'ssh_tunnel':self.settings})
        with self.assertRaises(ConfigError):prepare({'base_url':'http://grafana:invalid'})

    def test_real_lab_template_exposes_five_targets_and_both_http_transport_choices(self):
        root = Path(__file__).resolve().parents[2]
        config = load_yaml(root / 'examples/multi-environment/declarack.yaml')
        self.credential.write_text('fixture-value')
        config['credentials']['declarack_login']['password']['file'] = str(self.credential)
        for profile in config.get('credentials',{}).values():
            if profile['type']=='ssh':
                profile['private_key']={'file':str(self.credential)};profile['known_hosts']={'file':str(self.credential)}
        for tunneled in (True, False):
            dashboard = Dashboard(config, discover([root / 'backend/adapters'], {}))
            providers = {target['id']: target['provider'] for target in dashboard.public()['targets']}
            self.assertEqual(providers, {'host':'docker_standalone', 'swarm_a':'docker_swarm', 'swarm_b':'docker_swarm', 'prometheus':'http', 'grafana':'http'})
            self.assertEqual(len(dashboard.public()['pages'][0]['sources']), 5)
            self.assertEqual(bool(dashboard.targets['grafana'][1].ssh_tunnel), tunneled)
            for target in ('grafana', 'prometheus'):
                config['targets'][target].pop('ssh_tunnel', None)

    def test_http_tunnels_are_retained_with_manager_tunnels(self):
        target=prepare({'base_url':'http://grafana:3000','ssh_tunnel':self.settings})
        dashboard=Mock();dashboard.targets={'grafana':({'connection':'http'},target,'http',{})}
        with patch.object(server.runtime.lifecycle,'cleanup_sockets',{}),patch('backend.adapters.docker.lifecycle.pool.retain') as retain:
            server.runtime.lifecycle.ensure_cleanup(dashboard)
            retain.assert_called_once_with({target.ssh_tunnel})
