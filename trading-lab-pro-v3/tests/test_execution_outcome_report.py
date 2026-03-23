from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from core.observability.execution_outcome_report import build_execution_outcome_report
from core.portfolio.models import Base, Portfolio, Position, Trade


def _dt(h_ago: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=h_ago)


def test_execution_outcome_report_soft_vs_strict_and_fast_stopout():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)
    db: Session = SessionLocal()

    port = Portfolio(name="t", capital_usd=1000.0, cash_usd=1000.0)
    db.add(port)
    db.flush()

    kpi_soft = json.dumps(
        {
            "execution_priority_tier": "normal",
            "entry_timing_pass_tier": "soft",
            "cooldown_policy_bypass": False,
            "tradability_rescue_applied": False,
        },
        sort_keys=True,
    )
    kpi_rescue = json.dumps(
        {
            "execution_priority_tier": "top_priority",
            "entry_timing_pass_tier": "strict",
            "cooldown_policy_bypass": True,
            "tradability_rescue_applied": True,
        },
        sort_keys=True,
    )

    # Position A: soft pass, fast SL (short hold + sl_hit)
    pos_a = Position(
        portfolio_id=port.id,
        symbol="AAA",
        side="long",
        strategy_name="s",
        entry_price=1.0,
        quantity=10.0,
        stop_loss=0.9,
        initial_stop_loss=0.9,
        opened_at=_dt(4.0),
        is_open=False,
        closed_at=_dt(3.5),
    )
    db.add(pos_a)
    db.flush()
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_a.id,
            symbol="AAA",
            side="long",
            strategy_name="s",
            action="open",
            price=1.0,
            quantity=10.0,
            fee_usd=0.0,
            pnl_usd=0.0,
            capital_bucket="core",
            execution_kpi_json=kpi_soft,
        )
    )
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_a.id,
            symbol="AAA",
            side="long",
            strategy_name="s",
            action="close",
            price=0.9,
            quantity=10.0,
            fee_usd=0.0,
            pnl_usd=-12.0,
            capital_bucket="core",
            close_source="sl_hit",
            realized_r_multiple=-1.0,
            execution_kpi_json=kpi_soft,
            created_at=_dt(3.5),
        )
    )

    # Position B: strict win
    pos_b = Position(
        portfolio_id=port.id,
        symbol="BBB",
        side="long",
        strategy_name="s",
        entry_price=1.0,
        quantity=5.0,
        stop_loss=0.95,
        initial_stop_loss=0.95,
        opened_at=_dt(10.0),
        is_open=False,
        closed_at=_dt(8.0),
    )
    db.add(pos_b)
    db.flush()
    kpi_strict = json.dumps(
        {
            "execution_priority_tier": "strong",
            "entry_timing_pass_tier": "strict",
            "cooldown_policy_bypass": False,
            "tradability_rescue_applied": False,
        },
        sort_keys=True,
    )
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_b.id,
            symbol="BBB",
            side="long",
            strategy_name="s",
            action="open",
            price=1.0,
            quantity=5.0,
            fee_usd=0.0,
            pnl_usd=0.0,
            capital_bucket="core",
            execution_kpi_json=kpi_strict,
        )
    )
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_b.id,
            symbol="BBB",
            side="long",
            strategy_name="s",
            action="close",
            price=1.1,
            quantity=5.0,
            fee_usd=0.0,
            pnl_usd=4.0,
            capital_bucket="core",
            close_source="tp_hit",
            realized_r_multiple=2.0,
            execution_kpi_json=kpi_strict,
            created_at=_dt(8.0),
        )
    )

    # Rescue flag row
    pos_c = Position(
        portfolio_id=port.id,
        symbol="CCC",
        side="long",
        strategy_name="s",
        entry_price=2.0,
        quantity=3.0,
        stop_loss=1.9,
        initial_stop_loss=1.9,
        opened_at=_dt(5.0),
        is_open=False,
        closed_at=_dt(4.0),
    )
    db.add(pos_c)
    db.flush()
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_c.id,
            symbol="CCC",
            side="long",
            strategy_name="s",
            action="open",
            price=2.0,
            quantity=3.0,
            fee_usd=0.0,
            pnl_usd=0.0,
            capital_bucket="core",
            execution_kpi_json=kpi_rescue,
        )
    )
    db.add(
        Trade(
            portfolio_id=port.id,
            position_id=pos_c.id,
            symbol="CCC",
            side="long",
            strategy_name="s",
            action="close",
            price=2.05,
            quantity=3.0,
            fee_usd=0.0,
            pnl_usd=1.0,
            capital_bucket="core",
            close_source="tp_hit",
            realized_r_multiple=0.5,
            execution_kpi_json=kpi_rescue,
            created_at=_dt(4.0),
        )
    )
    db.commit()

    rep = build_execution_outcome_report(db, window_hours=48.0, fast_stopout_max_hold_hours=2.0)
    assert rep["by_entry_timing_pass"]["soft"]["n"] == 1
    assert rep["by_entry_timing_pass"]["soft"]["fast_stopout_n"] == 1
    assert rep["by_entry_timing_pass"]["strict"]["n"] == 2
    assert rep["by_flag"]["tradability_rescue"]["n"] == 1
    assert rep["by_flag"]["cooldown_policy_bypass"]["n"] == 1
    assert rep["by_execution_priority_tier"]["top_priority"]["n"] == 1
    assert rep["by_execution_priority_tier"]["strong"]["n"] == 1
    db.close()
