"""Durable local state. Legacy JSON/media are imported, never rewritten or moved."""
from contextlib import contextmanager
import copy
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid
from canvases import CANVASES, FORMAT_ERROR


class Conflict(ValueError):
    pass


ACTIVE = ('queued', 'working')
TERMINAL = ('done', 'error', 'interrupted', 'cancelled')
FORMATS = tuple(CANVASES)


class Repository:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / 'clipforge.sqlite3'

    @contextmanager
    def connect(self, write=False):
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('PRAGMA busy_timeout=15000')
        try:
            if write:
                con.execute('BEGIN IMMEDIATE')
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def initialize(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.execute('PRAGMA journal_mode=WAL')
            con.executescript('''
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, document TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sources (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                    filename TEXT NOT NULL, media TEXT NOT NULL, created REAL NOT NULL,
                    parent_id TEXT, purpose TEXT NOT NULL, import_start REAL NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS clip_revisions (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                    clip_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    definition TEXT NOT NULL, created REAL NOT NULL, reason TEXT NOT NULL,
                    UNIQUE(project_id, clip_id, revision));
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id), kind TEXT NOT NULL,
                    params TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL,
                    result TEXT, error_code TEXT, created REAL NOT NULL, updated REAL NOT NULL,
                    finished REAL, attempt INTEGER NOT NULL DEFAULT 0,
                    cancel_requested INTEGER NOT NULL DEFAULT 0, worker_pid INTEGER,
                    run_token TEXT, heartbeat REAL, checkpoint TEXT NOT NULL DEFAULT '{}');
                CREATE UNIQUE INDEX IF NOT EXISTS one_project_operation
                    ON jobs(project_id) WHERE state IN ('queued','working');
                CREATE INDEX IF NOT EXISTS jobs_state_created ON jobs(state, created);
                CREATE TABLE IF NOT EXISTS exports (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                    job_id TEXT REFERENCES jobs(id), revision_id TEXT REFERENCES clip_revisions(id),
                    source_id TEXT, filename TEXT NOT NULL, state TEXT NOT NULL,
                    recipe TEXT NOT NULL, media TEXT, error TEXT, created REAL NOT NULL, finished REAL,
                    legacy INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS export_project_created ON exports(project_id, created);
                CREATE INDEX IF NOT EXISTS edit_project_clip ON clip_revisions(project_id, clip_id, revision);
                CREATE TABLE IF NOT EXISTS job_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL REFERENCES jobs(id),
                    state TEXT NOT NULL, message TEXT NOT NULL, at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS legacy_migrations (project_id TEXT PRIMARY KEY, completed REAL NOT NULL);
                PRAGMA user_version=1;
            ''')
        self.migrate_legacy()

    def project_dir(self, pid):
        if not re.fullmatch(r'[0-9a-f]{32}', pid):
            raise ValueError('Invalid project ID.')
        return self.root / pid

    def migrate_legacy(self):
        for folder in self.root.iterdir():
            if not folder.is_dir() or not re.fullmatch(r'[0-9a-f]{32}', folder.name):
                continue
            path = folder / 'project.json'
            if not path.is_file():
                continue
            with self.connect() as con:
                if con.execute('SELECT 1 FROM legacy_migrations WHERE project_id=?', (folder.name,)).fetchone():
                    continue
                existing = con.execute('SELECT document FROM projects WHERE id=?', (folder.name,)).fetchone()
            try:
                p = json.loads(existing['document']) if existing else json.loads(path.read_text(encoding='utf-8'))
                if p.get('id') != folder.name or not isinstance(p.get('clips', []), list):
                    raise ValueError('Invalid legacy project')
                if not existing:
                    self.save_project(p)
                if not p.get('source_revision') and p.get('media') and (folder / 'source.mp4').is_file():
                    self.adopt_source(p['id'], 'source.mp4', p['media'], 'legacy', p.get('import_start', 0))
                with self.connect(write=True) as con:
                    for file in folder.glob('clip-*.mp4'):
                        if re.fullmatch(r'clip-[a-f0-9]{12}\.mp4', file.name):
                            con.execute('''INSERT OR IGNORE INTO exports
                                (id,project_id,filename,state,recipe,created,legacy)
                                VALUES(?,?,?,'legacy','{}',?,1)''',
                                ('legacy-' + p['id'] + '-' + file.stem, p['id'], file.name, file.stat().st_mtime))
                    con.execute('INSERT OR REPLACE INTO legacy_migrations VALUES(?,?)', (p['id'], time.time()))
            except (OSError, ValueError, KeyError, TypeError):
                # Leave unreadable originals intact and do not pretend they migrated.
                print('Legacy project needs manual review:', folder.name, flush=True)

    @staticmethod
    def _document(con, pid):
        row = con.execute('SELECT document,version FROM projects WHERE id=?', (pid,)).fetchone()
        if not row:
            raise ValueError('Project not found.')
        return json.loads(row['document']), row['version']

    def get_project(self, pid, enriched=True):
        self.project_dir(pid)
        with self.connect() as con:
            p, version = self._document(con, pid)
            p['_version'] = version
            if not enriched:
                return p
            edits = con.execute('''SELECT c.* FROM clip_revisions c JOIN
                (SELECT clip_id,MAX(revision) revision FROM clip_revisions WHERE project_id=? GROUP BY clip_id) x
                ON c.clip_id=x.clip_id AND c.revision=x.revision WHERE c.project_id=?''', (pid, pid)).fetchall()
            latest = {r['clip_id']: r for r in edits}
            clips = []
            for candidate in p.get('clips', []):
                clip = copy.deepcopy(candidate)
                row = latest.pop(clip['id'], None)
                if row:
                    clip = json.loads(row['definition'])
                    clip.update(revision_id=row['id'], revision=row['revision'], saved=True)
                else:
                    clip.update(revision=0, saved=False)
                self._clip_source(con, p, clip)
                clips.append(clip)
            for row in latest.values():
                clip = json.loads(row['definition'])
                clip.update(revision_id=row['id'], revision=row['revision'], saved=True)
                self._clip_source(con, p, clip)
                clips.append(clip)
            p['clips'] = clips
            p['exports'] = [self._export_dict(r) for r in con.execute(
                'SELECT * FROM exports WHERE project_id=? ORDER BY created DESC', (pid,))]
            p['jobs'] = [self._job_dict(r) for r in con.execute(
                'SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC LIMIT 20', (pid,))]
            for job in p['jobs']:
                # Results can themselves contain a project. Never recursively embed history.
                for key in ('result', 'params', 'checkpoint'):
                    job.pop(key, None)
            p['active_job'] = next((j['id'] for j in p['jobs'] if j['state'] in ACTIVE), None)
            return p

    @staticmethod
    def _clip_source(con, p, clip):
        clip.setdefault('source_revision', p.get('source_revision'))
        row = con.execute('SELECT * FROM sources WHERE id=? AND project_id=?',
                          (clip.get('source_revision'), p['id'])).fetchone()
        if row:
            clip['source_file'] = row['filename']
            clip['source_duration'] = json.loads(row['media'])['duration']
        else:
            clip['source_file'] = p.get('source_file', 'source.mp4')
            clip['source_duration'] = (p.get('media') or {}).get('duration', 0)
        clip.setdefault('format', 'landscape')

    def list_projects(self):
        with self.connect() as con:
            rows = con.execute('SELECT document FROM projects ORDER BY updated DESC LIMIT 100').fetchall()
            output = []
            for row in rows:
                p = json.loads(row['document'])
                p.pop('activity', None)
                output.append(p)
            return output

    def save_project(self, p, job=None):
        pid = p['id']
        self.project_dir(pid).mkdir(exist_ok=True)
        document = copy.deepcopy(p)
        for key in ('_version', 'exports', 'jobs', 'active_job'):
            document.pop(key, None)
        for c in document.get('clips', []):
            c.setdefault('source_revision', document.get('source_revision'))
        with self.connect(write=True) as con:
            self._check_owner(con, job)
            con.execute('''INSERT INTO projects(id,document,updated) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET document=excluded.document,
                version=projects.version+1, updated=excluded.updated''', (pid, json.dumps(document), time.time()))

    def adopt_source(self, pid, filename, media, purpose, import_start=0, updates=None, job=None, preserve_edits=False):
        """File is already durable under a new name; publish the reference atomically."""
        if not re.fullmatch(r'source(?:-[a-f0-9]{32})?\.mp4', filename):
            raise ValueError('Invalid source filename.')
        if not (self.project_dir(pid) / filename).is_file():
            raise ValueError('Prepared source is missing.')
        source_id, now = uuid.uuid4().hex, time.time()
        with self.connect(write=True) as con:
            self._check_owner(con, job)
            p, _ = self._document(con, pid)
            parent = p.get('source_revision')
            con.execute('''INSERT INTO sources VALUES(?,?,?,?,?,?,?,?)''',
                (source_id, pid, filename, json.dumps(media), now, parent, purpose, import_start))
            p.update(updates or {})
            p.update(media=media, source_file=filename, source_revision=source_id,
                     media_revision=source_id, import_start=import_start, import_error=None)
            if not preserve_edits and purpose != 'legacy':
                p.update(clips=[], activity=[], mode=None)
            else:
                for c in p.get('clips', []):
                    c['source_revision'] = source_id
            if preserve_edits:
                rows = con.execute('''SELECT c.* FROM clip_revisions c JOIN
                    (SELECT clip_id,MAX(revision) revision FROM clip_revisions WHERE project_id=? GROUP BY clip_id) x
                    ON c.clip_id=x.clip_id AND c.revision=x.revision WHERE c.project_id=?''', (pid, pid)).fetchall()
                for row in rows:
                    definition = json.loads(row['definition'])
                    if definition.get('source_revision') == parent:
                        definition['source_revision'] = source_id
                        con.execute('INSERT INTO clip_revisions VALUES(?,?,?,?,?,?,?)',
                            (uuid.uuid4().hex, pid, row['clip_id'], row['revision'] + 1,
                             json.dumps(definition), now, 'Original audio restored'))
            con.execute('UPDATE projects SET document=?,version=version+1,updated=? WHERE id=?',
                        (json.dumps(p), now, pid))
            if job:
                jid, token = job
                checkpoint = self._checkpoint(con, jid)
                checkpoint.update(source_revision=source_id, prepared=True)
                con.execute('UPDATE jobs SET checkpoint=? WHERE id=? AND run_token=?',
                            (json.dumps(checkpoint), jid, token))
        return self.get_project(pid, enriched=False)

    def source(self, pid, source_id=None):
        with self.connect() as con:
            if source_id is None:
                p, _ = self._document(con, pid)
                source_id = p.get('source_revision')
            row = con.execute('SELECT * FROM sources WHERE id=? AND project_id=?', (source_id, pid)).fetchone()
            if not row:
                raise ValueError('Source version not found.')
            value = dict(row)
            value['media'] = json.loads(value['media'])
            return value

    def save_edit(self, pid, clip_id, values):
        p = self.get_project(pid)
        base = next((c for c in p['clips'] if c['id'] == clip_id), None)
        if not base:
            raise ValueError('Clip not found.')
        source = self.source(pid, base.get('source_revision'))
        start, end = float(values['start']), float(values['end'])
        import math
        if not all(map(math.isfinite, (start, end))) or start < 0 or end > source['media']['duration'] or not 1 <= end - start <= 180:
            raise ValueError('Choose 1–180 seconds inside the source video.')
        style = values.get('format', base.get('format', 'landscape'))
        if style not in FORMATS:
            raise ValueError(FORMAT_ERROR)
        definition = {k: v for k, v in base.items() if k not in
            ('revision_id', 'revision', 'saved', 'source_file', 'source_duration')}
        definition.update(start=round(start, 3), end=round(end, 3), format=style,
                          source_revision=source['id'])
        with self.connect(write=True) as con:
            old = con.execute('SELECT * FROM clip_revisions WHERE project_id=? AND clip_id=? ORDER BY revision DESC LIMIT 1',
                              (pid, clip_id)).fetchone()
            expected = int(values.get('expected_revision', 0))
            revision = old['revision'] if old else 0
            if expected != revision:
                raise Conflict('This clip was edited in another tab. Reopen it before saving.')
            if old and json.loads(old['definition']) == definition:
                return dict(id=old['id'], revision=revision, clip=definition)
            rid = uuid.uuid4().hex
            con.execute('INSERT INTO clip_revisions VALUES(?,?,?,?,?,?,?)',
                (rid, pid, clip_id, revision + 1, json.dumps(definition), time.time(), 'Saved edit'))
            return dict(id=rid, revision=revision + 1, clip=definition)

    def export_recipe(self, pid, options):
        p = self.get_project(pid)
        rid = options.get('revision_id')
        if rid:
            with self.connect() as con:
                row = con.execute('SELECT * FROM clip_revisions WHERE id=? AND project_id=?', (rid, pid)).fetchone()
                if not row:
                    raise ValueError('Saved edit revision not found.')
                definition = json.loads(row['definition'])
                definition['revision_id'] = rid
        else:
            definition = dict(start=options.get('start'), end=options.get('end'),
                format=options.get('format', 'landscape'), source_revision=p.get('source_revision'),
                title='Manual clip', id=options.get('clip_id'))
        source = self.source(pid, definition.get('source_revision'))
        definition.update(source_file=source['filename'], source_media=source['media'],
                          source_kind=p.get('source_kind'))
        return definition

    @staticmethod
    def _check_owner(con, job):
        if not job:
            return
        jid, token = job
        row = con.execute('SELECT state,cancel_requested,run_token FROM jobs WHERE id=?', (jid,)).fetchone()
        if not row or row['state'] != 'working' or row['run_token'] != token or row['cancel_requested']:
            raise Conflict('The job no longer owns this operation.')

    @staticmethod
    def _checkpoint(con, jid):
        row = con.execute('SELECT checkpoint FROM jobs WHERE id=?', (jid,)).fetchone()
        return json.loads(row['checkpoint']) if row else {}

    def enqueue(self, kind, params, pid=None, recipe=None, upload_pid=None):
        jid, now = uuid.uuid4().hex, time.time()
        state = 'working' if kind == 'upload' else 'queued'
        token = uuid.uuid4().hex if kind == 'upload' else None
        if recipe:
            params = dict(params)
            export_id = uuid.uuid4().hex[:12]
            params['_export_id'] = export_id
        try:
            with self.connect(write=True) as con:
                if pid:
                    self._document(con, pid)
                con.execute('''INSERT INTO jobs
                    (id,project_id,kind,params,state,stage,message,created,updated,run_token,worker_pid,heartbeat)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (jid, pid, kind, json.dumps(params), state, 'receiving' if kind == 'upload' else 'queued',
                     'Receiving video' if kind == 'upload' else 'Waiting for the local worker',
                     now, now, token, upload_pid, now if kind == 'upload' else None))
                con.execute('INSERT INTO job_events(job_id,state,message,at) VALUES(?,?,?,?)', (jid, state, 'Created', now))
                if recipe:
                    con.execute('''INSERT INTO exports
                        (id,project_id,job_id,revision_id,source_id,filename,state,recipe,created)
                        VALUES(?,?,?,?,?,?,'queued',?,?)''',
                        (export_id, pid, jid, recipe.get('revision_id'), recipe.get('source_revision'),
                         f'clip-{export_id}.mp4', json.dumps(recipe), now))
            return self.get_job(jid)
        except sqlite3.IntegrityError as exc:
            raise Conflict('This project already has an active operation. Wait or cancel it first.') from exc

    @staticmethod
    def _job_dict(row):
        job = dict(row)
        for key in ('params', 'result', 'checkpoint'):
            job[key] = json.loads(job[key]) if job.get(key) else ({} if key != 'result' else None)
        # Ownership token is internal and never needed by the browser.
        job.pop('run_token', None)
        return job

    def get_job(self, jid, internal=False):
        with self.connect() as con:
            row = con.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
            if not row:
                raise ValueError('Job not found.')
            job = self._job_dict(row)
            if internal:
                job['run_token'] = row['run_token']
            return job

    def list_jobs(self, states=None):
        with self.connect() as con:
            if states:
                marks = ','.join('?' for _ in states)
                rows = con.execute(f'SELECT * FROM jobs WHERE state IN ({marks}) ORDER BY created', tuple(states))
            else:
                rows = con.execute('SELECT * FROM jobs ORDER BY created DESC LIMIT 100')
            return [self._job_dict(r) for r in rows]

    def claim(self):
        with self.connect(write=True) as con:
            if con.execute("SELECT 1 FROM jobs WHERE state='working' AND kind!='upload'").fetchone():
                return None
            row = con.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:
                return None
            token, now = uuid.uuid4().hex, time.time()
            con.execute("""UPDATE jobs SET state='working',stage='starting',message='Starting local worker',
                run_token=?,heartbeat=?,updated=?,attempt=attempt+1 WHERE id=?""", (token, now, now, row['id']))
            con.execute('INSERT INTO job_events(job_id,state,message,at) VALUES(?,?,?,?)',
                        (row['id'], 'working', 'Attempt started', now))
            return row['id'], token

    def update_job(self, jid, token=None, **values):
        allowed = {'stage', 'progress', 'message', 'worker_pid', 'heartbeat', 'checkpoint'}
        if not set(values).issubset(allowed):
            raise ValueError('Invalid job update.')
        with self.connect(write=True) as con:
            self._check_owner(con, (jid, token) if token else None)
            if 'checkpoint' in values:
                checkpoint = self._checkpoint(con, jid)
                checkpoint.update(values['checkpoint'])
                values['checkpoint'] = json.dumps(checkpoint)
            values['updated'] = time.time()
            assignments = ','.join(k + '=?' for k in values)
            con.execute(f'UPDATE jobs SET {assignments} WHERE id=?', (*values.values(), jid))

    def finish_job(self, jid, state, message, result=None, error_code=None, token=None):
        if state not in TERMINAL:
            raise ValueError('Invalid terminal state.')
        with self.connect(write=True) as con:
            row = con.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
            if not row or row['state'] in TERMINAL:
                return
            if token and row['run_token'] != token:
                raise Conflict('Stale worker result ignored.')
            if row['cancel_requested']:
                state, message, result, error_code = 'cancelled', 'Cancelled; completed source versions and saved edits were kept.', None, 'CANCELLED'
            now = time.time()
            con.execute('''UPDATE jobs SET state=?,stage=?,message=?,result=?,error_code=?,
                progress=?,finished=?,updated=? WHERE id=?''',
                (state, state, message, json.dumps(result) if result is not None else None,
                 error_code, 100 if state == 'done' else row['progress'], now, now, jid))
            if state != 'done':
                con.execute('UPDATE exports SET state=?,error=?,finished=? WHERE job_id=?', (state, message, now, jid))
            con.execute('INSERT INTO job_events(job_id,state,message,at) VALUES(?,?,?,?)', (jid, state, message, now))

    def cancel(self, jid):
        with self.connect(write=True) as con:
            row = con.execute('SELECT state FROM jobs WHERE id=?', (jid,)).fetchone()
            if not row:
                raise ValueError('Job not found.')
            if row['state'] in ACTIVE:
                con.execute("UPDATE jobs SET cancel_requested=1,message='Cancelling safely',updated=? WHERE id=?", (time.time(), jid))
        job = self.get_job(jid)
        if job['state'] == 'queued':
            self.finish_job(jid, 'cancelled', 'Cancelled')
        return self.get_job(jid)

    def retry(self, jid):
        try:
            with self.connect(write=True) as con:
                row = con.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
                if not row or row['state'] not in ('error', 'interrupted', 'cancelled') or row['kind'] == 'upload':
                    raise ValueError('Only failed, interrupted or cancelled processing jobs can be retried. Interrupted uploads must be selected again.')
                con.execute("""UPDATE jobs SET state='queued',stage='queued',progress=0,cancel_requested=0,
                    run_token=NULL,worker_pid=NULL,heartbeat=NULL,finished=NULL,error_code=NULL,result=NULL,
                    message='Queued for retry from the last safe checkpoint',updated=? WHERE id=?""", (time.time(), jid))
                con.execute("UPDATE exports SET state='queued',error=NULL,finished=NULL WHERE job_id=?", (jid,))
                con.execute('INSERT INTO job_events(job_id,state,message,at) VALUES(?,?,?,?)', (jid, 'queued', 'Retry requested', time.time()))
        except sqlite3.IntegrityError as exc:
            raise Conflict('This project already has another active operation.') from exc
        return self.get_job(jid)

    @staticmethod
    def _export_dict(row):
        value = dict(row)
        for key in ('recipe', 'media'):
            value[key] = json.loads(value[key]) if value.get(key) else None
        value['url'] = f'/media/{value["project_id"]}/{value["filename"]}'
        return value

    def export_for_job(self, jid):
        with self.connect() as con:
            row = con.execute('SELECT * FROM exports WHERE job_id=?', (jid,)).fetchone()
            if not row:
                raise ValueError('Export record not found.')
            return self._export_dict(row)

    def complete_export(self, jid, token, media):
        with self.connect(write=True) as con:
            self._check_owner(con, (jid, token) if token else None)
            con.execute("UPDATE exports SET state='ready',media=?,error=NULL,finished=? WHERE job_id=?",
                        (json.dumps(media), time.time(), jid))

    def events(self, jid):
        with self.connect() as con:
            return [dict(r) for r in con.execute('SELECT state,message,at FROM job_events WHERE job_id=? ORDER BY seq', (jid,))]
