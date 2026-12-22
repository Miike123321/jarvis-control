"""SQLite-backed durable dispatcher for synthetic tasks (not an agent runner).

Callers must make external effects idempotent. A dispatcher cannot guarantee
exactly-once effects across a crash; ambiguous external effects are not retried
automatically by this module. Lease recovery only requeues synthetic work.
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
import uuid
from typing import Any, Callable, Iterable

STATES = frozenset({'queued', 'running', 'succeeded', 'failed', 'blocked', 'cancelled'})
MAX_ERROR = 1000

class DurableTasks:
    def __init__(self, path: str, *, clock: Callable[[], float] = time.time, max_attempts: int = 3):
        if max_attempts < 1:
            raise ValueError('max_attempts must be positive')
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.clock, self.max_attempts = clock, max_attempts
        self.db.execute('PRAGMA busy_timeout=30000')
        self.db.execute('PRAGMA foreign_keys=ON')
        def init_schema():
            self.db.execute('''CREATE TABLE IF NOT EXISTS tasks (
              id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL,
              state TEXT NOT NULL CHECK(state IN ('queued','running','succeeded','failed','blocked','cancelled')),
              dependencies TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
              owner TEXT, lease_until REAL, claim_token TEXT, checkpoint TEXT,
              error TEXT, created REAL NOT NULL, updated REAL NOT NULL, retry_safe INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3)''')
            columns={r[1] for r in self.db.execute('PRAGMA table_info(tasks)')}
            if 'retry_safe' not in columns: self.db.execute('ALTER TABLE tasks ADD COLUMN retry_safe INTEGER NOT NULL DEFAULT 0')
            if 'max_attempts' not in columns: self.db.execute('ALTER TABLE tasks ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 3')
            self.db.execute('''CREATE TABLE IF NOT EXISTS task_events (
              event_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
              kind TEXT NOT NULL, at REAL NOT NULL, detail TEXT)''')
        self._atomic(init_schema)

    def close(self): self.db.close()

    def _atomic(self, fn):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            result = fn()
            self.db.execute('COMMIT')
            return result
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    @staticmethod
    def _valid_lease(value):
        return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>0

    @staticmethod
    def _json(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

    def _event(self, task_id, kind, detail=None):
        self.db.execute('INSERT INTO task_events VALUES (?,?,?,?,?)',
                        (str(uuid.uuid4()), task_id, kind, self.clock(), detail))

    def submit(self, idempotency_key: str, payload: Any, dependencies: Iterable[str] = (), *, retry_safe: bool = False) -> str:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip(): raise ValueError('invalid idempotency key')
        deps_input=tuple(dependencies)
        if any(not isinstance(d, str) or not d for d in deps_input): raise ValueError('invalid dependency ID')
        deps = tuple(sorted(set(deps_input)))
        encoded = self._json(payload)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old = self.db.execute('SELECT id,payload,dependencies,retry_safe FROM tasks WHERE idempotency_key=?', (idempotency_key,)).fetchone()
            if old:
                if old['payload'] != encoded or old['dependencies'] != self._json(deps) or bool(old['retry_safe']) != bool(retry_safe):
                    raise ValueError('idempotency key conflicts with existing task')
                self.db.execute('COMMIT'); return old['id']
            missing = [d for d in deps if not self.db.execute('SELECT 1 FROM tasks WHERE id=?', (d,)).fetchone()]
            if missing: raise ValueError('unknown dependency ID')
            task_id, now = str(uuid.uuid4()), self.clock()
            self.db.execute('INSERT INTO tasks(id,idempotency_key,payload,state,dependencies,created,updated,retry_safe,max_attempts) VALUES(?,?,? ,\'queued\',?,?,?,?,?)', (task_id,idempotency_key,encoded,self._json(deps),now,now,int(bool(retry_safe)),self.max_attempts))
            self._event(task_id, 'submitted')
            self.db.execute('COMMIT'); return task_id
        except Exception:
            self.db.execute('ROLLBACK'); raise

    def claim(self, owner: str, lease_seconds: float = 60) -> dict | None:
        if not owner or not self._valid_lease(lease_seconds): raise ValueError('invalid lease')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            now = self.clock()
            rows = self.db.execute("SELECT * FROM tasks WHERE state='running' AND lease_until<=?", (now,)).fetchall()
            for row in rows:
                state = 'blocked' if not row['retry_safe'] else ('failed' if row['attempts'] >= row['max_attempts'] else 'queued')
                self.db.execute('UPDATE tasks SET state=?,owner=NULL,lease_until=NULL,claim_token=NULL,updated=? WHERE id=?', (state,now,row['id']))
                self._event(row['id'], 'lease_expired', 'retry limit reached' if state == 'failed' else ('ambiguous result; manual review required' if state == 'blocked' else None))
            candidates = self.db.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created,id").fetchall()
            for row in candidates:
                deps = json.loads(row['dependencies'])
                states = [self.db.execute('SELECT state FROM tasks WHERE id=?',(d,)).fetchone()['state'] for d in deps]
                if any(s in ('failed','blocked','cancelled') for s in states):
                    self.db.execute("UPDATE tasks SET state='blocked',updated=? WHERE id=?", (now,row['id'])); self._event(row['id'],'blocked'); continue
                if not all(s == 'succeeded' for s in states): continue
                token = str(uuid.uuid4())
                self.db.execute("UPDATE tasks SET state='running',attempts=attempts+1,owner=?,lease_until=?,claim_token=?,updated=? WHERE id=?", (owner,now+lease_seconds,token,now,row['id']))
                self._event(row['id'],'claimed')
                result = dict(row); result.update(state='running', owner=owner, lease_until=now+lease_seconds, claim_token=token, attempts=row['attempts']+1, payload=json.loads(row['payload']), dependencies=deps, checkpoint=None if row['checkpoint'] is None else json.loads(row['checkpoint']))
                self.db.execute('COMMIT'); return result
            self.db.execute('COMMIT'); return None
        except Exception:
            self.db.execute('ROLLBACK'); raise

    def _owned(self, task_id, token):
        row = self.db.execute("SELECT * FROM tasks WHERE id=? AND state='running' AND claim_token=? AND lease_until>?", (task_id,token,self.clock())).fetchone()
        if not row: raise ValueError('claim is stale or invalid')
        return row

    def heartbeat(self, task_id, claim_token, lease_seconds=60):
        if not self._valid_lease(lease_seconds): raise ValueError('invalid lease')
        def change():
            self._owned(task_id, claim_token)
            self.db.execute('UPDATE tasks SET lease_until=?,updated=? WHERE id=? AND claim_token=?', (self.clock()+lease_seconds,self.clock(),task_id,claim_token))
            self._event(task_id,'heartbeat')
        return self._atomic(change)

    def checkpoint(self, task_id, claim_token, value):
        def change():
            self._owned(task_id, claim_token)
            self.db.execute('UPDATE tasks SET checkpoint=?,updated=? WHERE id=? AND claim_token=?', (self._json(value),self.clock(),task_id,claim_token))
            self._event(task_id,'checkpoint')
        return self._atomic(change)

    def finish(self, task_id, claim_token, *, error: str | None = None):
        def change():
            self._owned(task_id, claim_token)
            state = 'failed' if error is not None else 'succeeded'
            # Store a bounded generic error, not raw model or tool output.
            safe_error = None if error is None else 'task failed; see protected diagnostic reference'
            self.db.execute('UPDATE tasks SET state=?,error=?,owner=NULL,lease_until=NULL,claim_token=NULL,updated=? WHERE id=? AND claim_token=?', (state,safe_error,self.clock(),task_id,claim_token))
            self._event(task_id,state,safe_error)
        return self._atomic(change)

    def cancel(self, task_id):
        def change():
            row = self.db.execute('SELECT state FROM tasks WHERE id=?',(task_id,)).fetchone()
            if not row: raise KeyError(task_id)
            if row['state'] not in ('queued','running'): return False
            self.db.execute("UPDATE tasks SET state='cancelled',owner=NULL,lease_until=NULL,claim_token=NULL,updated=? WHERE id=?", (self.clock(),task_id))
            self._event(task_id,'cancelled')
            return True
        return self._atomic(change)

    def get(self, task_id):
        row = self.db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
        if not row: return None
        result = dict(row); result['payload']=json.loads(result['payload']); result['dependencies']=json.loads(result['dependencies']); result['checkpoint']=None if result['checkpoint'] is None else json.loads(result['checkpoint']); return result
