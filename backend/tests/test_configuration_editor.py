"""Reviewed source changes, effective merge previews and local recovery history."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import server
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration_store import FileSettings, FolderSettings
from backend.errors import OperationError


class ConfigurationEditorTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.config=self.root/'config';self.config.mkdir()
        self.original='targets:\n  host:\n    connection: docker_socket\n    socket: /tmp/docker.sock\n    features: [containers]\n'
        (self.config/'00-base.yaml').write_text(self.original)
        self.store=FolderSettings(self.config,True)
        self.dashboard=server.load_dashboard(self.config)
        self.history=ConfigurationHistory(self.root/'data')
        self.editor=ConfigurationEditor(self.store,self.dashboard,self.history)

    def body(self,content=None,path='00-base.yaml',existing=True):
        return {'revision':self.store.read()['revision'],'path':path,'yaml':self.original+'\n# Draft comment\n' if content is None else content,'existing':existing}

    def save(self,body):
        review=self.editor.review(body)
        return self.editor.save({**body,'digest':review['digest']})

    def test_comment_only_review_keeps_effective_configuration_unchanged(self):
        body=self.body();review=self.editor.review(body)
        self.assertTrue(review['changed']);self.assertIn('Draft comment',review['source_diff']['text'])
        self.assertEqual(review['effective_diff']['text'],'')
        self.assertEqual((self.config/'00-base.yaml').read_text(),self.original)
        self.assertEqual(self.history.list(self.store),[])

    def test_new_file_preview_validates_complete_merge_and_summarizes_changes(self):
        body=self.body('environments:\n  local:\n    targets: [host]\n','10-env.yaml',False)
        review=self.editor.review(body)
        self.assertEqual(next(s for s in review['sections'] if s['section']=='environments')['added'],['local'])
        self.assertIn('environments:',review['merged_yaml'])
        self.assertFalse((self.config/'10-env.yaml').exists())
        result=self.save(body);self.assertIn('Reload',result['message'])
        self.assertEqual([environment['id'] for environment in self.dashboard.environments],['root','host'])

    def test_changed_draft_stale_revision_and_missing_review_are_rejected(self):
        body=self.body();review=self.editor.review(body)
        for changed in [{**body,'yaml':body['yaml']+'# changed\n','digest':review['digest']},{**body,'digest':'invalid'}]:
            with self.assertRaises(OperationError):self.editor.save(changed)
        (self.config/'00-base.yaml').write_text(self.original+'# external\n')
        with self.assertRaises(OperationError):self.editor.review(body)

    def test_invalid_yaml_and_invalid_cross_file_references_never_write(self):
        for content in ['[invalid','checks:\n  bad:\n    target: missing\n']:
            with self.assertRaises((OperationError,ValueError)):self.editor.review(self.body(content,'10-extra.yaml',False))
        self.assertEqual(len(list(self.config.glob('*.yaml'))),1)

    def test_save_and_history_restore_are_separate_from_apply(self):
        self.save(self.body())
        revisions=self.history.list(self.store);self.assertEqual(len(revisions),2)
        draft=self.history.draft(self.store,revisions[-1]['id'],'00-base.yaml')
        self.assertEqual(draft['yaml'],self.original)
        self.assertIn('Draft comment',(self.config/'00-base.yaml').read_text())
        self.save(self.body(draft['yaml']))
        self.assertEqual((self.config/'00-base.yaml').read_text(),self.original)
        self.assertEqual(len(self.history.list(self.store)),3)

    def test_restore_draft_is_revalidated_against_current_other_files(self):
        self.save(self.body())
        old=self.history.list(self.store)[-1]
        (self.config/'10-override.yaml').write_text('targets:\n  host:\n    features: [does-not-exist]\n')
        draft=self.history.draft(self.store,old['id'],'00-base.yaml')
        with self.assertRaises(OperationError):self.editor.review(self.body(draft['yaml']))

    def test_history_is_bounded_and_isolated_between_config_sources(self):
        self.history.limit=2
        for number in range(4):self.save(self.body(self.original+f'# {number}\n'))
        self.assertEqual(len(self.history.list(self.store)),2)
        other=FileSettings(self.root/'another.yaml',True)
        self.assertEqual(self.history.list(other),[])
        with self.assertRaises(OperationError):self.history.draft(other,self.history.list(self.store)[0]['id'],'00-base.yaml')

    def test_reload_only_changes_are_visible_as_review_warnings(self):
        body=self.body('credentials:\n  login: {type: basic, username: operator, password: {value: test}}\nauth: {bootstrap_credential: login}\n','90-auth.yaml',False)
        self.assertTrue(any('restart' in warning for warning in self.editor.review(body)['warnings']))

    def test_single_file_reviewed_save_does_not_mutate_active_dashboard(self):
        file=self.root/'single.yaml';file.write_text(self.original)
        store=FileSettings(file,True);active=server.load_dashboard(file)
        editor=ConfigurationEditor(store,active,self.history)
        body={'revision':store.read()['revision'],'yaml':self.original.replace('host:', 'renamed:')}
        review=editor.review(body);result=editor.save({**body,'digest':review['digest']})
        self.assertTrue(result['reloadable'])
        self.assertIn('host',active.targets);self.assertNotIn('renamed',active.targets)
        self.assertIn('renamed:',file.read_text())

    def test_new_endpoints_use_current_active_state_and_data_path(self):
        with patch.multiple(server,SETTINGS=self.store,DASHBOARD=self.dashboard,DATA=self.root/'api-data',DEMO=True):
            client=server.app.test_client();headers={'X-Declarack-Action':'1'}
            body=self.body();review=client.post('/api/v1/settings/review',json=body,headers=headers)
            self.assertEqual(review.status_code,200,review.json)
            saved=client.post('/api/v1/settings/changes/save',json={**body,'digest':review.json['digest']},headers=headers)
            self.assertEqual(saved.status_code,200,saved.json)
            self.assertIs(server.DASHBOARD,self.dashboard)
            history=client.get('/api/v1/settings/history').json
            self.assertEqual(len(history['revisions']),2)
            draft=client.post('/api/v1/settings/history/'+history['revisions'][-1]['id']+'/draft',json={'path':'00-base.yaml'},headers=headers)
            self.assertEqual(draft.json['yaml'],self.original)

    def test_history_comparison_uses_current_saved_file_without_writing(self):
        self.save(self.body())
        old=self.history.list(self.store)[-1]
        current=self.store.read()
        result=self.history.compare(self.store,old['id'],'00-base.yaml')
        self.assertTrue(result['changed'])
        self.assertIn('-# Draft comment',result['diff']['text'])
        self.assertIn('(selected revision)',result['diff']['text'])
        self.assertEqual(current,self.store.read())
        latest=self.history.list(self.store)[0]
        self.assertFalse(self.history.compare(self.store,latest['id'],'00-base.yaml')['changed'])
        with self.assertRaises(OperationError):self.history.compare(self.store,old['id'],'missing.yaml')
