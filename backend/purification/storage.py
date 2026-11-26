"""Persistent samples; immutable config, resolution, property and decision history."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from .bridge import DATA, ROOT
from .chemistry import digest


def now():
    return datetime.now(timezone.utc).isoformat()


def identifier(prefix):
    return f"{prefix}-{uuid4().hex[:12]}"


class Store:
    def __init__(self, path=None):
        self.path = path or DATA / "purification.sqlite3"
        with self.connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS samples (id TEXT PRIMARY KEY, revision INTEGER, state TEXT, data TEXT, created_at TEXT, updated_at TEXT, config_id TEXT);
            CREATE TABLE IF NOT EXISTS configs (id TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE IF NOT EXISTS resolutions (id TEXT PRIMARY KEY, sample_id TEXT REFERENCES samples(id), data TEXT);
            CREATE TABLE IF NOT EXISTS compounds (id TEXT PRIMARY KEY, sample_id TEXT UNIQUE REFERENCES samples(id), data TEXT);
            CREATE TABLE IF NOT EXISTS properties (id TEXT PRIMARY KEY, sample_id TEXT REFERENCES samples(id), data TEXT);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS conditions (id TEXT PRIMARY KEY, sample_id TEXT REFERENCES samples(id), data TEXT);
            CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, sample_id TEXT REFERENCES samples(id), data TEXT);
            CREATE TABLE IF NOT EXISTS decisions (id TEXT PRIMARY KEY, sample_id TEXT REFERENCES samples(id), data TEXT);
            """)
            for table in ("configs", "resolutions", "compounds", "properties", "decisions", "conditions", "tasks"):
                for action in ("UPDATE", "DELETE"):
                    db.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT, 'append-only record'); END;")
            config = json.loads((ROOT / "config/m1.json").read_text())
            seed_id = "CFG-" + digest(config)[:12]
            # Upgrade only the previous bundled default, preserving custom configs
            # and existing samples' immutable configuration snapshots.
            previous = json.loads(json.dumps(config))
            next(phase for phase in previous['dictionaries']['mobile_phases'] if phase['id'] == 'M02')['b'] = 'Acetonitrile; ammonia addition unconfirmed'
            previous_seed_id = "CFG-" + digest(previous)[:12]
            config.update(config_version_id=seed_id)
            db.execute("INSERT OR IGNORE INTO configs VALUES (?, ?)", (seed_id, json.dumps(config)))
            db.execute("INSERT OR IGNORE INTO settings VALUES ('active_config', ?)", (seed_id,))
            db.execute("UPDATE settings SET value=? WHERE key='active_config' AND value=?", (seed_id, previous_seed_id))
            # Recognize the exact previous bundled 100 mg / 1000 µL seed.
            # Never replace a user-published configuration or a saved sample.
            previous_load_seed=json.loads(json.dumps(config))
            previous_load_seed.pop('config_version_id',None)
            for column in previous_load_seed['dictionaries']['columns']:
                column['preparative'].update(reference_load_mg=100,max_injection_uL=1000)
            previous_load_id='CFG-'+digest(previous_load_seed)[:12]
            db.execute("UPDATE settings SET value=? WHERE key='active_config' AND value=?",(seed_id,previous_load_id))
            # Publish an additive profile upgrade without changing any saved
            # sample's immutable config or replacing existing user settings.
            active_id=db.execute("SELECT value FROM settings WHERE key='active_config'").fetchone()[0]
            active=json.loads(db.execute('SELECT data FROM configs WHERE id=?',(active_id,)).fetchone()[0])
            from .prep_dictionary import with_prep_defaults
            upgraded=with_prep_defaults(active)
            if upgraded!=active:
                upgraded.pop('config_version_id',None)
                upgraded_id='CFG-'+digest(upgraded)[:12]
                upgraded['config_version_id']=upgraded_id
                db.execute('INSERT OR IGNORE INTO configs VALUES (?,?)',(upgraded_id,json.dumps(upgraded)))
                db.execute("UPDATE settings SET value=? WHERE key='active_config' AND value=?",(upgraded_id,active_id))
            for table in ('resolutions','properties','decisions','conditions','tasks'):
                db.execute(f"CREATE INDEX IF NOT EXISTS {table}_sample_idx ON {table}(sample_id)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @property
    def config_id(self):
        with self.connect() as db:
            return db.execute("SELECT value FROM settings WHERE key='active_config'").fetchone()[0]

    def config(self, config_id=None):
        with self.connect() as db:
            row = db.execute("SELECT data FROM configs WHERE id=?", (config_id or self.config_id,)).fetchone()
            if not row:
                raise HTTPException(404, "ConfigVersion not found.")
            return json.loads(row[0])

    def get(self, sample_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM samples WHERE id=?", (sample_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Sample not found.")
            result = dict(row)
            result["registration"] = json.loads(result.pop("data"))
            for table, key in [("resolutions", "resolution"), ("compounds", "compound"), ("properties", "properties"), ("conditions", "condition")]:
                record = db.execute(f"SELECT data FROM {table} WHERE sample_id=? ORDER BY rowid DESC LIMIT 1", (sample_id,)).fetchone()
                result[key] = json.loads(record[0]) if record else None
            if result["resolution"] and result["resolution"]["input_hash"] != digest(result["registration"]["inputs"]):
                result["resolution"] = None
            result["decisions"] = [json.loads(r[0]) for r in db.execute("SELECT data FROM decisions WHERE sample_id=? ORDER BY rowid", (sample_id,))]
            result["tasks"] = [json.loads(r[0]) for r in db.execute("SELECT data FROM tasks WHERE sample_id=? ORDER BY rowid", (sample_id,))]
            result["m2_decision"] = next((d for d in reversed(result["decisions"]) if d["module"] == "M2"), None)
            return result

    def list(self):
        with self.connect() as db:
            return [{"id": r["id"], "state": r["state"], "updated_at": r["updated_at"],
                     "task_name": json.loads(r["data"])["task_name"]} for r in db.execute("SELECT * FROM samples ORDER BY updated_at DESC LIMIT 100")]

    def guard(self, db, sample_id, revision, state):
        count = db.execute("UPDATE samples SET revision=revision+1, updated_at=? WHERE id=? AND revision=? AND state=?", (now(), sample_id, revision, state)).rowcount
        if count != 1:
            raise HTTPException(409, "This sample changed or is locked. Reload it before continuing.")

    def append(self, db, table, sample_id, payload):
        db.execute(f"INSERT INTO {table} VALUES (?, ?, ?)", (payload["id"], sample_id, json.dumps(payload, allow_nan=False)))

    def decision(self, db, sample_id, config_id, action, reason, output=None, error=None, module="M1", rule_ids=None, input_refs=None, engine_version="0.1.0"):
        payload = {"id": identifier("D"), "sample_id": sample_id, "module": module, "rule_ids": rule_ids if rule_ids is not None else [action],
                   "input_refs": input_refs or {"sample_id": sample_id}, "output": output or {}, "next_action": action,
                   "error_code": error, "explanation": reason, "config_version_id": config_id,
                   "engine_version": engine_version, "created_at": now()}
        self.append(db, "decisions", sample_id, payload)

    def publish_config(self, request):
        from copy import deepcopy
        from .m2 import validate_config
        config = deepcopy(request.config)
        config.pop('config_version_id', None)
        config.update(created_by=request.published_by, created_at=now(), description=request.change_reason)
        try:
            json.dumps(config, allow_nan=False)
            validate_config(config)
        except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
            raise HTTPException(422, f'Invalid M2 configuration: {exc}') from exc
        cid = 'CFG-' + digest(config)[:12]
        config['config_version_id'] = cid
        with self.connect() as db:
            changed = db.execute("UPDATE settings SET value=? WHERE key='active_config' AND value=?", (cid,request.expected_active_config_id)).rowcount
            if changed != 1:
                raise HTTPException(409, 'Active configuration changed. Reload before publishing.')
            db.execute('INSERT INTO configs VALUES (?,?)', (cid,json.dumps(config,allow_nan=False)))
        return config
