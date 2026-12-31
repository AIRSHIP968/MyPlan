import json
from widget_options import defaults as widget_defaults
from contextlib import nullcontext
import sqlite3

DEFAULT = dict(before="4320,1440,180,30", start=True, end=True, interval=120,
               sound=True, opacity=90, floating=False, widget_layer='底层',
               widget_mode='卡片', widget_scope='未完成', widget_roots=False,
               widget_fields=['时间','状态'],widget_tree=widget_defaults())


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS events(task TEXT, stamp INTEGER, reason TEXT,
            pending INTEGER, PRIMARY KEY(task,stamp));
        CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, body TEXT);
        """)
        row = self.db.execute("SELECT body FROM settings WHERE id=1").fetchone()
        self.cfg = {**DEFAULT, **(json.loads(row[0]) if row else {})}

    def settings(self, **kw):
        self.cfg.update(kw)
        with self.db:
            self.db.execute("REPLACE INTO settings VALUES(1,?)", (json.dumps(self.cfg),))

    def tasks(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT body FROM tasks")]

    def save(self, t, reset=False, nested=False):
        with nullcontext() if nested else self.db:
            if reset:
                self.db.execute("DELETE FROM events WHERE task=?", (t['id'],))
            if t['done'] or t['paused'] or t['later']:
                self.ack(t)
            self.db.execute("REPLACE INTO tasks VALUES(?,?)", (t['id'], json.dumps(t)))

    def delete(self, t):
        with self.db:
            for child in self.tasks():
                if child.get('parent') == t['id']:
                    child.pop('parent')
                    self.save(child, nested=True)
            for sql in ("DELETE FROM tasks WHERE id=?", "DELETE FROM events WHERE task=?"):
                self.db.execute(sql, (t['id'],))

    def ack(self, t):
        self.db.execute("UPDATE events SET pending=0 WHERE task=? AND pending=1", (t['id'],))

    def event(self, t):
        return self.db.execute("SELECT stamp,reason,pending FROM events WHERE task=? ORDER BY stamp DESC LIMIT 1",
                               (t['id'],)).fetchone()

    def record(self, t, stamp, reason):
        with self.db:
            self.ack(t)
            self.db.execute("INSERT INTO events VALUES(?,?,?,1)", (t['id'], stamp, reason))
            if t['later']:
                t['later'] = 0
                self.save(t, nested=True)


