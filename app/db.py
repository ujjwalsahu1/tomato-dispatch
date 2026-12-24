from contextlib import contextmanager, closing
from pathlib import Path
from uuid import uuid4
import sqlite3
from . import config as cfg


def uid():
    return uuid4().hex


def connect():
    db = sqlite3.connect(cfg.DB_PATH, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init():
    Path(cfg.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(Path(__file__).with_name("schema.sql").read_text())


@contextmanager
def transaction(write=False):
    with closing(connect()) as db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def record(db, order_id, kind, at, rider_id=None):
    db.execute("INSERT INTO events(order_id,kind,at,rider_id) VALUES(?,?,?,?)",
               (order_id, kind, at, rider_id))
