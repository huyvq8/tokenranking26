"""
Token Opportunity Ranking Engine — API & Dashboard.
Chạy trên port riêng (mặc định 8502).
"""
from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

# Allow running from TradeAuto root or from token_ranking/
_root = Path(__file__).resolve().parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import json
from datetime import datetime
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from engine.pipeline import run_pipeline, load_config
from engine.opportunity_ranker import OpportunityRow
from engine.watchlist_builder import WatchlistEntry

app = FastAPI(title="Token Opportunity Ranking Engine", version="1.0")

# Cache result; refresh via GET /api/refresh
_cached: dict[str, Any] = {"scored": [], "watchlists": {}, "candidates": [], "at": None}


def _ensure_cache() -> None:
    if _cached["at"] is not None:
        return
    try:
        scored, watchlists, candidates = run_pipeline()
        _cached["scored"] = scored
        _cached["watchlists"] = watchlists
        _cached["candidates"] = candidates
        _cached["at"] = datetime.utcnow().isoformat()
    except Exception:
        _cached["scored"] = []
        _cached["watchlists"] = {}
        _cached["candidates"] = []
        _cached["at"] = datetime.utcnow().isoformat()


def _row_to_dict(r: OpportunityRow) -> dict:
    d = r.to_api_dict()
    d.pop("features_debug", None)
    return d


def _entry_to_dict(e: WatchlistEntry) -> dict:
    return {
        "list_type": e.list_type,
        "rank": e.rank,
        "symbol": e.symbol,
        "base_asset": e.base_asset,
        "score": e.score,
        "strategy": e.strategy,
        "regime": e.regime,
        "regime_detail": e.regime_detail,
        "token_type": e.token_type,
        "shortability": e.shortability,
        "hedge_policy": e.hedge_policy,
        "change_24h": e.change_24h,
        "volume_24h": e.volume_24h,
        "price": e.price,
    }


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "token-opportunity-ranking"}


@app.post("/api/refresh")
@app.get("/api/refresh")
def refresh():
    """Reload universe, score, and rebuild watchlists."""
    global _cached
    try:
        scored, watchlists, candidates = run_pipeline()
        _cached["scored"] = scored
        _cached["watchlists"] = watchlists
        _cached["candidates"] = candidates
        _cached["at"] = datetime.utcnow().isoformat()
        return {
            "ok": True,
            "scored_count": len(scored),
            "candidates_count": len(candidates),
            "at": _cached["at"],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/rankings")
def get_rankings():
    """Full scored list (top by final_score)."""
    _ensure_cache()
    scored = _cached["scored"]
    top = sorted(scored, key=lambda x: x.final_score, reverse=True)[:100]
    return {
        "at": _cached["at"],
        "count": len(scored),
        "rankings": [_row_to_dict(r) for r in top],
    }


@app.get("/api/watchlists")
def get_watchlists():
    """All watchlists by strategy type."""
    _ensure_cache()
    wl = _cached["watchlists"]
    return {
        "at": _cached["at"],
        "watchlists": {
            k: [_entry_to_dict(e) for e in v]
            for k, v in wl.items()
        },
    }


@app.get("/api/candidates")
def get_candidates():
    """Top deduplicated candidates for Strategy Router / execution (also written to out/latest_candidates.json)."""
    _ensure_cache()
    return {"at": _cached["at"], "candidates": _cached.get("candidates", [])}


@app.get("/api/watchlists/{list_type}")
def get_watchlist(list_type: str):
    """One watchlist: trend_long, breakout, pullback, short, low_risk, high_liquidity."""
    _ensure_cache()
    wl = _cached["watchlists"]
    if list_type not in wl:
        return {"at": _cached["at"], "list_type": list_type, "entries": []}
    return {
        "at": _cached["at"],
        "list_type": list_type,
        "entries": [_entry_to_dict(e) for e in wl[list_type]],
    }


# Dashboard HTML
DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Token Opportunity Ranking — Dashboard</title>
  <style>
    :root {
      --bg: #0f0f14;
      --card: #1a1a22;
      --border: #2a2a36;
      --text: #e8e8ed;
      --muted: #8888a0;
      --accent: #00d4aa;
      --accent2: #7c3aed;
      --green: #22c55e;
      --red: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      font-family: 'Segoe UI', system-ui, sans-serif;
      background: var(--bg);
      color: var(--text);
      margin: 0;
      padding: 24px;
      line-height: 1.5;
    }
    h1 {
      font-size: 1.75rem;
      margin: 0 0 8px 0;
      background: linear-gradient(135deg, var(--accent), var(--accent2));
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      background-clip: text;
    }
    .sub {
      color: var(--muted);
      margin-bottom: 24px;
    }
    .refresh {
      display: inline-block;
      padding: 10px 20px;
      background: var(--accent);
      color: var(--bg);
      border: none;
      border-radius: 8px;
      font-weight: 600;
      cursor: pointer;
      margin-bottom: 24px;
    }
    .refresh:hover { opacity: 0.9; }
    .refresh:disabled { opacity: 0.6; cursor: not-allowed; }
    .tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 16px;
    }
    .tab {
      padding: 8px 16px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      color: var(--text);
      cursor: pointer;
      text-decoration: none;
    }
    .tab:hover, .tab.active { border-color: var(--accent); color: var(--accent); }
    section {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
      margin-bottom: 24px;
    }
    section h2 {
      margin: 0 0 16px 0;
      font-size: 1.15rem;
      color: var(--muted);
    }
    table {
      width: 100%;
      border-collapse: collapse;
    }
    th, td {
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
    }
    th { color: var(--muted); font-weight: 600; }
    .pos { color: var(--green); }
    .neg { color: var(--red); }
    .num { font-variant-numeric: tabular-nums; }
    .meta { color: var(--muted); font-size: 0.9rem; }
  </style>
</head>
<body>
  <h1>Token Opportunity Ranking Engine</h1>
  <p class="sub">Danh sách token có khả năng sắp có dấu hiệu vào lệnh cao nhất theo từng chiến thuật · Binance only</p>
  <button class="refresh" id="btnRefresh">Làm mới dữ liệu</button>
  <span class="meta" id="meta"></span>

  <div class="tabs">
    <a class="tab active" href="#trend_long">Trend Long</a>
    <a class="tab" href="#breakout">Breakout</a>
    <a class="tab" href="#pullback">Pullback</a>
    <a class="tab" href="#short">Short</a>
    <a class="tab" href="#low_risk">Low Risk</a>
    <a class="tab" href="#high_liquidity">High Liquidity</a>
  </div>

  <div id="sections"></div>

  <script>
    const LIST_TYPES = ['trend_long', 'breakout', 'pullback', 'short', 'low_risk', 'high_liquidity'];
    const LABELS = {
      trend_long: 'Top Trend Long',
      breakout: 'Top Breakout',
      pullback: 'Top Pullback',
      short: 'Top Short',
      low_risk: 'Top Low Risk',
      high_liquidity: 'Top High Liquidity'
    };

    async function load() {
      const res = await fetch('/api/watchlists');
      const data = await res.json();
      document.getElementById('meta').textContent = data.at ? 'Cập nhật: ' + data.at : '';
      const root = document.getElementById('sections');
      root.innerHTML = '';
      for (const listType of LIST_TYPES) {
        const entries = data.watchlists[listType] || [];
        const section = document.createElement('section');
        section.id = listType;
        section.innerHTML = '<h2>' + LABELS[listType] + ' (' + entries.length + ')</h2>';
        if (entries.length === 0) {
          section.innerHTML += '<p class="meta">Chưa có token nào trong nhóm này.</p>';
        } else {
          const table = document.createElement('table');
          table.innerHTML = '<thead><tr><th>#</th><th>Symbol</th><th>Điểm</th><th>Chiến thuật</th><th>Regime</th><th>24h%</th><th>Volume 24h</th><th>Giá</th></tr></thead><tbody></tbody>';
          const tbody = table.querySelector('tbody');
          for (const e of entries) {
            const chgCls = e.change_24h >= 0 ? 'pos' : 'neg';
            const chgStr = (e.change_24h >= 0 ? '+' : '') + e.change_24h.toFixed(2) + '%';
            const volStr = (e.volume_24h / 1e6).toFixed(1) + 'M';
            tbody.innerHTML += '<tr><td class="num">' + e.rank + '</td><td><strong>' + e.base_asset + '</strong></td><td class="num">' + e.score.toFixed(3) + '</td><td>' + e.strategy + '</td><td>' + e.regime + '</td><td class="num ' + chgCls + '">' + chgStr + '</td><td class="num">' + volStr + '</td><td class="num">' + (e.price < 0.01 ? e.price.toFixed(6) : e.price.toFixed(4)) + '</td></tr>';
          }
          section.appendChild(table);
        }
        root.appendChild(section);
      }
    }

    document.getElementById('btnRefresh').onclick = async function() {
      this.disabled = true;
      try {
        await fetch('/api/refresh');
        await load();
      } finally {
        this.disabled = false;
      }
    };

    load();
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD_HTML


def main():
    cfg = load_config()
    env_port = (os.environ.get("TOKEN_RANKING_PORT") or "").strip()
    port = int(env_port) if env_port else int(cfg.get("server_port", 8502))
    import uvicorn
    try:
        uvicorn.run(app, host="0.0.0.0", port=port)
    except OSError as e:
        win = getattr(e, "winerror", None)
        in_use = win == 10048 or e.errno == errno.EADDRINUSE or "10048" in str(e) or "address already in use" in str(e).lower()
        if in_use:
            print(
                f"\n[Token Ranking] Port {port} dang bi chiem (WinError 10048 / address already in use).\n"
                f"  • Tim PID dang dung port:  netstat -ano | findstr :{port}\n"
                f"  • Tat process:             taskkill /PID <so_pid> /F\n"
                f"  • Hoac chay port khac:     set TOKEN_RANKING_PORT=8503\n"
                f"    (hoac sua server_port trong config/opportunity_engine.v1.json)\n",
                file=sys.stderr,
            )
        raise


if __name__ == "__main__":
    main()
