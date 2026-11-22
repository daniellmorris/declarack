import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import server
from backend.compatibility import database_path, is_worker, setting, worker_expiry


class RenameCompatibility(unittest.TestCase):
    def test_new_settings_win_and_legacy_settings_remain_readable(self):
        with patch.dict(os.environ, {'SWARMDECK_PASSWORD':'old'}, clear=True):
            self.assertEqual(setting('DECLARACK_PASSWORD'),'old')
            os.environ['DECLARACK_PASSWORD']='new'
            self.assertEqual(setting('DECLARACK_PASSWORD'),'new')
            os.environ['DECLARACK_PASSWORD']=''
            self.assertEqual(setting('DECLARACK_PASSWORD'),'')
            self.assertEqual(setting('DECLARACK_MISSING','fallback'),'fallback')

    def test_existing_stack_database_and_encryption_key_are_reused(self):
        with TemporaryDirectory() as directory:
            root=Path(directory); previous=root/'swarmdeck.sqlite'
            with closing(sqlite3.connect(previous)) as db, db:
                db.execute('CREATE TABLE stacks (name TEXT PRIMARY KEY, source TEXT NOT NULL, token BLOB, deployed TEXT, commit_sha TEXT)')
                db.execute('INSERT INTO stacks(name,source) VALUES (?,?)',('web','{"type":"editor","yaml":"services: {}"}'))
            from cryptography.fernet import Fernet

            from backend.storage import Storage
            from backend.storage.transfer import import_legacy
            key=Fernet.generate_key();(root/'credential.key').write_bytes(key)
            encrypted=Fernet(key).encrypt(b'test-credential')
            with closing(sqlite3.connect(previous)) as db, db: db.execute('UPDATE stacks SET token=? WHERE name=?',(encrypted,'web'))
            storage=Storage(root,allow_legacy=True);import_legacy(storage,root);storage.engine.dispose()
            with patch.object(server.runtime.context,'data',root):
                self.assertEqual(server.runtime.stacks.records()[0][0],'web')
                self.assertEqual(server.runtime.stacks.init(root).decrypt(server.runtime.stacks.records('web')[1]),b'test-credential')
            self.assertEqual((root/'credential.key').read_bytes(),key)
            self.assertFalse((root/'declarack.sqlite').exists())
            self.assertEqual(database_path(root),previous)
            (root/'declarack.sqlite').touch()
            self.assertEqual(database_path(root),root/'declarack.sqlite')

    def test_both_worker_label_generations_remain_visible_to_cleanup(self):
        for label in ('io.declarack.worker-job','io.swarmdeck.worker-job'):
            labels={label:'1',label+'.expires':'123'}
            self.assertTrue(is_worker(labels))
            self.assertEqual(worker_expiry(labels),'123')
        self.assertFalse(is_worker(None))
