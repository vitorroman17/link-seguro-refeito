from __future__ import annotations
import sqlite3, json, time, os
from pathlib import Path

_DB_PATH = Path(__file__).resolve().parent / "linkseguro.db"

def init_db():
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(_DB_PATH) as con:
        con.execute("""
CREATE TABLE IF NOT EXISTS logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  ip TEXT,
  user_agent TEXT,
  input_url TEXT,
  verdict TEXT,
  score INTEGER,
  details_json TEXT
)""")
        con.commit()

def write_log(request, input_url: str, verdict: str, score: int, details: dict):
    try:
        ip  = getattr(getattr(request, "client", None), "host", None)
        ua  = request.headers.get("user-agent") if hasattr(request, "headers") else None
        doc = json.dumps(details or {}, ensure_ascii=False)
        with sqlite3.connect(_DB_PATH) as con:
            con.execute("INSERT INTO logs(ts,ip,user_agent,input_url,verdict,score,details_json) VALUES(?,?,?,?,?,?,?)",
                        (time.time(), ip, ua, input_url, verdict, int(score) if score is not None else None, doc))
            con.commit()
    except Exception as e:
        print("logdb.write_log error:", e)

def dump_last(n: int = 50):
    with sqlite3.connect(_DB_PATH) as con:
        cur = con.execute("SELECT id,ts,ip,input_url,verdict,score FROM logs ORDER BY id DESC LIMIT ?", (n,))
        return cur.fetchall()
