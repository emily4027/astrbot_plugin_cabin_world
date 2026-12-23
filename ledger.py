"""小屋世界唯一帳本。呼叫端以同一交易完成關聯寫入。"""

from contextlib import closing, contextmanager
from datetime import date, timedelta
from .local_time import local_time
import json
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, t REAL NOT NULL, day TEXT NOT NULL,
    kind TEXT NOT NULL, amount INTEGER NOT NULL, item TEXT NOT NULL, note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ledger_day ON ledger(day);
CREATE TABLE IF NOT EXISTS inventory (
    item TEXT PRIMARY KEY, quantity INTEGER NOT NULL CHECK(quantity > 0)
);
CREATE TABLE IF NOT EXISTS placements (
    slot TEXT PRIMARY KEY, item TEXT NOT NULL UNIQUE REFERENCES inventory(item)
);
CREATE TABLE IF NOT EXISTS shifts (
    key TEXT PRIMARY KEY, day TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, ends_at REAL NOT NULL,
    use TEXT NOT NULL, planned INTEGER NOT NULL CHECK(planned > 0), worked INTEGER NOT NULL DEFAULT 0,
    last_minute INTEGER NOT NULL, wage INTEGER, result TEXT, care TEXT
);
CREATE INDEX IF NOT EXISTS shifts_day ON shifts(day);
CREATE TABLE IF NOT EXISTS catches (
    key TEXT PRIMARY KEY, day TEXT NOT NULL, disposition TEXT NOT NULL
        CHECK(disposition IN ('sell', 'eat', 'keep', 'discard')),
    fish TEXT NOT NULL, shift_key TEXT REFERENCES shifts(key)
);
CREATE TABLE IF NOT EXISTS bucket (
    key TEXT PRIMARY KEY, day TEXT NOT NULL, fish TEXT NOT NULL,
    disposition TEXT NOT NULL DEFAULT 'pending'
        CHECK(disposition IN ('pending', 'sell', 'eat', 'keep')),
    decided_day TEXT
);
CREATE INDEX IF NOT EXISTS bucket_disposition ON bucket(disposition, day);
CREATE TABLE IF NOT EXISTS dex (
    kind TEXT NOT NULL, item TEXT NOT NULL, first_day TEXT NOT NULL, PRIMARY KEY(kind, item)
);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
    day TEXT PRIMARY KEY, t REAL NOT NULL, opening INTEGER NOT NULL,
    income INTEGER NOT NULL, spending INTEGER NOT NULL, closing INTEGER NOT NULL,
    minimum INTEGER NOT NULL, ok INTEGER NOT NULL
);
"""


def day_key(now):
    return local_time(now).date().isoformat()


def pack(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class Ledger:
    def __init__(self, path, now, opening):
        self.path = path
        with self.connect(write=True) as conn:
            for statement in SCHEMA.strip().split(";"):
                if statement.strip():
                    conn.execute(statement)
            self.post(conn, "open", now, "open", opening)

    @contextmanager
    def connect(self, *, write=False):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn

    @staticmethod
    def get(conn, key, default=None):
        row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def put(conn, key, value):
        conn.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, pack(value)))

    @staticmethod
    def balance(conn):
        return conn.execute("SELECT COALESCE(SUM(amount), 0) FROM ledger").fetchone()[0]

    @staticmethod
    def entry(conn, key):
        return conn.execute("SELECT * FROM ledger WHERE key=?", (key,)).fetchone()

    def post(self, conn, key, now, kind, amount=0, item="", note=""):
        if self.entry(conn, key):
            return False
        if amount < 0 and self.balance(conn) + amount < 0:
            raise ValueError("餘額不足")
        day = day_key(now)
        conn.execute("INSERT INTO ledger(key,t,day,kind,amount,item,note) VALUES (?,?,?,?,?,?,?)",
                     (key, now, day, kind, amount, item, note))
        # 換區回到已結帳的日期時，依序重算受影響的日結，不動原始交易。
        for row in conn.execute("SELECT day FROM audit WHERE day>=? ORDER BY day", (day,)).fetchall():
            self._audit(conn, now, row[0])
        return True

    def reject(self, conn, now, field, reason):
        self.post(conn, f"pick_rejected:{day_key(now)}:{field}:{reason}", now, "pick_rejected", note=reason)

    @staticmethod
    def discover(conn, kind, item, day):
        conn.execute("INSERT OR IGNORE INTO dex VALUES (?, ?, ?)", (kind, item, day))

    @staticmethod
    def holdings(conn):
        inventory = dict(conn.execute("SELECT item, quantity FROM inventory ORDER BY item"))
        placements = dict(conn.execute("SELECT slot, item FROM placements ORDER BY slot"))
        return inventory, placements

    @staticmethod
    def add_item(conn, code, slot):
        conn.execute("INSERT INTO inventory VALUES (?, 1) ON CONFLICT(item) DO UPDATE SET quantity=quantity+1",
                     (code,))
        if slot:
            conn.execute("INSERT INTO placements VALUES (?, ?)", (slot, code))

    def audit_due(self, conn, now):
        local = local_time(now)
        if local.hour == 0 and local.minute < 5:
            return None
        day = (local.date() - timedelta(days=1)).isoformat()
        if conn.execute("SELECT 1 FROM audit WHERE day=?", (day,)).fetchone():
            return None
        if self.entry(conn, "open")["day"] > day:
            return None
        return self._audit(conn, now, day)

    @staticmethod
    def _audit(conn, now, day):
        prior = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        previous = conn.execute("SELECT closing FROM audit WHERE day=?", (prior,)).fetchone()
        actual_opening = conn.execute("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE day < ?",
                                      (day,)).fetchone()[0]
        opening = previous[0] if previous else actual_opening
        income, spending = conn.execute("""
            SELECT COALESCE(SUM(MAX(amount, 0)),0), COALESCE(SUM(-MIN(amount,0)),0)
            FROM ledger WHERE day=?
        """, (day,)).fetchone()
        closing, minimum = conn.execute("""
            SELECT COALESCE(MAX(CASE WHEN row = 1 THEN balance END), 0), COALESCE(MIN(balance), 0)
            FROM (SELECT SUM(amount) OVER (ORDER BY id) AS balance,
                         ROW_NUMBER() OVER (ORDER BY id DESC) AS row
                  FROM ledger WHERE day <= ?)
        """, (day,)).fetchone()
        ok = opening == actual_opening and opening + income - spending == closing and minimum >= 0
        conn.execute("INSERT OR REPLACE INTO audit VALUES (?,?,?,?,?,?,?,?)",
                     (day, now, opening, income, spending, closing, minimum, ok))
        return ok
