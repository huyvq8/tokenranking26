"""
SQLite persistence: OHLCV cache, scan snapshots, ranked_watchlists (spec §13).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS symbols (
  symbol TEXT PRIMARY KEY,
  market_type TEXT,
  base_asset TEXT,
  quote_asset TEXT,
  status TEXT,
  onboard_date_ms INTEGER,
  updated_at REAL
);

CREATE TABLE IF NOT EXISTS ohlcv (
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,
  ts_ms INTEGER NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL,
  PRIMARY KEY (symbol, timeframe, ts_ms)
);

CREATE INDEX IF NOT EXISTS idx_ohlcv_sym_tf ON ohlcv(symbol, timeframe);

CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  scan_time TEXT NOT NULL,
  meta_json TEXT
);

CREATE TABLE IF NOT EXISTS opportunity_scores (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  scan_id INTEGER NOT NULL,
  symbol TEXT NOT NULL,
  trendability REAL,
  tradeability REAL,
  setup_readiness REAL,
  final_score REAL,
  manipulation_penalty REAL,
  event_penalty REAL,
  recommended_strategy TEXT,
  regime TEXT,
  regime_detail TEXT,
  token_type TEXT,
  profile_json TEXT,
  behavior_json TEXT,
  funding_rate REAL,
  FOREIGN KEY (scan_id) REFERENCES scans(id)
);

CREATE TABLE IF NOT EXISTS ranked_watchlists (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  scan_id INTEGER NOT NULL,
  list_type TEXT NOT NULL,
  rank INTEGER NOT NULL,
  symbol TEXT NOT NULL,
  score REAL,
  extra_json TEXT,
  FOREIGN KEY (scan_id) REFERENCES scans(id)
);
"""


def default_db_path() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "ranking.db"


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(db_path) if db_path else default_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=60)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def upsert_symbol_row(
    conn: sqlite3.Connection,
    symbol: str,
    market_type: str,
    base_asset: str,
    quote_asset: str,
    status: str,
    onboard_date_ms: int | None,
) -> None:
    now = time.time()
    conn.execute(
        """INSERT INTO symbols(symbol, market_type, base_asset, quote_asset, status, onboard_date_ms, updated_at)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(symbol) DO UPDATE SET
             market_type=excluded.market_type,
             base_asset=excluded.base_asset,
             quote_asset=excluded.quote_asset,
             status=excluded.status,
             onboard_date_ms=COALESCE(excluded.onboard_date_ms, symbols.onboard_date_ms),
             updated_at=excluded.updated_at""",
        (symbol, market_type, base_asset, quote_asset, status, onboard_date_ms, now),
    )


def upsert_ohlcv_rows(
    conn: sqlite3.Connection,
    symbol: str,
    timeframe: str,
    rows: list[tuple[int, float, float, float, float, float]],
) -> None:
    """rows: (ts_ms, o, h, l, c, v)"""
    conn.executemany(
        """INSERT INTO ohlcv(symbol, timeframe, ts_ms, open, high, low, close, volume)
           VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(symbol, timeframe, ts_ms) DO UPDATE SET
             open=excluded.open, high=excluded.high, low=excluded.low,
             close=excluded.close, volume=excluded.volume""",
        [(symbol, timeframe, r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows],
    )


def count_ohlcv(conn: sqlite3.Connection, symbol: str, timeframe: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM ohlcv WHERE symbol=? AND timeframe=?",
        (symbol, timeframe),
    ).fetchone()
    return int(row["c"]) if row else 0


def load_ohlcv(
    conn: sqlite3.Connection,
    symbol: str,
    timeframe: str,
    limit: int = 500,
) -> list[dict[str, Any]]:
    cur = conn.execute(
        """SELECT ts_ms, open, high, low, close, volume FROM ohlcv
           WHERE symbol=? AND timeframe=? ORDER BY ts_ms DESC LIMIT ?""",
        (symbol, timeframe, limit),
    )
    rows = [dict(r) for r in cur.fetchall()]
    rows.reverse()
    return rows


def insert_scan(conn: sqlite3.Connection, meta: dict) -> int:
    conn.execute(
        "INSERT INTO scans(scan_time, meta_json) VALUES(?,?)",
        (meta.get("scan_time", ""), json.dumps(meta, ensure_ascii=False)),
    )
    conn.commit()
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def insert_opportunity_score(
    conn: sqlite3.Connection,
    scan_id: int,
    row: dict[str, Any],
) -> None:
    conn.execute(
        """INSERT INTO opportunity_scores(
           scan_id, symbol, trendability, tradeability, setup_readiness, final_score,
           manipulation_penalty, event_penalty, recommended_strategy, regime, regime_detail,
           token_type, profile_json, behavior_json, funding_rate)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            scan_id,
            row["symbol"],
            row.get("trendability_score"),
            row.get("tradeability_score"),
            row.get("setup_readiness_score"),
            row.get("final_score"),
            row.get("manipulation_penalty", 0),
            row.get("event_penalty", 0),
            row.get("recommended_strategy"),
            row.get("regime"),
            row.get("regime_detail"),
            row.get("token_type"),
            row.get("profile_json"),
            row.get("behavior_json"),
            row.get("funding_rate"),
        ),
    )


def insert_watchlist_rows(
    conn: sqlite3.Connection,
    scan_id: int,
    list_type: str,
    entries: list[dict[str, Any]],
) -> None:
    for e in entries:
        conn.execute(
            """INSERT INTO ranked_watchlists(scan_id, list_type, rank, symbol, score, extra_json)
               VALUES(?,?,?,?,?,?)""",
            (
                scan_id,
                list_type,
                e["rank"],
                e["symbol"],
                e.get("score"),
                json.dumps(e.get("extra", {}), ensure_ascii=False),
            ),
        )
