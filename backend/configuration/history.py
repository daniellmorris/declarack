"""Bounded local source snapshots for configuration editor recovery."""
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from backend.errors import OperationError


class ConfigurationHistory:
    def __init__(self, directory, limit=20):
        self.directory = Path(directory)
        self.path = self.directory / 'configuration-history.sqlite'
        self.limit = limit

    @staticmethod
    def source(settings):
        return hashlib.sha256((type(settings).__name__ + ':' + str(settings.path.resolve())).encode()).hexdigest()

    def database(self):
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, source TEXT, revision TEXT, created REAL, reason TEXT, files TEXT)')
        return db

    @staticmethod
    def files(settings, snapshot):
        return snapshot.get('files') or [{'path': settings.path.name, 'yaml': snapshot['yaml']}]

    def record(self, settings, snapshot, reason):
        source = self.source(settings)
        with closing(self.database()) as db, db:
            latest=db.execute('SELECT revision FROM snapshots WHERE source=? ORDER BY created DESC LIMIT 1',(source,)).fetchone()
            if latest and latest['revision']==snapshot['revision']:return
            db.execute('INSERT INTO snapshots VALUES (?,?,?,?,?,?)',
                       (uuid4().hex, source, snapshot['revision'], time.time(), reason,
                        json.dumps(self.files(settings,snapshot))))
            db.execute('DELETE FROM snapshots WHERE source=? AND id NOT IN (SELECT id FROM snapshots WHERE source=? ORDER BY created DESC LIMIT ?)', (source,source,self.limit))

    def list(self, settings):
        with closing(self.database()) as db:
            rows=db.execute('SELECT id,revision,created,reason,files FROM snapshots WHERE source=? ORDER BY created DESC', (self.source(settings),)).fetchall()
        return [{'id':r['id'],'revision':r['revision'],'created':r['created'],'reason':r['reason'],
                 'paths':[f['path'] for f in json.loads(r['files'])]} for r in rows]

    def draft(self, settings, snapshot_id, path):
        with closing(self.database()) as db:
            row=db.execute('SELECT files FROM snapshots WHERE source=? AND id=?',(self.source(settings),snapshot_id)).fetchone()
        if row is None:raise OperationError('Configuration revision not found.',404)
        file=next((f for f in json.loads(row['files']) if f['path']==path),None)
        if file is None:raise OperationError('This file is not present in that revision.',404)
        return {'path':path,'yaml':file['yaml'],'message':'Historical content loaded as a draft. Review and save it before reloading.'}
