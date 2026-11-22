import hashlib
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from backend import server
from backend.configuration_loader import configuration_snapshot
from backend.configuration_store import FileSettings, FolderSettings
from backend.errors import ConfigError


class ConfigurationFolders(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'targets').mkdir()
        self.target=self.root/'targets/host.yaml'
        self.target.write_text('targets:\n  host:\n    label: Original\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    features: [containers, images]\n')

    def test_recursive_merge_uses_filename_order_with_lists_replaced_and_sources_retained(self):
        override=self.root/'zz.yaml'
        override.write_text('targets: {host: {label: Overridden, features: [containers]}}\n')
        snapshot=configuration_snapshot(self.root)
        target=snapshot['config']['targets']['host']
        self.assertEqual(target['label'],'Overridden');self.assertEqual(target['socket'],'/tmp/docker.sock')
        self.assertEqual(target['features'],['containers'])
        self.assertEqual([file['path'] for file in snapshot['files']],['targets/host.yaml','zz.yaml'])
        self.assertEqual(yaml.safe_load(snapshot['yaml']),snapshot['config'])
        dashboard=server.load_dashboard(self.root)
        self.assertEqual(dashboard.public()['targets'][0]['label'],'Overridden')
        self.assertFalse(FolderSettings(self.root).read()['writable'])

    def test_revisions_track_content_file_renames_and_removals_and_ignore_hidden_files(self):
        initial=configuration_snapshot(self.root)['revision']
        hidden=self.root/'.ignored.yaml';hidden.write_text('invalid: [')
        self.assertEqual(configuration_snapshot(self.root)['revision'],initial)
        extra=self.root/'empty.yaml';extra.touch()
        added=configuration_snapshot(self.root)['revision'];self.assertNotEqual(initial,added)
        extra.rename(self.root/'renamed.yaml')
        renamed=configuration_snapshot(self.root)['revision'];self.assertNotEqual(added,renamed)
        (self.root/'renamed.yaml').unlink()
        self.assertEqual(configuration_snapshot(self.root)['revision'],initial)

    def test_bad_yaml_duplicate_keys_and_external_symlinks_name_the_source(self):
        bad=self.root/'broken.yaml'
        for content in ('targets: [','targets: {}\ntargets: {}\n'):
            bad.write_text(content)
            with self.assertRaisesRegex(ConfigError,'broken.yaml'):configuration_snapshot(self.root)
        bad.unlink()
        outside=self.root.parent/(self.root.name+'-outside.yaml');outside.write_text('targets: {}')
        try:
            bad.symlink_to(outside)
            with self.assertRaisesRegex(ConfigError,'outside'):configuration_snapshot(self.root)
        finally:outside.unlink()

    def test_empty_tree_and_combined_size_limit_fail(self):
        self.target.unlink()
        with self.assertRaisesRegex(ConfigError,'no YAML'):configuration_snapshot(self.root)
        self.target.write_text('#'+'x'*(1024*1024))
        with self.assertRaisesRegex(ConfigError,'1 MiB'):configuration_snapshot(self.root)

    def test_single_file_keeps_file_settings_revision_contract(self):
        snapshot=configuration_snapshot(self.target)
        self.assertEqual(snapshot['revision'],hashlib.sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(snapshot['revision'],FileSettings(self.target).read()['revision'])
        self.assertFalse(snapshot['directory'])

    def request(self, dashboard, store):
        patches=[patch.object(server,'DASHBOARD',dashboard),patch.object(server,'SETTINGS',store),
                 patch.object(server,'PASSWORD','test-password'),patch.object(server,'USERNAME','admin'),
                 patch.object(server,'DEMO',True),patch.object(server.runtime.lifecycle,'ensure_cleanup'),
                 patch.dict(os.environ,{'DECLARACK_PASSWORD':'test-password'})]
        for item in patches:item.start();self.addCleanup(item.stop)
        return server.app.test_client()

    def reload(self, client, revision):
        return client.post('/api/v1/settings/reload',json={'revision':revision},headers={'X-Declarack-Action':'1'})

    def test_reload_applies_external_feature_changes_and_retains_running_model_after_invalid_edits(self):
        original=server.load_dashboard(self.root);client=self.request(original,FolderSettings(self.root))
        custom=self.root/'features.yaml'
        custom.write_text('features:\n  custom:\n    title: Custom containers\n    operation: containers.list\n    columns: [{label: State, value: State}]\ntargets: {host: {label: Changed, features: [custom]}}\n')
        # Filename is before targets/host.yaml, so an explicit late override selects the custom feature.
        custom.rename(self.root/'zz-features.yaml')
        snapshot=client.get('/api/v1/settings').get_json()
        response=self.reload(client,snapshot['revision']);self.assertEqual(response.status_code,200,response.get_json())
        active=server.DASHBOARD
        self.assertEqual(active.public()['targets'][0]['features'][0]['id'],'custom')
        (self.root/'zz-features.yaml').write_text('targets: {host: {features: [missing]}}')
        revision=configuration_snapshot(self.root)['revision']
        response=self.reload(client,revision);self.assertEqual(response.status_code,400)
        self.assertIs(server.DASHBOARD,active)
        (self.root/'zz-features.yaml').write_text('targets: [')
        response=self.reload(client,revision);self.assertEqual(response.status_code,400)
        self.assertIs(server.DASHBOARD,active)

    def test_reload_rejects_stale_revision_and_auth_changes(self):
        original=server.load_dashboard(self.root);client=self.request(original,FolderSettings(self.root))
        revision=configuration_snapshot(self.root)['revision']
        (self.root/'zz.yaml').write_text('targets: {host: {label: Updated}}')
        self.assertEqual(self.reload(client,revision).status_code,409)
        (self.root/'zz.yaml').write_text('credentials: {login: {type: basic, username: different, password: {value: test}}}\nauth: {credential: login}\n')
        response=self.reload(client,configuration_snapshot(self.root)['revision'])
        self.assertEqual(response.status_code,409);self.assertIn('Authentication',response.get_json()['error'])
        self.assertIs(server.DASHBOARD,original)

    def test_settings_save_still_uses_existing_protected_definition_policy(self):
        original=server.load_dashboard(self.target);client=self.request(original,FileSettings(self.target,True))
        source=client.get('/api/v1/settings').get_json()
        self.assertTrue(source['reloadable'])
        response=client.put('/api/v1/settings',json={'revision':source['revision'],'yaml':source['yaml'].replace('Original','Saved')},headers={'X-Declarack-Action':'1'})
        self.assertEqual(response.status_code,200);self.assertTrue(response.get_json()['reloadable'])
        self.assertEqual(server.DASHBOARD.public()['targets'][0]['label'],'Saved')

    def test_folder_save_cannot_flatten_source_files(self):
        original=server.load_dashboard(self.root);client=self.request(original,FolderSettings(self.root))
        snapshot=client.get('/api/v1/settings').get_json()
        before=self.target.read_text()
        response=client.put('/api/v1/settings',json={'revision':snapshot['revision'],'yaml':snapshot['yaml']},headers={'X-Declarack-Action':'1'})
        self.assertEqual(response.status_code,409)
        self.assertEqual(self.target.read_text(),before)
        self.assertIs(server.DASHBOARD,original)

    def test_legacy_workspace_connection_changes_need_restart(self):
        self.target.write_text('targets: {production: {connection: docker_socket, socket: /tmp/docker.sock, swarm: true, features: [services]}}\nlegacy_workspace: production\n')
        original=server.load_dashboard(self.root);client=self.request(original,FolderSettings(self.root))
        (self.root/'zz.yaml').write_text('targets: {production: {socket: /tmp/other.sock}}')
        response=self.reload(client,configuration_snapshot(self.root)['revision'])
        self.assertEqual(response.status_code,409)
        self.assertIn('Legacy',response.get_json()['error'])
        self.assertIs(server.DASHBOARD,original)

    def test_source_changes_during_validation_do_not_apply_stale_candidate(self):
        original=server.load_dashboard(self.root);client=self.request(original,FolderSettings(self.root))
        first=configuration_snapshot(self.root)
        second={**first,'revision':'changed-during-validation'}
        with patch.object(server,'configuration_snapshot',side_effect=[first,second]):
            response=self.reload(client,first['revision'])
        self.assertEqual(response.status_code,409)
        self.assertIs(server.DASHBOARD,original)

    def test_new_file_preview_create_and_explicit_reload(self):
        original = server.load_dashboard(self.root)
        store = FolderSettings(self.root, writable=True)
        client = self.request(original, store)
        revision = store.read()['revision']
        body = {'path': 'zz/operator.yaml', 'yaml': 'targets: {host: {label: Operator}}', 'revision': revision}
        headers = {'X-Declarack-Action': '1'}
        response = client.post('/api/v1/settings/files/validate', json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertFalse((self.root/'zz').exists())
        response = client.post('/api/v1/settings/files', json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()['created_path'], 'zz/operator.yaml')
        self.assertEqual((self.root/'zz/operator.yaml').read_text(), body['yaml'])
        self.assertEqual(list((self.root/'zz').iterdir()), [self.root/'zz/operator.yaml'])
        self.assertIs(server.DASHBOARD, original)
        response = self.reload(client, response.get_json()['revision'])
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(server.DASHBOARD.public()['targets'][0]['label'], 'Operator')

    def test_new_file_rejects_invalid_merge_stale_revision_and_overwrites(self):
        from backend.errors import OperationError
        dashboard = server.load_dashboard(self.root)
        store = FolderSettings(self.root, writable=True)
        revision = store.read()['revision']
        with self.assertRaises(OperationError):
            store.create('zz.yaml', 'targets: {host: {features: [missing]}}', revision, dashboard)
        self.assertFalse((self.root/'zz.yaml').exists())
        with self.assertRaises(OperationError):
            store.create('zz.yaml', '{}', 'stale', dashboard)
        with self.assertRaises(OperationError):
            store.create('targets/host.yaml', '{}', revision, dashboard)
        self.assertIn('Original', self.target.read_text())
        # A fragment earlier in filename order must be validated in that position.
        store.create('aa.yaml', 'targets: {host: {features: [missing]}}', revision, dashboard)
        self.assertEqual(server.load_dashboard(self.root).public()['targets'][0]['label'], 'Original')

    def test_new_file_paths_and_readonly_store(self):
        from backend.errors import OperationError
        store = FolderSettings(self.root, writable=True)
        for name in ('../escape.yaml', '/tmp/escape.yaml', '.hidden.yaml', 'nested/.hidden/x.yaml', 'a\\b.yaml', 'file.txt'):
            with self.subTest(name=name), self.assertRaises(OperationError):
                store.new_path(name)
        (self.root/'link').symlink_to(self.root/'targets', target_is_directory=True)
        with self.assertRaises(OperationError):
            store.new_path('link/new.yaml')
        with self.assertRaises(OperationError):
            FolderSettings(self.root).new_path('new.yaml')
        self.assertFalse(FolderSettings(self.root).read()['creatable'])

    def test_all_connections_reports_individual_failures_and_does_not_apply(self):
        from backend.dashboard_core import Dashboard
        from backend.errors import OperationError
        (self.root/'zz.yaml').write_text('targets: {other: {connection: docker_socket, socket: /tmp/other.sock, features: [containers]}}')
        original = server.load_dashboard(self.root)
        store = FolderSettings(self.root)
        client = self.request(original, store)
        def probe(_dashboard, target_id):
            if target_id == 'other':
                raise OperationError('Engine unreachable.', 502)
            return {'ok': True}
        with patch.object(Dashboard, 'probe', probe):
            response = client.post('/api/v1/settings/test', json={'yaml': store.read()['yaml']}, headers={'X-Declarack-Action': '1'})
        self.assertEqual(response.status_code, 200, response.get_json())
        result = response.get_json()
        self.assertEqual((result['passed'], result['failed'], result['ok']), (1, 1, False))
        self.assertEqual([item['id'] for item in result['results']], ['host', 'other'])
        self.assertEqual(result['results'][1]['message'], 'Engine unreachable.')
        self.assertIs(server.DASHBOARD, original)

    def test_all_connections_validates_before_probing_and_keeps_single_target_api(self):
        from backend.dashboard_core import Dashboard
        original = server.load_dashboard(self.root)
        store = FolderSettings(self.root)
        client = self.request(original, store)
        headers = {'X-Declarack-Action': '1'}
        with patch.object(Dashboard, 'probe', return_value={'ok': True}) as probe:
            response = client.post('/api/v1/settings/test', json={'yaml': 'targets: ['}, headers=headers)
            self.assertEqual(response.status_code, 400)
            probe.assert_not_called()
            response = client.post('/api/v1/settings/test', json={'yaml': store.read()['yaml']}, headers=headers)
            self.assertEqual(response.get_json()['passed'], 1)
            self.assertEqual(response.get_json()['failed'], 0)
            response = client.post('/api/v1/settings/test', json={'yaml': store.read()['yaml'], 'target': 'host'}, headers=headers)
            self.assertEqual(response.get_json(), {'ok': True})

    def test_edit_source_saves_only_selected_file_with_backup_then_reload(self):
        original = server.load_dashboard(self.root)
        store = FolderSettings(self.root, writable=True)
        client = self.request(original, store)
        before = self.target.read_text()
        body = {'path': 'targets/host.yaml', 'yaml': before.replace('Original', 'Edited'),
                'revision': store.read()['revision'], 'existing': True}
        headers = {'X-Declarack-Action': '1'}
        response = client.post('/api/v1/settings/files/validate', json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.target.read_text(), before)
        response = client.put('/api/v1/settings/files', json=body, headers=headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.target.read_text(), body['yaml'])
        self.assertEqual(self.target.with_name('host.yaml.previous').read_text(), before)
        self.assertIs(server.DASHBOARD, original)
        self.assertEqual(self.reload(client, response.get_json()['revision']).status_code, 200)
        self.assertEqual(server.DASHBOARD.public()['targets'][0]['label'], 'Edited')
        self.assertEqual(client.put('/api/v1/settings/files', json=body, headers=headers).status_code, 409)

    def test_source_edit_rejects_invalid_merge_readonly_and_symlinks(self):
        from backend.errors import OperationError
        dashboard = server.load_dashboard(self.root)
        store = FolderSettings(self.root, writable=True)
        revision = store.read()['revision']
        before = self.target.read_text()
        for content in ('targets: [', 'targets: {host: {features: [missing]}}'):
            with self.assertRaises(OperationError):
                store.update('targets/host.yaml', content, revision, dashboard)
            self.assertEqual(self.target.read_text(), before)
        with self.assertRaises(OperationError):
            FolderSettings(self.root).update('targets/host.yaml', before, revision, dashboard)
        (self.root/'alias.yaml').symlink_to(self.target)
        with self.assertRaises(OperationError):
            store.update('alias.yaml', before, store.read()['revision'], dashboard)
        with self.assertRaises(OperationError):
            store.update('../outside.yaml', before, revision, dashboard)
        self.assertFalse(self.target.with_name('host.yaml.previous').exists())
