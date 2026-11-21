import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from backend.file_tree import browse
from backend import server
from backend.adapters.docker.volume_files import register
from backend.dashboard_core import Registry


class VolumeFiles(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        (self.root/'nested').mkdir();(self.root/'nested/hello.txt').write_text('Hello volume')

    def test_list_read_and_pagination(self):
        listing=browse(self.root)
        self.assertEqual(listing['items'][0]['kind'],'directory')
        self.assertEqual(browse(self.root,'nested/hello.txt',True)['text'],'Hello volume')
        for index in range(201): (self.root/f'{index:03}.txt').touch()
        listing=browse(self.root);self.assertEqual(len(listing['items']),200)
        self.assertEqual(listing['next_offset'],200)
        self.assertEqual(len(browse(self.root,offset=200)['items']),2)

    def test_escape_symlinks_special_files_and_size_limits(self):
        (self.root/'link').symlink_to('/etc')
        os.mkfifo(self.root/'pipe')
        (self.root/'huge').write_bytes(b'x'*65537)
        for path in ('../outside','/etc/passwd','link/passwd','pipe','huge'):
            with self.subTest(path=path),self.assertRaises((ValueError,OSError)):browse(self.root,path,True)
        self.assertEqual(next(item for item in browse(self.root)['items'] if item['name']=='link')['kind'],'symlink')

    def test_swarm_uses_node_inspection_then_readonly_job_not_manager_volume(self):
        registry=Registry();worker=Mock(side_effect=[{'Name':'only-on-worker'},{'items':[]}]);docker=Mock()
        register(registry,{'docker_request':docker,'swarm_exec':worker})
        result=registry.executors['docker.volume_files'].execute({'socket':'/tmp/docker.sock','swarm':True}, {'operation':'list'}, {'node_id':'n'*25,'name':'only-on-worker'})
        self.assertEqual(result,{'items':[]});docker.assert_not_called()
        self.assertEqual(worker.call_args_list[0].args[3]['mount_profile'],'docker_socket')
        self.assertEqual(worker.call_args_list[1].args[3]['mount_profile'],'volume_readonly')
        spec=server.runtime.worker_spec('n'*25,'test',None,None,target={'agent_image':'test'},binding=worker.call_args_list[1].args[3],command=['python'])
        mount=spec['TaskTemplate']['ContainerSpec']['Mounts'][0]
        self.assertTrue(mount['ReadOnly']);self.assertEqual(mount['Source'],'only-on-worker')
        self.assertEqual(mount['Target'],'/volume')

    def test_standalone_helper_readonly_and_cleanup(self):
        registry=Registry();calls=[]
        def docker(path,method='GET',body=None,**kwargs):
            calls.append((path,method,body))
            if path=='/containers/create':return {'Id':'helper'}
            if path.endswith('/json'):return {'State':{'Running':False}}
            if '/logs?' in path:return b'logs'
            return {}
        register(registry,{'docker_request':docker,'docker_log_text':lambda raw:'declarack-result:{"result":{"items":[]}}'})
        result=registry.executors['docker.volume_files'].execute({'socket':'/tmp/docker.sock','agent_image':'test'}, {'operation':'list'}, {'name':'test'})
        self.assertEqual(result,{'items':[]})
        helper=next(body for path,_,body in calls if path=='/containers/create')
        self.assertEqual(helper['HostConfig']['NetworkMode'],'none')
        self.assertTrue(helper['HostConfig']['Mounts'][0]['ReadOnly'])
        self.assertEqual(calls[-1][:2],('/containers/helper?force=true','DELETE'))

    def test_binary_download_bytes_are_preserved_without_text_preview(self):
        import base64
        raw=bytes(range(256));(self.root/'binary').write_bytes(raw)
        result=browse(self.root,'binary',True)
        self.assertIsNone(result['text'])
        self.assertEqual(base64.b64decode(result['base64']),raw)

    def test_demo_never_creates_helpers(self):
        from backend.dashboard_core import OperationError
        registry=Registry();docker=Mock()
        register(registry,{'demo_mode':True,'docker_request':docker})
        with self.assertRaises(OperationError):
            registry.executors['docker.volume_files'].execute({}, {'operation':'list'}, {'name':'test'})
        docker.assert_not_called()
