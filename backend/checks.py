"""Configuration-driven checks and bounded, persistent monitoring state."""
import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import jsonata

from backend.configuration_types import mapping, named
from backend.errors import ConfigError, OperationError
from backend.input_schema import arguments
from backend.ssh_transport import isolated_tunnels


def environments(config, targets, pages):
    if 'environments' not in config:
        return [{'id': key, 'label': value[0].get('label', key), 'targets': [key], 'pages': []}
                for key, value in targets.items()]
    result = []
    page_ids = {page['id'] for page in pages}
    for key, raw in mapping(config['environments'], 'environments').items():
        named(key, 'environments')
        value = mapping(raw, key)
        if set(value) - {'label', 'targets', 'pages'}:
            raise ConfigError(f'{key}: unsupported environment setting.')
        label = value.get('label', key)
        members, links = value.get('targets', []), value.get('pages', [])
        if not isinstance(label, str) or not label.strip():
            raise ConfigError(f'{key}: environment label must be text.')
        for entries, allowed, kind in ((members, targets, 'target'), (links, page_ids, 'page')):
            if not isinstance(entries, list) or any(not isinstance(item, str) or item not in allowed for item in entries) or len(entries) != len(set(entries)):
                raise ConfigError(f'{key}: unknown or duplicate environment {kind}.')
        result.append({'id': key, 'label': label, 'targets': members, 'pages': links})
    return result


def definitions(config, dashboard):
    result = {}
    raw = mapping(config.get('checks', {}), 'checks')
    if len(raw) > 256:
        raise ConfigError('Configure at most 256 checks.')
    # Inventory/detail operations are reads; custom operations may opt in explicitly.
    reads = {op for feature in dashboard.features.values() for op in
             (feature['operation'], feature.get('selector', {}).get('operation'), feature.get('details', {}).get('operation'))}
    for key, value in raw.items():
        named(key, 'checks')
        value = mapping(value, key)
        if set(value) - {'title', 'target', 'operation', 'inputs', 'every', 'healthy', 'failure_threshold', 'recovery_threshold', 'enabled'}:
            raise ConfigError(f'{key}: unsupported check setting.')
        target = value.get('target')
        if not isinstance(target, str) or target not in dashboard.targets:
            raise ConfigError(f'{key}: unknown check target.')
        operation = value.get('operation')
        binding = None
        if operation is not None:
            if not isinstance(operation, str) or operation not in dashboard.operations:
                raise ConfigError(f'{key}: unknown check operation.')
            definition = dashboard.operations[operation]
            binding = definition['bindings'].get(dashboard.targets[target][2])
            if not binding or (operation not in reads and definition.get('check_safe') is not True):
                raise ConfigError(f'{key}: checks require a compatible read operation (or explicit check_safe: true).')
            if binding.get('method', 'GET').upper() not in ('GET', 'HEAD'):
                raise ConfigError(f'{key}: checks cannot schedule mutating HTTP/Docker methods.')
        elif value.get('inputs') or 'healthy' in value:
            raise ConfigError(f'{key}: inputs/healthy require an operation; omit them for a connection check.')
        every = value.get('every', 60)
        if isinstance(every, str) and every.endswith(('s', 'm', 'h')):
            try: every = int(every[:-1]) * {'s': 1, 'm': 60, 'h': 3600}[every[-1]]
            except ValueError: every = None
        if type(every) is not int or not 10 <= every <= 86400:
            raise ConfigError(f'{key}: every must be 10–86400 seconds, or an s/m/h duration.')
        for field in ('failure_threshold', 'recovery_threshold'):
            if type(value.get(field, 1)) is not int or not 1 <= value.get(field, 1) <= 100:
                raise ConfigError(f'{key}: {field} must be 1–100.')
        if type(value.get('enabled', True)) is not bool:
            raise ConfigError(f'{key}: enabled must be boolean.')
        title = value.get('title', key)
        if not isinstance(title, str) or not title.strip():
            raise ConfigError(f'{key}: title must be text.')
        condition = value.get('healthy', 'true')
        if not isinstance(condition, str) or not condition or len(condition) > 4096:
            raise ConfigError(f'{key}: healthy must be a JSONata expression under 4096 characters.')
        try:
            jsonata.Jsonata(condition, timeout=1000, stack=100, sequence=10000)
            inputs = arguments(binding.get('inputs', {}) if binding else {}, value.get('inputs', {}))
        except Exception as error:
            raise ConfigError(f'{key}: {error}') from error
        normalized = {'id': key, 'title': title, 'target': target, 'operation': operation, 'inputs': inputs,
                      'healthy': condition, 'every': every, 'enabled': value.get('enabled', True),
                      'failure_threshold': value.get('failure_threshold', 1), 'recovery_threshold': value.get('recovery_threshold', 1)}
        normalized['revision'] = hashlib.sha256(json.dumps([normalized, dashboard.targets[target][0], binding], sort_keys=True).encode()).hexdigest()
        result[key] = normalized
    return result


class CheckEngine:
    def __init__(self, directory, dashboard):
        self.directory = Path(directory)
        self.path = self.directory / 'checks.sqlite'
        self.dashboard = dashboard
        self.lock = threading.Lock()
        self.run_lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None

    @contextmanager
    def db(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS checks (
                  id TEXT PRIMARY KEY, revision TEXT, state TEXT, paused INTEGER DEFAULT 0,
                  failures INTEGER DEFAULT 0, successes INTEGER DEFAULT 0,
                  checked REAL, last_success REAL, next_run REAL DEFAULT 0, message TEXT);
                CREATE TABLE IF NOT EXISTS check_history (
                  sequence INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, checked REAL,
                  ok INTEGER, state TEXT, transition INTEGER, message TEXT, duration_ms INTEGER);
                CREATE INDEX IF NOT EXISTS check_history_id ON check_history(id, sequence);
            ''')
            yield connection
            connection.commit()
        finally:
            connection.close()

    def sync(self, db, definitions):
        if definitions:
            placeholders = ','.join('?' for _ in definitions)
            db.execute(f'DELETE FROM checks WHERE id NOT IN ({placeholders})', tuple(definitions))
        else:
            db.execute('DELETE FROM checks')
        for key, value in definitions.items():
            db.execute("INSERT OR IGNORE INTO checks(id,revision,state,message) VALUES(?,?,'unknown','Not checked yet.')", (key, value['revision']))
            db.execute("UPDATE checks SET revision=?,state='unknown',failures=0,successes=0,checked=NULL,last_success=NULL,next_run=0,message='Configuration changed; awaiting a new check.' WHERE id=? AND revision!=?",
                       (value['revision'], key, value['revision']))

    def status(self, check_id=None):
        definitions = self.dashboard().checks
        if check_id is not None and check_id not in definitions:
            raise OperationError('Unknown check.', 404)
        with self.lock, self.db() as db:
            self.sync(db, definitions)
            states = {row['id']: dict(row) for row in db.execute('SELECT * FROM checks')}
            result = [{**value, **states[key], 'state': 'paused' if states[key]['paused'] or not value['enabled'] else states[key]['state']}
                      for key, value in definitions.items()]
            if check_id is None:
                return {'checks': result}
            return {'check': next(item for item in result if item['id'] == check_id),
                    'history': [dict(row) for row in db.execute('SELECT * FROM check_history WHERE id=? ORDER BY sequence DESC LIMIT 100', (check_id,))]}

    def pause(self, key, paused):
        self.status(key)
        with self.lock, self.db() as db:
            db.execute('UPDATE checks SET paused=?,next_run=0 WHERE id=?', (paused, key))
        return self.status(key)

    def run(self, key, scheduled=False):
        with self.run_lock:
            dashboard = self.dashboard()
            value = dashboard.checks.get(key)
            if value is None:
                raise OperationError('Unknown check.', 404)
            with self.db() as db:
                self.sync(db, dashboard.checks)
                row = dict(db.execute('SELECT * FROM checks WHERE id=?', (key,)).fetchone())
            if row['paused'] or not value['enabled']:
                raise OperationError('Resume this check before running it.', 409)
            if scheduled and row['next_run'] > time.time():
                return
            started = time.time()
            try:
                with isolated_tunnels():
                    if value['operation'] is None:
                        dashboard.probe(value['target'])
                        ok = True
                    else:
                        _, target, provider, _ = dashboard.targets[value['target']]
                        binding = dashboard.operations[value['operation']]['bindings'][provider]
                        data = dashboard.registry.executors[binding['executor']].execute(target, binding, value['inputs'])
                        outcome = jsonata.Jsonata(value['healthy'], timeout=1000, stack=100, sequence=10000).evaluate(data)
                        if type(outcome) is not bool:
                            raise OperationError('The healthy expression must return true or false.')
                        ok = outcome
                message = 'Check passed.' if ok else 'Health condition returned false.'
            except Exception as error:
                ok, message = False, str(error) or 'Check failed.'
            # A reload may remove or change a check while its operation is in flight.
            current = self.dashboard().checks.get(key)
            if current is None or current['revision'] != value['revision']:
                return
            checked = time.time()
            failures, successes = (0, row['successes'] + 1) if ok else (row['failures'] + 1, 0)
            state = row['state']
            if ok and successes >= value['recovery_threshold']: state = 'healthy'
            if not ok and failures >= value['failure_threshold']: state = 'failing'
            transition = state != row['state']
            with self.db() as db:
                db.execute('UPDATE checks SET state=?, failures=?, successes=?, checked=?, last_success=?, next_run=?, message=? WHERE id=?',
                           (state, failures, successes, checked, checked if ok else row['last_success'], checked + value['every'], message[:2000], key))
                db.execute('INSERT INTO check_history(id,checked,ok,state,transition,message,duration_ms) VALUES(?,?,?,?,?,?,?)',
                           (key, checked, ok, state, transition, message[:2000], round((checked-started)*1000)))
                db.execute('DELETE FROM check_history WHERE id=? AND sequence NOT IN (SELECT sequence FROM check_history WHERE id=? ORDER BY sequence DESC LIMIT 100)', (key, key))
                db.execute('DELETE FROM check_history WHERE sequence NOT IN (SELECT sequence FROM check_history ORDER BY sequence DESC LIMIT 25600)')

    def start(self):
        if self.thread is not None:
            return
        def loop():
            # One scheduler per shared data directory. Do not duplicate alerts/check runs.
            import fcntl
            self.directory.mkdir(parents=True, exist_ok=True)
            with (self.directory/'checks.lock').open('a') as lease:
                while not self.stop.is_set():
                    try:
                        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        for key, definition in list(self.dashboard().checks.items()):
                            if definition['enabled']:
                                try: self.run(key, scheduled=True)
                                except OperationError: pass
                    except BlockingIOError:
                        pass
                    except Exception:
                        import logging
                        logging.exception('Scheduled check execution failed')
                    self.stop.wait(1)
        self.thread = threading.Thread(target=loop, name='declarack-checks', daemon=True)
        self.thread.start()
