"""Local, per-server measurements. Times are Unix seconds, displayed in local time."""
from contextlib import closing
from pathlib import Path
import datetime
import sqlite3

DB = Path.home() / "Library/Application Support/Mullvad Server Finder/results.sqlite3"


def open_db():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    DB.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(DB)
    db.execute("""CREATE TABLE IF NOT EXISTS results (
        kind TEXT, name TEXT, measured REAL, ip TEXT, value REAL, replies INTEGER, route TEXT,
        PRIMARY KEY (kind,name))""")
    return db


def save(rows):
    with closing(open_db()) as db, db:
        db.executemany("""INSERT INTO results VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(kind,name) DO UPDATE SET
            measured=excluded.measured,ip=excluded.ip,value=excluded.value,
            replies=excluded.replies,route=excluded.route
            WHERE excluded.measured >= results.measured""", rows)


def save_speed(name, rate, when, ip):
    save([("speed", name, when, ip, rate, None, name)])


def load():
    with closing(open_db()) as db:
        return db.execute("SELECT kind,name,measured,ip,value,replies,route FROM results").fetchall()


def local_time(timestamp):
    return datetime.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def match(saved, current):
    if not saved or not current:
        return "Unknown"
    return "Same IP" if saved == current else "Different IP"


def remember_download(node, rate, when, ip):
    # Preserve the footer's three most recent manual tests, including direct routes.
    with closing(open_db()) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS recent (measured REAL, name TEXT, value REAL, ip TEXT)")
        db.execute("INSERT INTO recent VALUES(?,?,?,?)", (when, node.name, rate, ip))
        db.execute("DELETE FROM recent WHERE rowid NOT IN (SELECT rowid FROM recent ORDER BY measured DESC LIMIT 3)")
        if node.mullvad:
            db.execute("INSERT OR REPLACE INTO results VALUES('speed',?,?,?,?,NULL,?)",
                       (node.name, when, ip, rate, node.name))


def recent():
    with closing(open_db()) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS recent (measured REAL, name TEXT, value REAL, ip TEXT)")
        return db.execute("SELECT measured,name,value,ip FROM recent ORDER BY measured DESC LIMIT 3").fetchall()
