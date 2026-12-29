"""Postgres adapter for the existing transactional AgriDesk workflow.
Neon credentials stay server-side. Dedicated application schema, no unrelated tables.
"""
from contextlib import contextmanager
import re

DDL = (
    """CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,title TEXT NOT NULL,body TEXT NOT NULL,source TEXT NOT NULL,origin TEXT NOT NULL,category TEXT NOT NULL,status TEXT NOT NULL,version INTEGER NOT NULL,verified INTEGER NOT NULL,draft TEXT,created TEXT NOT NULL,assignee TEXT NOT NULL DEFAULT '',priority TEXT NOT NULL DEFAULT 'Normal',due TEXT NOT NULL DEFAULT '',notes TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS audit(id BIGSERIAL PRIMARY KEY,item_id TEXT,action TEXT,result TEXT,detail TEXT,at TEXT)""",
    """CREATE TABLE IF NOT EXISTS outbox(item_id TEXT NOT NULL,channel TEXT NOT NULL,version INTEGER,content TEXT,at TEXT,PRIMARY KEY(item_id,channel))""",
    """CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY,kind TEXT NOT NULL,reference TEXT NOT NULL,region TEXT NOT NULL,title TEXT NOT NULL,details TEXT NOT NULL,source TEXT NOT NULL,inbound TEXT NOT NULL,status TEXT NOT NULL,version INTEGER NOT NULL,created TEXT NOT NULL,receipt TEXT NOT NULL,UNIQUE(kind,reference))""",
    """CREATE TABLE IF NOT EXISTS operations_events(event_id TEXT PRIMARY KEY,payload_hash TEXT NOT NULL,record_id TEXT NOT NULL,received TEXT NOT NULL)""",
    """CREATE INDEX IF NOT EXISTS ops_kind_status_idx ON operations(kind,status)""",
    """CREATE INDEX IF NOT EXISTS audit_action_result_idx ON audit(action,result)""",
    """ALTER TABLE items ADD COLUMN IF NOT EXISTS assignee TEXT NOT NULL DEFAULT ''""",
    """ALTER TABLE items ADD COLUMN IF NOT EXISTS priority TEXT NOT NULL DEFAULT 'Normal'""",
    """ALTER TABLE items ADD COLUMN IF NOT EXISTS due TEXT NOT NULL DEFAULT ''""",
    """ALTER TABLE items ADD COLUMN IF NOT EXISTS notes TEXT NOT NULL DEFAULT ''""",
)

class PgConnection:
    """Compatibility for fixed internal SQL: positional placeholders and write lock."""
    def __init__(self, conn):
        self.conn=conn
    def execute(self, query, params=None):
        if query.strip().upper()=='BEGIN IMMEDIATE':
            # Transaction-scoped serialization preserves the SQLite write-lock semantics
            # on all server processes and PgBouncer transaction pools.
            return self.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_schema(),0))")
        if params is None:
            return self.conn.execute(query)
        return self.conn.execute(query.replace('?', '%s'), params)

class PostgresStore:
    def __init__(self, url, direct_url=None, schema='agridesk'):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import conninfo_to_dict, make_conninfo
        from psycopg.rows import dict_row
        if not re.fullmatch(r'agridesk(?:_test_[a-f0-9]{12})?', schema):
            raise ValueError('Invalid application schema')
        self.driver=psycopg; self.sql=sql; self.row_factory=dict_row
        self.url=url; self.schema=schema
        # Derive the standard Neon non-pooled host if a direct URL was not provided.
        # No credentials are printed or read from the database.
        details=conninfo_to_dict(url)
        host=details.get('host','')
        if not direct_url and host.endswith('.neon.tech') and '-pooler.' in host:
            details['host']=host.replace('-pooler.', '.', 1)
            direct_url=make_conninfo(**details)
        self.direct_url=direct_url or url
    def connect(self, direct=False):
        return self.driver.connect(self.direct_url if direct else self.url, connect_timeout=12, client_encoding='UTF8',
                                   row_factory=self.row_factory, prepare_threshold=None)
    def search_path(self, conn):
        conn.execute(self.sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(self.sql.Identifier(self.schema)))
    def migrate(self):
        # Only this application's schema is created or updated. No DROP, no public schema changes.
        with self.connect(direct=True) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(self.schema,))
            conn.execute(self.sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(self.sql.Identifier(self.schema)))
            self.search_path(conn)
            for statement in DDL:
                conn.execute(statement)
    @contextmanager
    def transaction(self):
        with self.connect() as conn:
            self.search_path(conn)
            yield PgConnection(conn)
    def cleanup_test_schema(self):
        # Limited to the isolated random schema created by a test. Never deletes app data.
        if not re.fullmatch(r'agridesk_test_[a-f0-9]{12}',self.schema):
            raise ValueError('Refusing to remove non-test schema')
        with self.connect(direct=True) as conn:
            conn.execute(self.sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(self.sql.Identifier(self.schema)))
